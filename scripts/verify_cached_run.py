"""Cache-aware gate run — the single implementation of "verify this task".

Extracted from `service_verification.py` (which stayed a facade of
re-exports) when `cli-verify-bypasses-cache-guards` collapsed the second,
guard-less write path in `project_cli_verify` into this one and the file
crossed the 400-line filesize gate.

Nothing here may import `service_verification`: that module imports this one
to re-export `run_gates_with_cache`, so the dependency runs one way only.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Callable

# Bound at import time, unlike `run_gates` below. The distinction is the point:
# `run_gates` EXECUTES gates and is what a test legitimately swaps out;
# `summarize_results` only names outcomes and has no reason to be stubbed.
# Several tests replace the entire `gate_runner` module with a MagicMock to
# control `run_gates`, which would otherwise hand this function an auto-stubbed
# formatter and put a MagicMock into the `summary` column. Inject behaviour,
# not formatting.
from delivery_verify import bounded_verify
from gate_runner import summarize_results
from tausik_utils import cli_invocation
from verify_cache import _build_cache_command, is_cache_allowed, resolve_gate_signature

# The envelope-timeout machinery moved to `verify_envelope` when this file
# crossed the filesize gate. Re-exported: `service_verification` re-exports
# these three onward, and tests import them by these names.
from verify_envelope import (  # noqa: F401
    DEFAULT_PIPELINE_TIMEOUT_S,
    GateEnvelopeTimeoutError,
    resolve_pipeline_timeout_s,
    run_within_envelope,
)
from verify_constants import DEFAULT_CACHE_TTL_S
from verify_files_hash import compute_files_hash
from verify_own_export import coverage_files
from verify_recent_lookup import lookup_recent_for_task
from verify_zero_gate import rests_on_a_declaration, unscoped_only
from verify_no_test_mapped import handle_no_test_mapped
from verify_run_record import (
    RECORD_FAILED_STATUS,
    VerificationRecordError,
    _record_verification,
    record_failure_result,
)
from verify_run_descriptor import VerificationRunDescriptor
from verify_scope_honesty import (
    STATUS_UNDER_DECLARED,
    describe_declared_scope,
    security_block_reason,
)
from verify_scope_input import refuse_invalid_relevant_files

# How to spell the CLI in a remediation the reader's shell will accept.
_CLI = cli_invocation()

# Audit: closures with no executed gate (`no_tests_declared=1`). Kept as a
# column (v40) because `scope` is CHECK-constrained to SENAR tiers.
AUDIT_NO_TESTS_DECLARED_SQL = (
    "SELECT task_slug, ran_at FROM verification_runs WHERE no_tests_declared = 1"
)
SCOPE_NARROWER = "scope-narrower-than-diff"


@bounded_verify
def run_gates_with_cache(
    conn: sqlite3.Connection,
    slug: str,
    relevant_files: list[str] | None,
    *,
    scope: str = "lightweight",
    append_notes_fn: Callable[[str, str], None] | None = None,
    task_created_at: str | None = None,
    progress_fn: Callable[[dict[str, Any]], None] | None = None,
    trigger: str = "task-done",
    details: dict[str, Any] | None = None,
    no_tests_expected: bool = False,
    allow_handle: bool = True,
    zero_gate_ack: bool = False,
) -> tuple[bool, list[dict[str, Any]], str | None]:
    """SENAR Rule 5 cache-aware gate run.

    Returns (passed, results, cache_status) where:
      passed: bool — final gate verdict (True if cache hit OR fresh green)
      results: gate_runner result list (empty when cache hit)
      cache_status: "hit" / "miss" / "bypass" / "scope-narrower-than-diff" /
                    "no-test-mapped" / "no-tests-declared" /
                    "scope-security-mismatch" / None

    `allow_handle=False` records the run exactly as usual but withholds the
    explicit state handle (v2-verify-receipt-as-argument). The one caller is the
    legacy `auto_verify` route in `gate_verify_first`, which runs these gates
    from INSIDE a `task done`: such a run must not hand out a presentable
    certificate for the very close that produced it.

    `no_tests_expected` is the caller declaring, for this run, that the
    declared files are not expected to map to any test — documentation,
    config, migrations. Without it the all-skipped run blocks, as it must;
    with it the run is recorded green with `no_tests_declared=1`. The flag
    buys visibility, not permission: the closure still happens with no
    gate executed, and the point is that this is now countable rather than
    indistinguishable from a verified one.

    `details`, when a dict is passed, is filled with what a presentation layer
    needs and the tuple cannot carry: `run_id` (for receipt lookup),
    `duration_ms`, and `cache_hit` (the reused row). An out-parameter rather
    than a wider return type so the CLI could stop duplicating this function
    without touching its ~30 existing call sites.

    On a cache miss this records the run on green so future calls can hit.
    Security-sensitive file sets bypass the cache (always re-verify).
    `append_notes_fn(slug, msg)` is called once with a one-line summary so
    the caller does not need to know cache details.

    `task_created_at` (v1.3.4): when provided, the cache lookup is also
    gated on the declared-vs-git comparison — if the agent declared a strict
    subset of files actually changed since task start (per `git log --since`
    + `git diff HEAD`), the cache is refused (status "scope-narrower-than-diff") to
    prevent the bypass where a misreported file scope masks a
    security-sensitive change. None or empty falls back to the pre-v1.3.4
    behavior (security-only bypass).

    l26-verify-git-diff-wire changed what happens to that comparison after
    the cache decision. It used to be discarded; it is now recorded on the
    verification_runs row and signed into the receipt, so a proof states
    whether its own coverage was known to be complete. Divergence still does
    NOT block (Decision #138 — it fires on nearly every honest closure). The
    one exception is an undeclared file that is security-sensitive: the
    scoped gates would run against the declared list and verify it with
    nothing, so that returns "scope-security-mismatch" and fails.

    Bounded delivery packages additionally reserve one durable in-flight operation.
    """
    import time as _time

    # `run_gates` stays a local import ON PURPOSE: it is the injection point,
    # and the suite patches it (both as `gate_runner.run_gates` and, in older
    # tests, by swapping the whole module in `sys.modules`). `summarize_results`
    # is imported at module level instead — see the note beside that import.
    from gate_runner import run_gates

    files = relevant_files or []
    if (early := refuse_invalid_relevant_files(files, slug, append_notes_fn, details)) is not None:
        return early

    from workflow_policy import config_for, signed_receipts
    from verify_run_record import _project_dir_from_conn
    from local_verification import snapshot as local_snapshot, store as store_local
    import os

    local_root = _project_dir_from_conn(conn)
    local_mode = not signed_receipts(config_for(os.path.join(local_root, ".tausik")))
    try:
        local_before = (
            local_snapshot(conn, slug, local_root, files)
            if local_mode and slug and files and trigger == "verify"
            else None
        )
    except (ValueError, OSError) as exc:
        return (
            False,
            [
                {
                    "name": "verification-inputs",
                    "passed": False,
                    "severity": "block",
                    "output": f"Cannot inspect verification inputs: {exc}. Fix the named input and retry verify.",
                }
            ],
            "inputs-unavailable",
        )

    # verify-handle-dies-on-a-tasks-own-export-file: the WRITE half of the
    # subtraction. This very run rewrites `tausik/tasks/<slug>.md` (declared
    # scope, run number, receipt), so a hash that included it could not agree
    # with itself one moment later. The redemption side subtracts identically —
    # if only one side did, the circular refusal would become an inconsistent
    # one, which reads like forgery rather than a defect. `verify_own_export`
    # carries the reasoning and the named boundary.
    coverage = coverage_files(files, slug)
    files_hash = compute_files_hash(coverage)
    gate_signature = resolve_gate_signature(trigger)
    cache_command = _build_cache_command(trigger, files, gate_signature=gate_signature)
    cache_ok = is_cache_allowed(files) and not local_mode

    # l26-verify-git-diff-wire: describe the declared scope ALWAYS, not only
    # when the cache is in play. A security-sensitive declared set bypasses the
    # cache (cache_ok=False) — and that is precisely the run where an
    # undeclared file matters most, so computing this under `cache_ok` would
    # blind the receipt in the highest-risk path. Cheap when it cannot apply:
    # describe_declared_scope returns "unknown" without touching git when
    # task_created_at or the declared list is missing.
    #
    # `slug` is passed for the same reason `coverage_files` got it above
    # (Decision #283): this run rewrites the task's own export, so git reports
    # that file changed on every close and the receipt would say
    # "under-declared" about work nobody did. The subtraction is the callee's,
    # not restated here.
    scope_desc = describe_declared_scope(files, task_created_at, task_slug=slug)
    if details is not None:
        details["scope_description"] = scope_desc
    git_diff_consistent = scope_desc["status"] != STATUS_UNDER_DECLARED
    if not git_diff_consistent and append_notes_fn is not None:
        append_notes_fn(
            slug,
            "WARN: declared relevant_files is a strict subset of files "
            "changed since task start (git diff). Cache refused — "
            "running fresh verify to prevent stale-green via misreported scope. "
            f"Undeclared: {', '.join(scope_desc['undeclared'][:10])}"
            f"{' …' if scope_desc['undeclared_count'] > 10 else ''}",
        )

    # The narrow block (Decision #139). Divergence alone is normal and stays
    # non-blocking; an undeclared *security-sensitive* file is not, because the
    # scoped gates below would run against the declared list and verify it with
    # nothing. Refusing the cache never closed this half of the v1.3.4 hole.
    blocked = security_block_reason(scope_desc)
    if blocked:
        if append_notes_fn is not None:
            append_notes_fn(slug, blocked)
        synth = {
            "name": "scope-declaration",
            "passed": False,
            "skipped": False,
            "severity": "block",
            "output": blocked,
        }
        # Record the block. It used to be written only on the CLI path, so the
        # question "how often does the security-scope gate fire?" was
        # answerable for one entry point and not the other — the same
        # observability argument as Decision #146.
        blocked_results = [synth]
        try:
            _record_verification(
                conn,
                slug=slug,
                scope=scope,
                command=f"noncacheable|{cache_command}",
                exit_code=1,
                summary="scope-declaration=FAIL (undeclared security-sensitive files)",
                files_hash=files_hash,
                gate_results=blocked_results,
                scope_desc=scope_desc,
                trigger=trigger,
                details=details,
                descriptor=VerificationRunDescriptor.create(
                    trigger=trigger,
                    files=files,
                    gate_signature=gate_signature,
                    replayable=False,
                    presentable_once=False,
                ),
            )
        except VerificationRecordError as exc:
            # The verdict is already a block, so there is nothing to escalate —
            # returning a *different* block would add no safety. What must not
            # happen is the loss going unmentioned: convention #242 exists
            # because a verdict that stops a closure has to leave a trace, and
            # here the trace failed. Surface it beside the primary reason and
            # keep that reason as the status: "scope-security-mismatch" is why
            # this run stopped, and renaming it would hide the real finding.
            blocked_results = [synth, record_failure_result(exc)]
        return False, blocked_results, "scope-security-mismatch"

    # verify-cache-empty-scope-hit: an undeclared scope is "unknown", not
    # "verified empty" (#226). With `files=[]` the scoped gates are SKIPPED by
    # gate_runner, so the run proves nothing — and `compute_files_hash([])` is a
    # stable empty-marker that no edit moves, so a green recorded against it
    # would stay valid for the whole TTL across arbitrary tree changes. Neither
    # read nor write may treat it as a certificate.
    zero_gate_reset = False
    if files and cache_ok and git_diff_consistent:
        try:
            from project_config import load_config

            ttl = load_config().get("verify_cache_ttl_seconds", DEFAULT_CACHE_TTL_S)
        except Exception:  # noqa: BLE001 — best-effort: telemetry/degradation, non-fatal to the main flow
            ttl = DEFAULT_CACHE_TTL_S
        hit = lookup_recent_for_task(
            conn,
            slug,
            files_hash=files_hash,
            descriptor=VerificationRunDescriptor.create(
                trigger=trigger,
                files=files,
                gate_signature=gate_signature,
                replayable=True,
                presentable_once=True,
            ),
            max_age_s=ttl,
        )
        if hit is not None and rests_on_a_declaration(hit) and not zero_gate_ack:
            # review-209-third-door: THE THIRD READER of `lookup_recent_for_task`.
            # The zero-gate rule was wired into the other two — `has_fresh_verify_run`
            # and `check_handle` — and this one was left alone because it looked
            # like a verify-side cache that only ever replays a verify verdict. It
            # is not: `gate_verify_first`'s auto_verify branch calls this function
            # to decide whether a CLOSE proceeds, and it is reached precisely when
            # `has_fresh_verify_run` has just refused. So a row with
            # no_tests_declared=1 satisfied Verify-First here after being refused
            # one line earlier, and the task closed with no gate executed and no
            # acknowledgement. Falling THROUGH (not returning False) is deliberate:
            # the gates below then actually run, which is the honest answer to
            # "is there evidence?" — a refusal here would turn a legitimate
            # re-verification into a dead end.
            hit = None
            zero_gate_reset = True
            if append_notes_fn is not None:
                append_notes_fn(
                    slug,
                    "Gates: cache hit IGNORED — the cached run executed no gate "
                    "(no_tests_declared=1) and no acknowledgement was presented. "
                    "Running the gates instead of replaying an empty verdict.",
                )
        if hit is not None:
            if details is not None:
                details["cache_hit"] = hit
            if append_notes_fn is not None:
                append_notes_fn(
                    slug,
                    f"Gates: cache hit (verify run #{hit['id']}, "
                    f"ran_at={hit['ran_at']}, scope={hit['scope']})",
                )
            return True, [], "hit"
        # v14-cache-relaxed-mismatch-hit removed: an empty-scope green never
        # certifies an explicit file set (scoped gates were skipped).

    from verify_no_test_roots import no_test_roots_refusal, record_no_test_roots_block

    # Only the verify trigger runs the pytest lane. task-done stays cheap and
    # must not fail open projects that never declare a suite. TB-005: configured
    # roots without pytest in .tausik/venv are the same class of early refusal.
    early_refusal = None
    if trigger == "verify":
        early_refusal = no_test_roots_refusal(files)
        if early_refusal is None:
            from testing_venv_pytest import missing_venv_pytest_refusal

            early_refusal = missing_venv_pytest_refusal()
    if early_refusal:
        return record_no_test_roots_block(
            conn,
            slug=slug,
            scope=scope,
            cache_command=cache_command,
            files_hash=files_hash,
            files=files,
            scope_desc=scope_desc,
            trigger=trigger,
            details=details,
            gate_signature=gate_signature,
            message=early_refusal,
            append_notes_fn=append_notes_fn,
        )

    t0 = _time.monotonic()
    # The wall-time bound lives in `verify_envelope`. `run_gates` is handed to
    # it rather than imported there, so the suite's patching of this local
    # import keeps working.
    passed, results = run_within_envelope(
        run_gates, trigger, relevant_files, progress_fn=progress_fn
    )
    duration_ms = int((_time.monotonic() - t0) * 1000)
    if results and append_notes_fn is not None:
        append_notes_fn(slug, f"Gates: {summarize_results(results)}")
    if not files and any(r.get("skipped") for r in results):
        if append_notes_fn is not None:
            append_notes_fn(
                slug,
                "WARN: no relevant_files passed — scoped gates SKIPPED. "
                "v1.3 removed full-suite fallback. Declare the scope: "
                f"`{_CLI} verify --task {slug} --relevant-files <paths...>` "
                f"(or `{_CLI} task update {slug} --relevant-files <paths...>` "
                "first). This receipt certifies nothing until you do.",
            )
    # v1.3 blind-review pass: If relevant_files was supplied but EVERY gate was skipped (no
    # test mapped, source-without-test), don't pass as green. Report a synthetic
    # blocking failure so QG-2 surfaces the missing tests instead of silently
    # closing the task. This is the "auth/login.py exists, no tests/test_login.py"
    # bypass discovered by the v1.3 blind review.
    # verify-no-test-mapped-dead-end: сам вердикт живёт в verify_no_test_mapped.
    # Здесь остаётся только условие входа — три решения этой ветки (блокировать,
    # записывать блокировку, дать явный выход) слишком велики для тела функции.
    # a-passing-irrelevant-gate-unblocks-an-empty-verify: a green run whose
    # only executed gates are project-wide, while every file-scoped gate
    # skipped, has examined the declared files no better than an all-skipped
    # one — it takes the same branch.
    if (
        files
        and results
        and (all(r.get("skipped") for r in results) or (passed and unscoped_only(results)))
    ):
        return handle_no_test_mapped(
            conn,
            slug=slug,
            files=files,
            results=results,
            scope=scope,
            cache_command=cache_command,
            files_hash=files_hash,
            duration_ms=duration_ms,
            scope_desc=scope_desc,
            trigger=trigger,
            gate_signature=gate_signature,
            details=details,
            no_tests_expected=no_tests_expected,
            append_notes_fn=append_notes_fn,
            after_zero_gate_reset=zero_gate_reset,
        )
    # Don't cache an "all-skipped" run as if it were verified — that would
    # let the next caller's gates be silently skipped via cache hit on the
    # same files_hash for 10 minutes. SCOPED-SKIP means "no test mapped" —
    # not "verified clean". Require at least one real (non-skipped) PASS.
    has_real_pass = any(r.get("passed") and not r.get("skipped") for r in results)
    # `files` is part of the condition for the same reason `has_real_pass` is:
    # a green that covered nothing must not be replayable. A scope-independent
    # gate (filesize, hadolint) can pass while the scoped gates are skipped for
    # want of declared files — that combination satisfied `has_real_pass` and
    # got cached under the empty-marker hash, which no subsequent edit moves.
    #
    # `bool(coverage)` rather than `bool(files)` since
    # verify-handle-dies-on-a-tasks-own-export-file: once the hash is taken over
    # the declared list MINUS this task's own export, a declaration consisting of
    # nothing but that export is non-empty while covering nothing, and
    # `bool(files)` stopped being the question. Such a run is recorded — the
    # gates did execute against the declared file — but stamped `noncacheable|`,
    # so neither the strict lookup nor a presented handle can replay it
    # (`verify_handle_check` honours the same prefix).
    cacheable = passed and cache_ok and has_real_pass and bool(coverage)
    # security-verify-handle-deadlock: a green that ran real gates over real
    # coverage and is non-cacheable ONLY because the declared set is
    # security-sensitive still deserves ONE presentation. The `noncacheable|`
    # stamp below keeps the CACHE door shut (reuse ban intact); the row is
    # minted as a single-use handle instead — the only door that was never
    # wired, which is the deadlock being fixed.
    single_use_security = passed and not cache_ok and has_real_pass and bool(coverage)
    # Record whenever gates actually ran — cache eligibility governs *reuse*,
    # not observability. Tying the two together meant a blocking failure from
    # this path was never written down, so "how often does this gate block?"
    # was unanswerable for exactly the runs that matter most.
    #
    # Two independent guards keep a recorded run from being replayed as a
    # green: failures carry exit_code=1, and the cache lookup filters
    # `exit_code = 0` (verify_recent_lookup.py). A run that passed but is not
    # cacheable (all gates skipped, or no declared scope) needs more than that
    # — exit_code would be 0 — so its command gets a `noncacheable|` prefix.
    # Since verify-cache-empty-scope-hit removed the relaxed fallback, the only
    # reader left is the strict lookup, which matches `command` exactly; the
    # prefix is therefore unmatchable by construction. That claim used to be
    # stated here while the relaxed lookup in this very function was called
    # without a `command_prefix` and happily matched prefixed rows — the guard
    # is now as narrow as the comment.
    if details is not None:
        details["duration_ms"] = duration_ms
    # AC6 of verify-record-failure-swallowed: an empty `results` means no gate
    # ran at all, so there is nothing to write and no write to fail. That path
    # is untouched — "nothing to record" is not "failed to record".
    if results:
        # A local sink when the caller passed none: the signer check below reads it.
        details = details if details is not None else {}
        summary = summarize_results(results)
        try:
            _record_verification(
                conn,
                slug=slug,
                scope=scope,
                command=cache_command if cacheable else f"noncacheable|{cache_command}",
                exit_code=0 if passed else 1,
                summary=summary,
                files_hash=files_hash,
                duration_ms=duration_ms,
                gate_results=results,
                scope_desc=scope_desc,
                trigger=trigger,
                details=details,
                allow_handle=allow_handle,
                descriptor=VerificationRunDescriptor.create(
                    trigger=trigger,
                    files=files,
                    gate_signature=gate_signature,
                    replayable=cacheable,
                    presentable_once=bool(
                        trigger == "verify"
                        and allow_handle
                        and passed
                        and (cacheable or single_use_security)
                    ),
                ),
            )
        except VerificationRecordError as exc:
            # The one branch where the fix actually changes a verdict. Gates may
            # have passed, but nothing was written down, so this run proves
            # nothing and can certify nothing. Returning it as green was the
            # defect: `task done` could not tell it apart from a run whose
            # evidence exists.
            return False, [*results, record_failure_result(exc)], RECORD_FAILED_STATUS
        if local_before is not None and trigger == "verify" and passed and has_real_pass:
            if local_before != local_snapshot(conn, slug, local_root, files):
                conn.execute(
                    "UPDATE verification_runs SET exit_code=1, summary=? WHERE id=?",
                    ("Inputs changed while checks ran", details["run_id"]),
                )
                conn.commit()
                return (
                    False,
                    [
                        *results,
                        {
                            "name": "verification-inputs",
                            "passed": False,
                            "severity": "block",
                            "output": "Inputs changed while checks ran; run verify again.",
                        },
                    ],
                    "inputs-changed",
                )
            store_local(conn, details["run_id"], slug, files, local_before, results)
        # SIGNER_UNAVAILABLE: a key is configured and the receipt was not signed.
        # This used to be a printed WARNING on a green, closable run.
        if passed and details is not None and details.get("receipt_status") == "error":
            from infra_refusal import SIGNER_UNAVAILABLE, line

            signer = {
                "name": "verify-signer",
                "passed": False,
                "skipped": False,
                "severity": "block",
                "output": line(SIGNER_UNAVAILABLE),
                "duration_ms": 0,
            }
            return False, [*results, signer], "signer-unavailable"
    if not cache_ok:
        cache_status = "bypass"
    elif not git_diff_consistent:
        # Was "git-mismatch", which read as a cache miss — "try again" — while
        # it meant the declared scope is narrower than what git says changed
        # (github#12). The name now says that, and the report says what to do.
        cache_status = SCOPE_NARROWER
    else:
        cache_status = "miss"
    return passed, results, cache_status

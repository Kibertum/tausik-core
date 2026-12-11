"""TAUSIK GatesMixin — QG-0/QG-2 verification logic for task lifecycle.

Thin aggregator: QG-0 Context Gate + QG-2 AC/Plan/Checklist checks live as
pure free functions in `gate_qg0_check` / `gate_ac_check`; the mixin keeps
the verify-pipeline + Verify-First Contract enforcement (which depend on
`self.be._conn` / `self.be.task_append_notes`).

Re-exports for backward compatibility (the `# noqa: F401` import block below is
authoritative — existing callers can still do `from service_gates import …`):
- `SECURITY_KEYWORDS`, `SECURITY_AC_KEYWORDS`, `check_qg0_start` — from `gate_qg0_check`
- `NEGATIVE_SCENARIO_KEYWORDS`, `has_negative_scenario` — from `gate_negative_scenario`
- `qg0_dimensions_score` — from `gate_qg0_score`
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from gate_ac_check import (
    check_verification_checklist,
    determine_checklist_tier,
    verify_ac,
    verify_plan_complete,
)
from gate_negative_scenario import (  # noqa: F401
    NEGATIVE_SCENARIO_KEYWORDS,
    has_negative_scenario,
)
from gate_qg0_check import (  # noqa: F401
    SECURITY_AC_KEYWORDS,
    SECURITY_KEYWORDS,
    check_qg0_start,
)
from gate_qg0_score import qg0_dimensions_score  # noqa: F401
from tausik_utils import ServiceError

if TYPE_CHECKING:
    from project_backend import SQLiteBackend


# Moved to `gate_block` so the extracted `gate_verify_first` can use it without
# importing this module back (circular). Re-exported: callers and tests that do
# `from service_gates import _block` keep working.
from gate_block import _block, extract_files_from_gate_output  # noqa: F401


class GatesMixin:
    """QG-0 and QG-2 verification methods for task lifecycle."""

    be: SQLiteBackend
    if TYPE_CHECKING:

        def tausik_dir(self) -> str: ...

    def run_verify_for_task(
        self,
        task_slug: str | None,
        relevant_files: list[str] | None = None,
        scope: str = "standard",
        trigger: str = "verify",
        no_tests_expected: bool = False,
    ) -> dict[str, Any]:
        """Public Verify-First entry point — wraps run_gates_with_cache.

        v1.4: replaces the prior MCP `_handle_verify` direct access to
        `svc.be._conn`, keeping CLI/MCP layered through the service. Returns
        a structured dict so MCP can format consistently.

        Behavior:
          - With `task_slug`: scoped verify against the task's relevant_files
            (if not passed explicitly) and recorded in `verification_runs`.
          - Without `task_slug`: full-suite, file-scope empty, no DB write.
            Mirrors `tausik verify` CLI without --task.
          - `trigger` defaults to "verify" so this is the canonical entrypoint
            for the Verify-First Contract; pass "task-done" to dry-run the
            cheap-gate pipeline.
        """
        from service_verification import run_gates_with_cache

        files: list[str] = list(relevant_files or [])
        task_created_at: str | None = None
        if task_slug:
            task = self.be.task_get(task_slug)
            if task is None:
                raise ServiceError(f"Task '{task_slug}' not found")
            if not files:
                raw = task.get("relevant_files") or "[]"
                try:
                    import json as _json

                    files = _json.loads(raw) if raw else []
                except (TypeError, ValueError):
                    files = []
            # v1.5: prefer started_at — see verify_git_diff docstring; the
            # cross-check window is "since work started", not "since the
            # backlog entry was created" (permanent false mismatch otherwise).
            task_created_at = task.get("started_at") or task.get("created_at")
        details: dict[str, Any] = {}
        passed, results, status = run_gates_with_cache(
            self.be._conn,
            task_slug or "",
            files or None,
            scope=scope,
            append_notes_fn=(self.be.task_append_notes if task_slug else None),
            task_created_at=task_created_at,
            trigger=trigger,
            details=details,
            no_tests_expected=no_tests_expected,
        )
        # The recorded run row is the authority for what this run covered:
        # pooled cohorts stamp their per-unit outcomes with it (AC-2 of
        # fix-pooled-verify-recovery — the report used to carry no digest, so
        # production recorded inputs_digest='unavailable'). On a cache hit
        # the row is the PRIOR run the certificate replays — its digest is
        # what the verdict rests on. A run with no row (full-suite,
        # task_slug=None) honestly reports None.
        files_hash = None
        row_id = details.get("run_id") or (details.get("cache_hit") or {}).get("id")
        if row_id:
            row = self.be._q1("SELECT files_hash FROM verification_runs WHERE id=?", (row_id,))
            files_hash = (row or {}).get("files_hash")
        return {
            "passed": passed,
            "status": status,
            "scope": scope,
            "trigger": trigger,
            "task_slug": task_slug,
            "results": results,
            "relevant_files": files,
            "files_hash": files_hash,
            # cli-verify-bypasses-cache-guards: presentation data the CLI used
            # to obtain by running its own gate cycle. Surfaced here so there
            # is one verify implementation and one write path, not two.
            "run_id": details.get("run_id"),
            "duration_ms": details.get("duration_ms"),
            "cache_hit": details.get("cache_hit"),
            "scope_description": details.get("scope_description"),
            # v2-verify-receipt-as-argument: the explicit state handle, present
            # only when this run earned one. It has to reach the AGENT — a
            # handle the caller never sees is session state wearing a new name
            # (SEP-2567), which is the thing decision #218 removed.
            "verify_handle": details.get("verify_handle"),
            "handle_expires_at": details.get("handle_expires_at"),
            # GitLab #15: why an otherwise entitled run earned no handle
            # (no project key / signing failed), so the report says so.
            "no_handle_reason": details.get("no_handle_reason"),
            "receipt_status": details.get("receipt_status"),
        }

    def _check_qg0_start(self, slug: str, task: dict[str, Any]) -> list[str]:
        """QG-0 Context Gate — delegates to gate_qg0_check.check_qg0_start.

        Threads optional `audit_check` / `session_check_duration` callbacks
        from the composing service (ProjectService) when available.
        """
        from gate_qg0_renar import renar_qg0_advisory

        return check_qg0_start(
            slug,
            task,
            audit_check_fn=getattr(self, "audit_check", None),
            session_check_duration_fn=getattr(self, "session_check_duration", None),
            renar_advisory_fn=lambda: renar_qg0_advisory(self.be, task, slug),
            # l26-bypass-telemetry: fires only when qg0.scope_hard_gate=false lets
            # a medium/complex task start without a scope declaration.
            on_scope_hard_gate_bypass=lambda: self.be.event_add(
                "supervision",
                slug,
                "bypass_scope_hard_gate",
                "scope_hard_gate=false — medium/complex task started without scope declaration",
            ),
        )

    def _verify_ac(self, slug: str, task: dict[str, Any], ac_verified: bool) -> list[str]:
        """QG-2 AC verification — delegates to gate_ac_check.verify_ac."""
        return verify_ac(slug, task, ac_verified)

    def _verify_plan_complete(self, slug: str, task: dict[str, Any]) -> None:
        """Plan-complete check — delegates to gate_ac_check.verify_plan_complete."""
        from workflow_policy import is_strict

        if not is_strict(self.tausik_dir()):
            return
        verify_plan_complete(slug, task)

    def _determine_checklist_tier(
        self,
        task: dict[str, Any],
        relevant_files: list[str] | None = None,
    ) -> str:
        """Tier auto-detect — delegates to gate_ac_check.determine_checklist_tier."""
        return determine_checklist_tier(task, relevant_files)

    def _check_verification_checklist(
        self, slug: str, task: dict[str, Any], verified_run_ids: set[int] | None = None
    ) -> str:
        """SENAR Rule 5 checklist — delegates to gate_ac_check.check_verification_checklist."""
        return check_verification_checklist(task, verified_run_ids)

    def _green_verification_run_ids(self, slug: str) -> set[int]:
        """The ids of GREEN (exit_code==0) verification runs recorded for this
        task — the fact behind a `verification_run #NNNN` evidence citation.
        Built from the DB so the AC gate can distinguish a real green run from a
        decorative `verification_run #1` (foreign / red / nonexistent)."""
        try:
            runs = self.be.verification_runs_for_task(slug)
        except Exception:  # noqa: BLE001 — evidence fact-check must never crash task done
            return set()
        return {int(r["id"]) for r in runs if r.get("exit_code") == 0 and r.get("id") is not None}

    @staticmethod
    def _extract_files_from_gate_output(output: str) -> list[str]:
        """Delegates to gate_block — one implementation, two call sites."""
        return extract_files_from_gate_output(output)

    def _run_quality_gates_report(
        self,
        slug: str,
        relevant_files: list[str] | None,
        progress_fn: Any | None = None,
        trigger: str = "task-done",
        no_file_changes: bool = False,
        external_evidence: bool = False,
        no_changelog: bool = False,
        verify_handle: str | None = None,
        zero_gate_ack: bool = False,
    ) -> dict[str, Any]:
        """Return detailed gate report for MCP/agent-friendly handling.

        Verify-First Contract (v1.4): when called with trigger="task-done"
        (the default — i.e. via the `task_done` flow), this method ALSO
        checks whether a fresh `tausik verify` green exists for this task
        and refuses to close the task if not. The check is opt-out via
        `config.task_done.auto_verify=true` for the legacy "run heavy gates
        inline" behavior — useful in CI where one long step is fine but
        interactive MCP hosts (VS Code Claude Extension) hang.

        When called with trigger="verify" (i.e. via `tausik verify --task`),
        this method runs the verify-trigger gates and records the result in
        `verification_runs`. No "fresh verify run" check — that would be
        circular.
        """
        report: dict[str, Any] = {
            "passed": True,
            "results": [],
            "cache_status": None,
            "blocking_failures": [],
            "scope": None,
        }
        # qg2-cannot-close-fileless-task: a fileless close has no scope to gate.
        # Skip gate execution entirely and run ONLY the git proof — running the
        # scope-independent gates over an empty file set would substitute `{files}`
        # to "." and scan the whole tree for a task that touched nothing.
        if no_file_changes and trigger == "task-done":
            self._run_post_scope_gates(
                report,
                slug,
                relevant_files,
                no_file_changes=True,
                external_evidence=external_evidence,
                verify_handle=verify_handle,
                zero_gate_ack=zero_gate_ack,
            )
            return report
        try:
            from service_verification import (
                is_security_sensitive,
                run_gates_with_cache,
            )
        except ImportError:
            import logging

            logging.getLogger("tausik.gates").warning("service_verification not available")
            return report

        task = self.be.task_get(slug) or {}
        scope = self._determine_checklist_tier(task, relevant_files=relevant_files)
        if is_security_sensitive(relevant_files or []):
            scope = "critical"
        report["scope"] = scope

        # TB-016 / dogfood 2026-11-21: on the close path, redeem Verify-First
        # BEFORE recording the cheap task-done gate run. The previous order
        # wrote verification_runs N+1 (trigger=task-done) first; when freshness
        # then missed, last_run_kind named that phantom row as "the last verify
        # run" and STALE pointed at evidence that never covered the product.
        # Cheap gates also must not mutate coverage before the handle/freshness
        # check. Handle spend still waits for the real close transaction.
        if trigger == "task-done":
            self._run_post_scope_gates(
                report,
                slug,
                relevant_files,
                no_file_changes=no_file_changes,
                external_evidence=external_evidence,
                no_changelog=no_changelog,
                verify_handle=verify_handle,
                zero_gate_ack=zero_gate_ack,
            )
            if not report.get("passed"):
                return report

        passed, results, status = run_gates_with_cache(
            self.be._conn,
            slug,
            relevant_files,
            scope=scope,
            append_notes_fn=self.be.task_append_notes,
            task_created_at=task.get("started_at") or task.get("created_at"),
            progress_fn=progress_fn,
            trigger=trigger,
        )
        report["passed"] = passed
        report["results"] = results
        report["cache_status"] = status

        if not passed:
            failed = [r for r in results if not r.get("passed") and r.get("severity") == "block"]
            report["blocking_failures"] = [
                {
                    "gate": r.get("name"),
                    "files": self._extract_files_from_gate_output(r.get("output", "")),
                    "output": r.get("output", ""),
                    "remediation": (
                        "Fix gate issues and rerun task_done. For filesize: "
                        "split oversized modules or configure "
                        "gates.filesize.exempt_files in .tausik/config.json."
                    ),
                }
                for r in failed
            ]
        return report

    def _run_post_scope_gates(
        self,
        report: dict[str, Any],
        slug: str,
        relevant_files: list[str] | None,
        *,
        no_file_changes: bool = False,
        external_evidence: bool = False,
        no_changelog: bool = False,
        verify_handle: str | None = None,
        zero_gate_ack: bool = False,
    ) -> None:
        """QG-2 gates that run after the scoped pipeline — one loop, one registry.

        This was two hardcoded calls (Verify-First, then changelog). Order,
        the fileless-close exemption, on/off and the `gate_runs` record now come
        from `gate_registry` via `gate_post_scope`; adding a third such gate is
        a registry entry, not an edit here.
        """
        from gate_post_scope import run_post_scope_gates

        run_post_scope_gates(
            self,
            report,
            slug,
            relevant_files,
            no_file_changes=no_file_changes,
            external_evidence=external_evidence,
            no_changelog=no_changelog,
            verify_handle=verify_handle,
            zero_gate_ack=zero_gate_ack,
        )

    # The two methods below are the registry's `svc:` implementations for the
    # post-scope gates (see gate_registry on why the binding stays late: the
    # pytest shim that neutralises Verify-First for the legacy suite patches
    # exactly these names). Both take the uniform post-scope call shape and use
    # the parts they need.

    def _enforce_verify_first(
        self,
        report: dict[str, Any],
        slug: str,
        relevant_files: list[str] | None = None,
        *,
        no_file_changes: bool = False,
        external_evidence: bool = False,
        no_changelog: bool = False,  # ruff-not-enabled: ARG002 — uniform post-scope shape
        verify_handle: str | None = None,
        zero_gate_ack: bool = False,
    ) -> None:
        """Verify-First Contract — delegates to gate_verify_first."""
        from gate_verify_first import enforce_verify_first

        enforce_verify_first(
            self,
            report,
            slug,
            relevant_files,
            no_file_changes=no_file_changes,
            external_evidence=external_evidence,
            verify_handle=verify_handle,
            zero_gate_ack=zero_gate_ack,
        )

    def _enforce_changelog(
        self,
        report: dict[str, Any],
        slug: str,
        relevant_files: list[str] | None = None,  # ruff-not-enabled: ARG002 — uniform shape
        *,
        no_changelog: bool = False,
        no_file_changes: bool = False,  # ruff-not-enabled: ARG002 — uniform post-scope shape
        external_evidence: bool = False,  # ruff-not-enabled: ARG002 — uniform post-scope shape
        verify_handle: str | None = None,  # ruff-not-enabled: ARG002 — uniform post-scope shape
        zero_gate_ack: bool = False,  # ruff-not-enabled: ARG002 — uniform post-scope shape
    ) -> None:
        """Continuous-CHANGELOG gate — delegates to gate_changelog."""
        from gate_changelog import enforce_changelog

        enforce_changelog(self, report, slug, no_changelog=no_changelog)

    def _run_quality_gates(
        self, slug: str, relevant_files: list[str] | None, progress_fn: Any | None = None
    ) -> None:
        """QG-2 Implementation Gate: scoped gates with verify cache.

        Delegates to `service_verification.run_gates_with_cache` — see that
        module for cache rules (10 min TTL, files_hash invalidation,
        security-sensitive bypass). The scope passed in (and recorded with
        the verify run) is derived from the task's complexity tier per
        SENAR Rule 5: simple→lightweight, medium→standard, complex→high.
        Security-sensitive `relevant_files` (per `is_security_sensitive`)
        promote to `critical`.
        """
        gate_report = self._run_quality_gates_report(slug, relevant_files, progress_fn=progress_fn)
        if not gate_report["passed"]:
            failures = gate_report.get("blocking_failures", [])
            details = "; ".join(
                f"{f.get('gate')}: {(f.get('output') or '')[:140]}" for f in failures
            )
            raise ServiceError(
                f"QG-2 Implementation Gate: blocking gates failed for '{slug}'. "
                f"Fix issues first: {details}"
            )

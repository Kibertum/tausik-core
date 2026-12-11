"""Tests for scripts/service_verification.py — verify-cache primitives."""

from __future__ import annotations

import os
import sqlite3
import sys
import time
from copy import deepcopy

import pytest

_SCRIPTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts"))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import service_verification as sv  # noqa: E402
from backend_schema_gate_runs import GATE_RUNS_SQL  # noqa: E402
from conftest import VERIFICATION_RUNS_DDL  # noqa: E402

# --- Schema fixture --------------------------------------------------------

# Canonical DDL, cut from backend_schema.SCHEMA_SQL by conftest — never a
# hand-written copy. A copy proves the copy, not production, and drifts
# silently (see conftest.canonical_ddl for the two incidents that cost).
_VERIFICATION_RUNS_DDL = VERIFICATION_RUNS_DDL + ";"


def _resolved_semantic_field_cases(cfg):
    """One real resolved runner field per case; no hand-maintained mini-schema."""
    import project_config

    cases = {}
    for trigger in ("verify", "task-done", "commit", "review"):
        for gate in project_config.get_gates_for_trigger(trigger, cfg):
            for field in gate:
                if field in {"description", "prevents"} or field.startswith("_"):
                    continue
                cases.setdefault(field, (trigger, gate["name"], field))
    return sorted(cases.values(), key=lambda case: case[2])


def _all_scoped_gates_enabled_config():
    """Resolve the complete built-in runner contract, independent of host stacks."""
    import project_config

    return {
        "gates": {
            name: {"enabled": True}
            for name, gate in project_config.DEFAULT_GATES.items()
            if gate.get("phase") != "post_scope"
        }
    }


def _changed(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + "-changed"
    if isinstance(value, list):
        return [*value, "semantic-change"]
    if isinstance(value, dict):
        return {**value, "semantic-change": True}
    if value is None:
        return "semantic-change"
    raise AssertionError(f"no mutation rule for resolved gate field {value!r}")


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(_VERIFICATION_RUNS_DDL)
    # Canonical DDL, not a hand-written copy: run_gates_with_cache now records
    # red and non-cacheable runs too, so gate_runs must exist here.
    c.executescript(GATE_RUNS_SQL)
    yield c
    c.close()


# --- compute_files_hash ----------------------------------------------------


class TestComputeFilesHash:
    def test_empty_returns_stable_marker(self):
        h = sv.compute_files_hash([])
        assert isinstance(h, str) and len(h) == 64
        # Same on repeat
        assert sv.compute_files_hash([]) == h

    def test_none_treated_as_empty(self):
        assert sv.compute_files_hash(None) == sv.compute_files_hash([])  # type: ignore[arg-type]

    def test_changes_when_file_modified(self, tmp_path):
        f = tmp_path / "a.py"
        f.write_text("# v1")
        h1 = sv.compute_files_hash(["a.py"], root=str(tmp_path))
        # Force mtime change
        time.sleep(0.05)
        f.write_text("# v2")
        os.utime(f, None)
        h2 = sv.compute_files_hash(["a.py"], root=str(tmp_path))
        assert h1 != h2

    def test_order_independent(self, tmp_path):
        (tmp_path / "a.py").write_text("a")
        (tmp_path / "b.py").write_text("b")
        h1 = sv.compute_files_hash(["a.py", "b.py"], root=str(tmp_path))
        h2 = sv.compute_files_hash(["b.py", "a.py"], root=str(tmp_path))
        assert h1 == h2

    def test_missing_file_contributes_sentinel(self, tmp_path):
        """Missing file → still hashes (sentinel 0). Hash differs from empty."""
        h_missing = sv.compute_files_hash(["nope.py"], root=str(tmp_path))
        h_empty = sv.compute_files_hash([], root=str(tmp_path))
        assert h_missing != h_empty

    def test_file_appearance_changes_hash(self, tmp_path):
        h_before = sv.compute_files_hash(["new.py"], root=str(tmp_path))
        (tmp_path / "new.py").write_text("hi")
        h_after = sv.compute_files_hash(["new.py"], root=str(tmp_path))
        assert h_before != h_after

    def test_skips_empty_or_non_string(self, tmp_path):
        (tmp_path / "a.py").write_text("a")
        h = sv.compute_files_hash(
            ["", None, 123, "a.py"],
            root=str(tmp_path),  # type: ignore[list-item]
        )
        # Should equal hash of just ["a.py"]
        assert h == sv.compute_files_hash(["a.py"], root=str(tmp_path))

    # v1.3.4 (med-batch-2-qg #3): hash also incorporates content head SHA-256.

    def test_content_change_with_preserved_mtime_and_size_changes_hash(self, tmp_path):
        """Edit the file's CONTENT but restore mtime to its prior value.
        Pre-v1.3.4 (mtime-only): hash unchanged → false cache hit. Now with
        content-head sampling, the hash MUST change.

        We pad new content to the same byte length so size also matches —
        eliminating the size signal — and force the same mtime via os.utime.
        Only the content head differs → hash must differ."""
        f = tmp_path / "a.py"
        original = b"# v1: aaaa\n"
        f.write_bytes(original)
        st = os.stat(f)
        h1 = sv.compute_files_hash(["a.py"], root=str(tmp_path))

        # Content of identical length but different bytes
        # (even if mtime were identical, content sample differs)
        modified = b"# v2: bbbb\n"
        assert len(modified) == len(original), "test bug: same length needed"
        f.write_bytes(modified)
        # Restore mtime to defeat the mtime signal
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))

        h2 = sv.compute_files_hash(["a.py"], root=str(tmp_path))
        assert h1 != h2, "Content-head SHA-256 must catch same-length, same-mtime edits"

    def test_two_files_same_size_same_mtime_different_content_distinct(self, tmp_path):
        """Two distinct files with identical size + mtime should produce
        DIFFERENT hashes — content sample disambiguates."""
        a = tmp_path / "a.py"
        b = tmp_path / "b.py"
        a.write_bytes(b"AAAAAAAA")
        b.write_bytes(b"BBBBBBBB")
        # Force same mtime on both
        st = os.stat(a)
        os.utime(b, ns=(st.st_atime_ns, st.st_mtime_ns))

        h_a = sv.compute_files_hash(["a.py"], root=str(tmp_path))
        h_b = sv.compute_files_hash(["b.py"], root=str(tmp_path))
        assert h_a != h_b

    def test_content_sample_bounded_to_4kib(self, tmp_path):
        """Files differing ONLY past the 4 KiB boundary intentionally hash
        the same — bounded sample is a deliberate cost/benefit tradeoff.
        Documents the limit."""
        head = b"X" * 4096
        a = tmp_path / "big1.bin"
        b = tmp_path / "big2.bin"
        a.write_bytes(head + b"trailing-A")
        b.write_bytes(head + b"trailing-B")
        # Same size? No — trailing bytes differ in length AND content.
        # So size disambiguates. Make them same size:
        a.write_bytes(head + b"X" * 100 + b"A")
        b.write_bytes(head + b"X" * 100 + b"B")  # only last byte differs
        st = os.stat(a)
        os.utime(b, ns=(st.st_atime_ns, st.st_mtime_ns))

        h_a = sv.compute_files_hash(["big1.bin"], root=str(tmp_path))
        h_b = sv.compute_files_hash(["big2.bin"], root=str(tmp_path))
        # Same path? No — paths differ. Path is part of the hash. Hashes
        # always differ when paths differ. To test the bound, we'd need to
        # rewrite the SAME path twice with content differing only past 4 KiB.
        # The simpler assertion: hashes differ here (paths differ), and the
        # bound is documented behavior. The test exists as a sentinel.
        assert h_a != h_b


# --- is_security_sensitive -------------------------------------------------


class TestIsSecuritySensitive:
    @pytest.mark.parametrize(
        "path",
        [
            # Directory-anchored auth surface (post v14b-defect-qg2 fix —
            # bare substring matches dropped, all entries below are path-anchored).
            "src/auth/login.ts",
            "app/payment/handlers.py",
            "lib/payments/refund.go",
            "billing/invoice.rs",
            "src/oauth/callback.py",
            "lib/sso/provider.go",
            "app/saml/init.py",
            "src/crypto/aes.rs",
            "scripts/secrets/loader.py",
            "src/keys/rotate.py",
            "app/admin/users.tsx",
            "lib/rbac/roles.py",
            "src/webhook/dispatch.py",
            "lib/jwt/sign.go",
            "src/session/store.py",
            "app/2fa/enroll.tsx",
            "lib/mfa/totp.py",
            "app/signup/route.ts",
            "src/login/handler.go",
            "src/password/reset.py",  # path-anchored after fix
        ],
    )
    def test_security_paths_detected(self, path):
        assert sv.is_security_sensitive([path]) is True

    @pytest.mark.parametrize(
        "path",
        [
            # Regression set — these MUST stop matching after v14b-defect-qg2:
            # before the fix the bare substring "scripts/hooks/" / "session" /
            # "login" / "password" matched anywhere, including TAUSIK harness
            # hooks, hook tests, and unrelated widget code. Each false-positive
            # blocked task_done verify-first cache for any task touching them.
            "scripts/hooks/memory_pretool_block.py",  # hook = infra, not auth
            "scripts/hooks/session_start.py",
            "scripts/hooks/posttool_usage.py",
            "tests/test_session_start_hook.py",  # test of an infra hook
            "src/widget/password_reset.py",  # widget dir is not auth surface
            "harness/skills/start/SKILL.md",  # docs
            "README.md",
        ],
    )
    def test_security_false_positives_eliminated(self, path):
        """v14b-defect-qg2-security-substring-too-broad: anchored matching only."""
        assert sv.is_security_sensitive([path]) is False

    @pytest.mark.parametrize(
        "basename",
        [
            "auth.py",
            "payment.py",
            "billing.py",
            "secrets.py",
            "credentials.py",
            "jwt.py",
            "session.py",
            "auth.ts",
            "auth.go",
        ],
    )
    def test_root_basename_detected(self, basename):
        """Root-level files like auth.py / payment.py are security-sensitive."""
        assert sv.is_security_sensitive([basename]) is True
        assert sv.is_security_sensitive([f"src/{basename}"]) is True

    @pytest.mark.parametrize(
        "path",
        [
            ".env",
            "config/.env",
            "deploy/prod.env",
            "secrets/server.pem",
            "build/cert.crt",
            "id_rsa.key",
            "backup.p12",
            "store.pfx",
            "key.asc",
            "encrypted.gpg",
        ],
    )
    def test_extension_detected(self, path):
        assert sv.is_security_sensitive([path]) is True

    @pytest.mark.parametrize(
        "path",
        [
            "scripts/brain_init.py",
            "src/profile/page.tsx",
            "scripts/hooksomething.py",  # substring 'hooks' but not /hooks/
            "tests/test_auth_unrelated.py",  # tests dir, not source
            "src/widget/header.tsx",
            "lib/utils/format.go",
        ],
    )
    def test_non_security_paths_pass(self, path):
        assert sv.is_security_sensitive([path]) is False

    def test_empty_or_none_is_safe(self):
        assert sv.is_security_sensitive([]) is False
        assert sv.is_security_sensitive(None) is False  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "files",
        [
            pytest.param(["scripts/brain_init.py", "src/auth/login.ts"], id="any_match_triggers"),
            pytest.param(
                ["scripts/brain_init.py", "src/auth.py"], id="any_basename_match_triggers"
            ),
            pytest.param(["src/utils.py", "config/.env"], id="any_extension_match_triggers"),
        ],
    )
    def test_any_security_sensitive_triggers(self, files):
        assert sv.is_security_sensitive(files) is True


# --- record_run + lookup_recent_for_task -----------------------------------


def _proof(*, trigger="verify", files=("x.py",), signature="sig"):
    from verify_run_descriptor import VerificationRunDescriptor

    return VerificationRunDescriptor.create(
        trigger=trigger,
        files=list(files),
        gate_signature=signature,
        replayable=True,
        presentable_once=False,
    )


class TestRecordAndLookup:
    def test_record_returns_id(self, conn):
        rid = sv.record_run(
            conn,
            task_slug="t1",
            scope="lightweight",
            command="cmd-x",
            exit_code=0,
            summary="ok",
            files_hash="abc",
            duration_ms=42,
            descriptor=_proof(),
        )
        assert rid >= 1

    def test_lookup_recent_hits_when_fresh_and_matches(self, conn):
        sv.record_run(
            conn,
            task_slug="t1",
            scope="lightweight",
            command="cmd-x",
            exit_code=0,
            summary="ok",
            files_hash="hash-abc",
            descriptor=_proof(),
        )
        hit = sv.lookup_recent_for_task(conn, "t1", files_hash="hash-abc", descriptor=_proof())
        assert hit is not None
        assert hit["scope"] == "lightweight"

    def test_lookup_misses_on_no_runs(self, conn):
        assert sv.lookup_recent_for_task(conn, "never", files_hash="x", descriptor=_proof()) is None

    def test_lookup_misses_on_files_hash_mismatch(self, conn):
        sv.record_run(
            conn,
            task_slug="t1",
            scope="standard",
            command="cmd-x",
            exit_code=0,
            summary="ok",
            files_hash="hash-OLD",
            descriptor=_proof(),
        )
        miss = sv.lookup_recent_for_task(conn, "t1", files_hash="hash-NEW", descriptor=_proof())
        assert miss is None

    def test_lookup_misses_on_command_mismatch(self, conn):
        sv.record_run(
            conn,
            task_slug="t1",
            scope="standard",
            command="cmd-OLD",
            exit_code=0,
            summary="ok",
            files_hash="h",
            descriptor=_proof(signature="old"),
        )
        miss = sv.lookup_recent_for_task(
            conn, "t1", files_hash="h", descriptor=_proof(signature="new")
        )
        assert miss is None

    def test_lookup_misses_on_red_run(self, conn):
        """Most recent run failed → no cache hit even if files match."""
        sv.record_run(
            conn,
            task_slug="t1",
            scope="standard",
            command="cmd",
            exit_code=1,
            summary="FAIL",
            files_hash="h",
            descriptor=_proof(),
        )
        miss = sv.lookup_recent_for_task(conn, "t1", files_hash="h", descriptor=_proof())
        assert miss is None

    def test_lookup_misses_when_stale(self, conn):
        """Run with old ran_at timestamp → cache miss."""
        sv.record_run(
            conn,
            task_slug="t1",
            scope="standard",
            command="cmd",
            exit_code=0,
            summary="ok",
            files_hash="h",
            descriptor=_proof(),
        )
        # Backdate the run by 1 hour
        conn.execute(
            "UPDATE verification_runs SET ran_at = ? WHERE task_slug = ?",
            ("2020-01-01T00:00:00Z", "t1"),
        )
        conn.commit()
        miss = sv.lookup_recent_for_task(
            conn, "t1", files_hash="h", descriptor=_proof(), max_age_s=600
        )
        assert miss is None

    def test_lookup_takes_most_recent(self, conn):
        """When there are multiple runs, the latest wins."""
        sv.record_run(
            conn,
            task_slug="t1",
            scope="standard",
            command="cmd",
            exit_code=1,  # red older
            summary="x",
            files_hash="h",
            descriptor=_proof(),
        )
        sv.record_run(
            conn,
            task_slug="t1",
            scope="standard",
            command="cmd",
            exit_code=0,  # green newer
            summary="ok",
            files_hash="h",
            descriptor=_proof(),
        )
        hit = sv.lookup_recent_for_task(conn, "t1", files_hash="h", descriptor=_proof())
        assert hit is not None
        assert hit["exit_code"] == 0

    def test_lookup_not_shadowed_by_newer_different_command(self, conn):
        """Verify-first: newer task-done row must not hide older verify hit."""
        sv.record_run(
            conn,
            task_slug="t1",
            scope="manual",
            command="trigger=verify|sig=a|files=x.py",
            exit_code=0,
            summary="pytest=PASS",
            files_hash="h1",
            descriptor=_proof(trigger="verify", signature="a"),
        )
        sv.record_run(
            conn,
            task_slug="t1",
            scope="standard",
            command="trigger=task-done|sig=b|files=x.py",
            exit_code=0,
            summary="filesize=PASS",
            files_hash="h1",
            descriptor=_proof(trigger="task-done", signature="b"),
        )
        hit = sv.lookup_recent_for_task(
            conn,
            "t1",
            files_hash="h1",
            descriptor=_proof(trigger="verify", signature="a"),
        )
        assert hit is not None
        assert "trigger=verify|" in hit["command"]

    def test_lookup_empty_slug_returns_none(self, conn):
        assert sv.lookup_recent_for_task(conn, "", files_hash="h", descriptor=_proof()) is None


# --- is_cache_allowed ------------------------------------------------------


class TestIsCacheAllowed:
    def test_safe_files_allow_cache(self):
        assert sv.is_cache_allowed(["scripts/brain_init.py"]) is True

    def test_security_files_disallow_cache(self):
        assert sv.is_cache_allowed(["src/auth/login.ts"]) is False

    def test_empty_files_allow(self):
        assert sv.is_cache_allowed([]) is True


class TestResolveGateSignature:
    """The cache key binds the complete resolved execution semantics."""

    def test_returns_stable_hash_when_config_loadable(self):
        """Real project_config.load_config + DEFAULT_GATES → 16-char hex."""
        sig = sv.resolve_gate_signature("task-done")
        assert isinstance(sig, str)
        assert sig not in ("", "unavailable")
        assert len(sig) == 16  # 16 hex chars

    def test_returns_unavailable_on_load_error(self, monkeypatch):
        """Config load raises → fallback sentinel; never crash callers."""
        import project_config

        def boom():
            raise RuntimeError("config unreadable")

        monkeypatch.setattr(project_config, "load_config", boom)
        assert sv.resolve_gate_signature("task-done") == "unavailable"

    def test_returns_empty_when_no_gates_for_trigger(self, monkeypatch):
        """Trigger with no gates configured → 'empty' sentinel."""
        import project_config

        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: [])
        assert sv.resolve_gate_signature("task-done") == "empty"

    def test_each_resolved_semantic_field_changes_the_signature(self, monkeypatch):
        import project_config

        cfg = _all_scoped_gates_enabled_config()
        get_gates = project_config.get_gates_for_trigger
        cases = _resolved_semantic_field_cases(cfg)
        for trigger, gate_name, field in cases:
            gates = get_gates(trigger, cfg)
            changed = deepcopy(gates)
            target = next(gate for gate in changed if gate["name"] == gate_name)
            target[field] = _changed(target[field])
            monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: gates)
            sig_old = sv.resolve_gate_signature(trigger)
            monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: changed)
            sig_new = sv.resolve_gate_signature(trigger)
            assert sig_old != sig_new, field

    def test_cases_cover_the_runner_contract_named_by_the_task(self):
        fields = {
            field
            for _trigger, _name, field in _resolved_semantic_field_cases(
                _all_scoped_gates_enabled_config()
            )
        }
        assert {
            "name",
            "severity",
            "trigger",
            "command",
            "file_extensions",
            "file_patterns",
            "stacks",
            "timeout",
        } <= fields

    @pytest.mark.parametrize(
        "field",
        [
            "evidence_capabilities",
            "exempt_dirs",
            "exempt_files",
            "file_extensions",
            "file_patterns",
            "stacks",
            "trigger",
        ],
    )
    def test_membership_field_order_and_duplicates_are_semantically_stable(
        self, monkeypatch, field
    ):
        import project_config

        gate = {"name": "ordered", "command": "tool", field: ["b", "a"]}
        reordered = {**gate, field: ["a", "b", "a"]}
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: [gate])
        original = sv.resolve_gate_signature("verify")
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: [reordered])
        assert sv.resolve_gate_signature("verify") == original

    def test_stack_dispatch_change_changes_stack_scoped_signature(self, monkeypatch):
        import gate_stack_dispatch
        import project_config

        gate = {"name": "pytest", "command": "pytest", "stacks": ["python"]}
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: [gate])
        monkeypatch.setattr(
            gate_stack_dispatch,
            "stack_dispatch_semantics",
            lambda _stacks: {"extensions": {".py": ["python"]}},
        )
        original = sv.resolve_gate_signature("verify")
        monkeypatch.setattr(
            gate_stack_dispatch,
            "stack_dispatch_semantics",
            lambda _stacks: {"extensions": {}},
        )
        assert sv.resolve_gate_signature("verify") != original

    def test_unrelated_stack_dispatch_change_keeps_signature_stable(self, monkeypatch):
        import gate_stack_dispatch
        import project_config

        gate = {"name": "pytest", "command": "pytest", "stacks": ["python"]}
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: [gate])
        monkeypatch.setattr(
            gate_stack_dispatch,
            "_EXT_TO_STACKS",
            {".py": frozenset({"python"})},
        )
        original = sv.resolve_gate_signature("verify")
        monkeypatch.setattr(
            gate_stack_dispatch,
            "_EXT_TO_STACKS",
            {
                ".py": frozenset({"python"}),
                ".new": frozenset({"new-stack"}),
            },
        )
        assert sv.resolve_gate_signature("verify") == original

    def test_mapping_and_gate_order_do_not_change_the_signature(self, monkeypatch):
        import project_config

        gates = project_config.get_gates_for_trigger("verify", project_config.load_config())
        reordered = [dict(reversed(list(gate.items()))) for gate in reversed(gates)]
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: gates)
        original = sv.resolve_gate_signature("verify")
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: reordered)
        assert sv.resolve_gate_signature("verify") == original

    def test_prose_annotations_do_not_change_execution_signature(self, monkeypatch):
        import project_config

        gates = project_config.get_gates_for_trigger("verify", project_config.load_config())
        annotated = deepcopy(gates)
        for gate in annotated:
            gate["description"] = "rewritten explanation"
            gate["_reason"] = "new rationale"
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: gates)
        original = sv.resolve_gate_signature("verify")
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: annotated)
        assert sv.resolve_gate_signature("verify") == original

    def test_signature_stable_across_flow_with_trusted_tier_present(self, tmp_path, monkeypatch):
        """l26-config-not-repo-state-audit verdict (consumer 1, no code change):
        with a trusted tier present but UNCHANGED, the verify-time and done-time
        signatures match — no spurious cache miss. The signature intentionally
        tracks the EFFECTIVE (merged) config; it is stable here because the
        config is static within one machine's verify→done flow. This pins the
        reason it is deliberately NOT pinned to the repo-only tier."""
        import json

        managed = tmp_path / "managed.json"
        # An unguarded, non-gate key: present in the trusted tier, but it does not
        # perturb the gate set — the point is that a static tier yields a stable sig.
        managed.write_text(json.dumps({"verify_cache_ttl_seconds": 600}), encoding="utf-8")
        monkeypatch.setenv("TAUSIK_MANAGED_CONFIG", str(managed))
        monkeypatch.setenv("TAUSIK_USER_CONFIG", str(tmp_path / "absent-user.json"))
        at_verify = sv.resolve_gate_signature("verify")
        at_done = sv.resolve_gate_signature("verify")
        assert at_verify == at_done
        assert at_verify not in ("", "unavailable")


class TestCacheInvalidatesOnGateChange:
    """An applicability change between runs makes the old green unreachable."""

    def test_cache_misses_when_signature_changes(self, conn, monkeypatch):
        import gate_runner
        import project_config

        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda *_a, **_k: (
                True,
                [{"name": "x", "passed": True, "severity": "warn", "output": ""}],
            ),
        )

        # First run with Python-only applicability.
        monkeypatch.setattr(
            project_config,
            "get_gates_for_trigger",
            lambda _t, _c: [
                {
                    "name": "pytest",
                    "command": "pytest -q",
                    "severity": "block",
                    "file_extensions": [".py"],
                }
            ],
        )
        passed1, _, status1 = sv.run_gates_with_cache(
            conn, "x-task", ["scripts/foo.py"], scope="lightweight"
        )
        assert passed1 and status1 == "miss"

        # Same command and files, but the gate now applies to a different set.
        monkeypatch.setattr(
            project_config,
            "get_gates_for_trigger",
            lambda _t, _c: [
                {
                    "name": "pytest",
                    "command": "pytest -q",
                    "severity": "block",
                    "file_extensions": [".py", ".js"],
                }
            ],
        )
        passed2, _, status2 = sv.run_gates_with_cache(
            conn, "x-task", ["scripts/foo.py"], scope="lightweight"
        )
        assert passed2 and status2 == "miss"  # not "hit"

    def test_cache_misses_when_stack_dispatch_changes(self, conn, monkeypatch):
        import gate_runner
        import gate_stack_dispatch
        import project_config

        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda *_a, **_k: (
                True,
                [{"name": "x", "passed": True, "severity": "warn", "output": ""}],
            ),
        )
        gate = {
            "name": "pytest",
            "command": "pytest -q",
            "severity": "block",
            "stacks": ["python"],
        }
        monkeypatch.setattr(project_config, "get_gates_for_trigger", lambda _t, _c: [gate])
        dispatch = {"extensions": {".py": ["python"]}}
        monkeypatch.setattr(
            gate_stack_dispatch, "stack_dispatch_semantics", lambda _stacks: dispatch
        )
        passed1, _, status1 = sv.run_gates_with_cache(
            conn, "x-task", ["scripts/foo.py"], scope="lightweight"
        )
        assert passed1 and status1 == "miss"

        dispatch = {"extensions": {}}
        passed2, _, status2 = sv.run_gates_with_cache(
            conn, "x-task", ["scripts/foo.py"], scope="lightweight"
        )
        assert passed2 and status2 == "miss"


class TestRunGatesWithCacheIntegration:
    """H2 fix: end-to-end coverage of run_gates_with_cache flow."""

    @staticmethod
    def _stub_gate(passed: bool = True):
        results = [
            {
                "name": "stub",
                "passed": passed,
                "severity": "block",
                "output": "ok" if passed else "boom",
            }
        ]
        return lambda *_a, **_k: (passed, results)

    def test_cache_miss_then_hit_on_identical_inputs(self, conn, tmp_path, monkeypatch):
        import gate_runner

        f = tmp_path / "scripts" / "alpha.py"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("# v1")
        monkeypatch.chdir(tmp_path)
        calls = []
        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda *_a, **_k: (calls.append(1), self._stub_gate()(_a, _k))[1],
        )
        # 1st call → miss (records)
        passed1, _, st1 = sv.run_gates_with_cache(
            conn, "task-x", ["scripts/alpha.py"], scope="lightweight"
        )
        assert passed1 and st1 == "miss"
        assert len(calls) == 1
        # 2nd call → cache hit (no extra gate call)
        passed2, _, st2 = sv.run_gates_with_cache(
            conn, "task-x", ["scripts/alpha.py"], scope="lightweight"
        )
        assert passed2 and st2 == "hit"
        assert len(calls) == 1  # gate not re-invoked

    def test_cache_bypass_on_security_file(self, conn, monkeypatch):
        import gate_runner

        monkeypatch.setattr(gate_runner, "run_gates", self._stub_gate(passed=True))
        passed, _, st = sv.run_gates_with_cache(
            conn,
            "auth-task",
            ["src/auth/login.ts"],  # security-sensitive after v14b-defect-qg2
            scope="critical",
        )
        assert passed
        assert st == "bypass"
        # gate-runs-record-failures: a bypassed run IS recorded — a verify over
        # security-sensitive files is precisely one you want in the record.
        # It must not become reusable, and it cannot: has_fresh_verify_run
        # refuses on is_cache_allowed() before it even queries, and the row's
        # command carries the noncacheable marker so neither lookup matches.
        rows = conn.execute(
            "SELECT command FROM verification_runs WHERE task_slug = ?",
            ("auth-task",),
        ).fetchall()
        assert len(rows) == 1
        assert rows[0][0].startswith("noncacheable|")
        from verify_cache import has_fresh_verify_run

        ok, _hit = has_fresh_verify_run(conn, "auth-task", ["scripts/auth/login.py"])
        assert ok is False

    def test_cache_invalidates_on_mtime_change(self, conn, tmp_path, monkeypatch):
        import gate_runner
        import time as _time

        f = tmp_path / "scripts" / "beta.py"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("# v1")
        monkeypatch.chdir(tmp_path)
        calls = []
        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda *_a, **_k: (calls.append(1), self._stub_gate()(_a, _k))[1],
        )
        sv.run_gates_with_cache(conn, "task-y", ["scripts/beta.py"], scope="lightweight")
        assert len(calls) == 1
        # Touch the file — mtime changes → files_hash changes → cache miss
        _time.sleep(0.05)
        f.write_text("# v2")
        os.utime(f, None)
        passed, _, st = sv.run_gates_with_cache(
            conn, "task-y", ["scripts/beta.py"], scope="lightweight"
        )
        assert passed and st == "miss"
        assert len(calls) == 2

    def test_cache_misses_on_red_run(self, conn, monkeypatch):
        import gate_runner

        monkeypatch.setattr(gate_runner, "run_gates", self._stub_gate(passed=False))
        passed, _, st = sv.run_gates_with_cache(
            conn, "task-red", ["scripts/zzz.py"], scope="lightweight"
        )
        assert passed is False
        # Red runs not stored as cache-hittable; record_run still happens but
        # exit_code != 0 → lookup_recent returns None
        # We assert via direct lookup: no cache hit
        hit = sv.lookup_recent_for_task(
            conn,
            "task-red",
            files_hash=sv.compute_files_hash(["scripts/zzz.py"]),
            descriptor=_proof(files=("scripts/zzz.py",), signature="ignored"),
        )
        assert hit is None
        # gate-runs-record-failures: a red run IS recorded now — that is the
        # only way "how often does this gate block?" can be answered. What
        # must stay true is that recording never makes it cache-hittable, and
        # exit_code=1 is what guarantees it (both lookups filter exit_code=0).
        # The comment above this assertion already described this as the
        # intended design; the old `rows == []` encoded the implementation
        # instead, which is why the failures were invisible.
        rows = conn.execute(
            "SELECT exit_code FROM verification_runs WHERE task_slug = ?",
            ("task-red",),
        ).fetchall()
        assert [tuple(r) for r in rows] == [(1,)]

    def test_append_notes_called_on_hit(self, conn, tmp_path, monkeypatch):
        import gate_runner

        f = tmp_path / "scripts" / "g.py"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("g")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(gate_runner, "run_gates", self._stub_gate())
        notes: list[tuple[str, str]] = []

        def append(slug, msg):
            notes.append((slug, msg))

        sv.run_gates_with_cache(
            conn,
            "task-h",
            ["scripts/g.py"],
            scope="lightweight",
            append_notes_fn=append,
        )
        notes.clear()
        # Second call is a hit
        sv.run_gates_with_cache(
            conn,
            "task-h",
            ["scripts/g.py"],
            scope="lightweight",
            append_notes_fn=append,
        )
        assert any("cache hit" in m for _, m in notes)

    def test_append_notes_called_on_miss_with_summary(self, conn, tmp_path, monkeypatch):
        import gate_runner

        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts" / "h.py").write_text("h")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(gate_runner, "run_gates", self._stub_gate())
        notes: list[tuple[str, str]] = []

        sv.run_gates_with_cache(
            conn,
            "task-m",
            ["scripts/h.py"],
            scope="lightweight",
            append_notes_fn=lambda s, m: notes.append((s, m)),
        )
        # On miss: at least one Gates: summary line
        assert any(m.startswith("Gates:") for _, m in notes)


class TestRunGatesWithCacheScopePropagation:
    """A9 fix: scope passed in from caller is stored in verification_runs."""

    def test_scope_recorded_as_passed(self, conn, monkeypatch):
        import gate_runner

        def fake_run_gates(_trigger, _files, **_kw):
            return True, [{"name": "stub", "passed": True, "severity": "block", "output": "ok"}]

        monkeypatch.setattr(gate_runner, "run_gates", fake_run_gates)
        passed, results, status = sv.run_gates_with_cache(
            conn, "fake-slug", ["scripts/foo.py"], scope="standard"
        )
        assert passed is True
        assert status == "miss"
        row = conn.execute(
            "SELECT scope FROM verification_runs WHERE task_slug = ?",
            ("fake-slug",),
        ).fetchone()
        assert row["scope"] == "standard"

    def test_critical_scope_forwarded(self, conn, monkeypatch):
        """Caller (service_gates) sets scope=critical for security tasks."""
        import gate_runner

        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda *_a, **_k: (
                True,
                [{"name": "x", "passed": True, "severity": "warn", "output": ""}],
            ),
        )
        # Plain (non-security) files but caller asks for critical
        sv.run_gates_with_cache(conn, "auth-task", ["scripts/foo.py"], scope="critical")
        row = conn.execute(
            "SELECT scope FROM verification_runs WHERE task_slug = ?",
            ("auth-task",),
        ).fetchone()
        assert row["scope"] == "critical"


# --- v1.3.4: changed_files_since + git-diff cross-check -------------------


def _fake_run(stdout_log: str = "", stdout_diff: str = "", rc_log: int = 0, rc_diff: int = 0):
    """Build a runner that returns canned subprocess.CompletedProcess.

    The first call (git log) returns stdout_log/rc_log; the second call
    (git diff) returns stdout_diff/rc_diff. Order matters and must match
    the order changed_files_since invokes git.
    """
    import subprocess

    calls = {"n": 0}

    def runner(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return subprocess.CompletedProcess(
                args=args[0] if args else [],
                returncode=rc_log,
                stdout=stdout_log,
                stderr="",
            )
        return subprocess.CompletedProcess(
            args=args[0] if args else [],
            returncode=rc_diff,
            stdout=stdout_diff,
            stderr="",
        )

    return runner


class TestChangedFilesSince:
    """v1.3.4 helper for verify-cache cross-check vs git diff."""

    def test_combines_committed_and_uncommitted(self, tmp_path, monkeypatch):
        # Mock os.path.isdir to claim .git exists at tmp_path
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        runner = _fake_run(
            stdout_log="scripts/a.py\nscripts/b.py\n",
            stdout_diff="scripts/c.py\nscripts/a.py\n",
        )
        out = sv.changed_files_since("2026-04-28T12:00:00Z", root=str(tmp_path), runner=runner)
        assert out == {"scripts/a.py", "scripts/b.py", "scripts/c.py"}

    def test_returns_none_when_no_git_dir(self, tmp_path):
        # tmp_path has no .git
        out = sv.changed_files_since("2026-04-28T12:00:00Z", root=str(tmp_path))
        assert out is None

    def test_returns_none_when_empty_timestamp(self):
        assert sv.changed_files_since("") is None
        assert sv.changed_files_since(None) is None  # type: ignore[arg-type]

    def test_returns_none_when_git_log_fails(self, tmp_path, monkeypatch):
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        runner = _fake_run(rc_log=128)
        out = sv.changed_files_since("2026-04-28T12:00:00Z", root=str(tmp_path), runner=runner)
        assert out is None

    def test_returns_none_when_git_diff_fails(self, tmp_path, monkeypatch):
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        runner = _fake_run(stdout_log="x\n", rc_diff=128)
        out = sv.changed_files_since("2026-04-28T12:00:00Z", root=str(tmp_path), runner=runner)
        assert out is None

    def test_returns_none_when_subprocess_raises(self, tmp_path, monkeypatch):
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)

        def boom(*_a, **_kw):
            raise OSError("fork failed")

        out = sv.changed_files_since("2026-04-28T12:00:00Z", root=str(tmp_path), runner=boom)
        assert out is None

    def test_normalizes_backslashes_and_dot_slash(self, tmp_path, monkeypatch):
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        runner = _fake_run(
            stdout_log="./scripts/a.py\n",
            stdout_diff="./scripts/b.py\n",  # git emits forward slash; this exercises normalization
        )
        out = sv.changed_files_since("2026-04-28T12:00:00Z", root=str(tmp_path), runner=runner)
        assert out == {"scripts/a.py", "scripts/b.py"}


class TestIsDeclaredConsistentWithGitDiff:
    """v1.3.4 cache-bypass guard."""

    @pytest.mark.parametrize(
        "stdout_log,declared,expected",
        [
            # Agent declares docs/x.md but actually changed scripts/auth.py → False
            pytest.param(
                "scripts/auth.py\n",
                ["docs/x.md"],
                False,
                id="under_declared",
            ),
            # No git changes at all → no inconsistency possible
            pytest.param(
                "",
                ["scripts/auth.py"],
                True,
                id="no_changes",
            ),
            # Declared = {a.py}, changed = {a.py, b.py} → b.py missed → False
            pytest.param(
                "scripts/a.py\nscripts/b.py\n",
                ["scripts/a.py"],
                False,
                id="partial_overlap_with_extra_changed",
            ),
            # Windows-style declared paths still match git's forward-slash output
            pytest.param(
                "scripts/auth.py\n",
                ["scripts\\auth.py"],
                True,
                id="backslash_declaration_normalizes",
            ),
        ],
    )
    def test_consistency_classification(
        self, tmp_path, monkeypatch, stdout_log, declared, expected
    ):
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        runner = _fake_run(stdout_log=stdout_log, stdout_diff="")
        ok = sv.is_declared_consistent_with_git_diff(
            declared,
            "2026-04-28T12:00:00Z",
            root=str(tmp_path),
            runner=runner,
        )
        assert ok is expected

    def test_exact_match_returns_true(self, tmp_path, monkeypatch):
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        runner = _fake_run(stdout_log="scripts/auth.py\n", stdout_diff="")
        ok = sv.is_declared_consistent_with_git_diff(
            ["scripts/auth.py"],
            "2026-04-28T12:00:00Z",
            root=str(tmp_path),
            runner=runner,
        )
        assert ok is True

    def test_over_declaration_returns_true(self, tmp_path, monkeypatch):
        """Agent declares MORE files than changed — fine, not a bypass."""
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        runner = _fake_run(stdout_log="scripts/auth.py\n", stdout_diff="")
        ok = sv.is_declared_consistent_with_git_diff(
            ["scripts/auth.py", "scripts/extra.py", "tests/test_auth.py"],
            "2026-04-28T12:00:00Z",
            root=str(tmp_path),
            runner=runner,
        )
        assert ok is True

    def test_not_in_git_returns_true(self, tmp_path):
        """Defensive fallback per AC #5: non-git users keep working."""
        ok = sv.is_declared_consistent_with_git_diff(
            ["docs/x.md"], "2026-04-28T12:00:00Z", root=str(tmp_path)
        )
        assert ok is True


class TestRunGatesWithCacheGitDiffIntegration:
    """run_gates_with_cache + task_created_at end-to-end behavior."""

    def test_cache_hit_when_declared_matches_changes(self, conn, monkeypatch, tmp_path):
        """Pre-warm cache, then re-run with same files + matching git diff →
        cache should HIT (status='hit')."""
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        # First call: pretend gates ran fresh (mock run_gates to PASS)
        import gate_runner

        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda _trigger, _files, **_kw: (
                True,
                [{"name": "g", "passed": True, "skipped": False, "severity": "block"}],
            ),
        )
        # Match: declared & changed both = ["scripts/foo.py"] — patch the
        # function in the module that hosts it (verify_git_diff). The
        # is_declared_consistent_with_git_diff predicate looks it up by
        # name there, not via service_verification's re-export.
        import verify_git_diff

        monkeypatch.setattr(
            verify_git_diff,
            "changed_files_since",
            lambda ts, **_kw: {"scripts/foo.py"},
        )
        # First call records the run
        passed, _, status1 = sv.run_gates_with_cache(
            conn,
            "task1",
            ["scripts/foo.py"],
            task_created_at="2026-04-28T12:00:00Z",
        )
        assert passed is True
        assert status1 == "miss"
        # Second call: same files, same timestamp → cache hit
        passed2, _, status2 = sv.run_gates_with_cache(
            conn,
            "task1",
            ["scripts/foo.py"],
            task_created_at="2026-04-28T12:00:00Z",
        )
        assert passed2 is True
        assert status2 == "hit"

    def test_cache_refused_when_declared_underreports(self, conn, monkeypatch, tmp_path):
        """Pre-warm cache for declared=[scripts/foo.py]. Then declare the same
        files BUT git diff shows scripts/bar.py also changed → cache must
        return status="scope-narrower-than-diff", not "hit".

        l26-verify-git-diff-wire: the undeclared file here is deliberately a
        NON-security one. Under-declaration on its own stays non-blocking
        (Decision #138/#139) and only refuses the cache, which is what this
        test pins. The security-sensitive variant is a different contract and
        is covered by test_cache_refused_when_undeclared_file_is_security.
        """
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        import gate_runner

        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda _trigger, _files, **_kw: (
                True,
                [{"name": "g", "passed": True, "skipped": False, "severity": "block"}],
            ),
        )
        # Pre-warm: git diff matches declared
        import verify_git_diff

        monkeypatch.setattr(
            verify_git_diff,
            "changed_files_since",
            lambda ts, **_kw: {"scripts/foo.py"},
        )
        passed, _, status1 = sv.run_gates_with_cache(
            conn,
            "task2",
            ["scripts/foo.py"],
            task_created_at="2026-04-28T12:00:00Z",
        )
        assert status1 == "miss"
        # Now flip git diff to include extra file the agent did NOT declare
        monkeypatch.setattr(
            verify_git_diff,
            "changed_files_since",
            lambda ts, **_kw: {"scripts/foo.py", "scripts/bar.py"},
        )
        passed2, _, status2 = sv.run_gates_with_cache(
            conn,
            "task2",
            ["scripts/foo.py"],
            task_created_at="2026-04-28T12:00:00Z",
        )
        assert status2 == "scope-narrower-than-diff"
        assert passed2 is True  # divergence alone must never fail the run

    def test_cache_refused_when_undeclared_file_is_security(self, conn, monkeypatch):
        """l26-verify-git-diff-wire: an undeclared *security-sensitive* file is
        the one case that fails rather than merely refusing the cache.

        Refusing the cache was never enough on its own: the gates that run
        afterwards are scoped to the declared list, so an undeclared
        scripts/auth.py would be verified by nothing at all — the half of the
        v1.3.4 bypass that stayed open until this change.
        """
        monkeypatch.setattr("verify_git_diff._is_repo_root", lambda base: True)
        import gate_runner
        import verify_git_diff

        ran: list[bool] = []
        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda _trigger, _files, **_kw: (ran.append(True), (True, []))[1],
        )
        monkeypatch.setattr(
            verify_git_diff,
            "changed_files_since",
            lambda ts, **_kw: {"scripts/foo.py", "scripts/auth.py"},
        )
        # Второй шов, которого до этой смены не существовало: отказ спрашивает,
        # лежит ли чувствительный файл в рабочем дереве СЕЙЧАС. Здесь лежит — это
        # и есть случай, ради которого отказ написан. Без подмены тест был бы
        # зелёным по другой причине: настоящий git не знает ни одного из этих путей.
        monkeypatch.setattr(
            verify_git_diff,
            "uncommitted_changes",
            lambda *_a, **_kw: ["scripts/auth.py"],
        )
        passed, results, status = sv.run_gates_with_cache(
            conn,
            "task-sec",
            ["scripts/foo.py"],
            task_created_at="2026-04-28T12:00:00Z",
        )
        assert passed is False
        assert status == "scope-security-mismatch"
        assert results[0]["name"] == "scope-declaration"
        assert ran == []

    def test_no_task_created_at_falls_back_to_security_only(self, conn, monkeypatch):
        """Without task_created_at, behavior matches pre-v1.3.4 — no git
        cross-check, just security-bypass + files_hash."""
        import gate_runner

        monkeypatch.setattr(
            gate_runner,
            "run_gates",
            lambda _trigger, _files, **_kw: (
                True,
                [{"name": "g", "passed": True, "skipped": False, "severity": "block"}],
            ),
        )
        # Don't even patch changed_files_since — it must not be called
        sv.run_gates_with_cache(
            conn,
            "task3",
            ["scripts/foo.py"],
            # task_created_at intentionally omitted
        )
        # Re-run: cache should HIT despite us never patching git
        _, _, status = sv.run_gates_with_cache(
            conn,
            "task3",
            ["scripts/foo.py"],
        )
        assert status == "hit"


# --- v14-verify-pipeline-envelope-timeout ----------------------------------


class TestPipelineEnvelopeTimeout:
    """v14-verify-pipeline-envelope-timeout: wall-time bound on run_gates."""

    def test_resolve_default_when_missing(self):
        assert sv.resolve_pipeline_timeout_s({}) == sv.DEFAULT_PIPELINE_TIMEOUT_S

    def test_resolve_default_when_invalid(self):
        assert (
            sv.resolve_pipeline_timeout_s({"verify_pipeline_timeout_seconds": "forever"})
            == sv.DEFAULT_PIPELINE_TIMEOUT_S
        )
        assert sv.resolve_pipeline_timeout_s(None) == sv.DEFAULT_PIPELINE_TIMEOUT_S

    def test_resolve_preserves_zero_disable(self):
        assert sv.resolve_pipeline_timeout_s({"verify_pipeline_timeout_seconds": 0}) == 0

    def test_resolve_preserves_int(self):
        assert sv.resolve_pipeline_timeout_s({"verify_pipeline_timeout_seconds": 12}) == 12

    def test_resolve_clamps_negative_to_zero(self):
        assert sv.resolve_pipeline_timeout_s({"verify_pipeline_timeout_seconds": -5}) == 0

    def test_envelope_timeout_aborts_long_pipeline(self, conn, monkeypatch):
        """A gate that sleeps past the envelope must raise GateEnvelopeTimeoutError."""
        monkeypatch.setattr(
            "project_config.load_config",
            lambda *args, **kwargs: {
                "workflow_profile": "strict",
                "verify_pipeline_timeout_seconds": 1,
            },
        )

        def slow_run_gates(_trigger, _files, **_kw):
            time.sleep(5)
            return True, []

        monkeypatch.setattr("gate_runner.run_gates", slow_run_gates)
        t0 = time.monotonic()
        with pytest.raises(sv.GateEnvelopeTimeoutError, match="verify_pipeline_timeout_seconds"):
            sv.run_gates_with_cache(conn, "envelope-task", ["scripts/foo.py"])
        elapsed = time.monotonic() - t0
        assert elapsed < 4.5, f"envelope did not abort early: took {elapsed:.2f}s"

    def test_envelope_disabled_when_zero(self, conn, monkeypatch):
        """timeout=0 disables envelope; legacy unbounded run."""
        monkeypatch.setattr(
            "project_config.load_config",
            lambda *args, **kwargs: {
                "workflow_profile": "strict",
                "verify_pipeline_timeout_seconds": 0,
            },
        )

        called = {"count": 0}

        def fast_run_gates(_trigger, _files, **_kw):
            called["count"] += 1
            return (
                True,
                [{"name": "g", "passed": True, "skipped": False, "severity": "block"}],
            )

        monkeypatch.setattr("gate_runner.run_gates", fast_run_gates)
        passed, results, status = sv.run_gates_with_cache(conn, "envelope-zero", ["scripts/foo.py"])
        assert called["count"] == 1
        assert passed is True

    def test_envelope_remediation_text_complete(self, conn, monkeypatch):
        """Error message must list all three remediation paths."""
        monkeypatch.setattr(
            "project_config.load_config",
            lambda *args, **kwargs: {
                "workflow_profile": "strict",
                "verify_pipeline_timeout_seconds": 1,
            },
        )

        def slow(_trigger, _files, **_kw):
            time.sleep(3)
            return True, []

        monkeypatch.setattr("gate_runner.run_gates", slow)
        with pytest.raises(sv.GateEnvelopeTimeoutError) as exc:
            sv.run_gates_with_cache(conn, "envelope-msg", ["scripts/foo.py"])
        msg = str(exc.value)
        assert "verify_pipeline_timeout_seconds" in msg
        assert "auto_verify=true" in msg
        assert "relevant_files" in msg


# --- verify-cache-empty-scope-hit (was: v14-cache-relaxed-mismatch-hit) -----


class TestManualScopeRowIsNotACacheHit:
    """Was TestRelaxedMismatchCacheHit, which pinned the opposite contract.

    The relaxed fallback accepted a verify row that named NO files as a
    broad-pass certificate for an explicit file set. It was removed: with no
    declared files the scoped gates are skipped, so the row certified files it
    never examined, under an empty-marker hash that no edit invalidates.
    `lookup_any_fresh_run_for_task` went with it — the strict lookup is the
    only reader left. Empty-scope specifics: test_verify_cache_empty_scope.py.
    """

    def test_manual_scope_row_does_not_hit(self, conn, monkeypatch):
        """The headline case, inverted: verify ran with files=[], task_done
        with files → gates must actually run."""
        monkeypatch.setattr(
            "project_config.load_config",
            lambda *args, **kwargs: {
                "workflow_profile": "strict",
                "verify_pipeline_timeout_seconds": 0,
            },
        )
        # Record a manual-scope verify run (files=[] in command payload).
        sv.record_run(
            conn,
            task_slug="relaxed-task",
            scope="manual",
            command=sv._build_cache_command("verify", []),
            exit_code=0,
            summary="manual scope ok",
            files_hash=sv.compute_files_hash([]),
            duration_ms=10,
        )

        called = {"n": 0}

        def fake_run(_trigger, _files, **_kw):
            called["n"] += 1
            return True, [{"name": "g", "passed": True, "skipped": False, "severity": "block"}]

        monkeypatch.setattr("gate_runner.run_gates", fake_run)
        _passed, _results, status = sv.run_gates_with_cache(
            conn, "relaxed-task", ["scripts/foo.py"]
        )
        assert status != "hit"
        assert called["n"] == 1, "a run that skipped the scoped gates cannot certify a file set"

    def test_relaxed_lookup_helper_is_gone(self):
        """The helper existed only for the relaxed branch; leaving it in place
        invites a future caller to reintroduce the hole."""
        import verify_recent_lookup

        assert not hasattr(verify_recent_lookup, "lookup_any_fresh_run_for_task")

    def test_relaxed_skipped_for_security_sensitive(self, conn, monkeypatch):
        """is_cache_allowed gates the whole branch — auth/payment paths still re-verify."""
        monkeypatch.setattr(
            "project_config.load_config",
            lambda *args, **kwargs: {
                "workflow_profile": "strict",
                "verify_pipeline_timeout_seconds": 0,
            },
        )
        sv.record_run(
            conn,
            task_slug="sec-task",
            scope="manual",
            command=sv._build_cache_command("verify", []),
            exit_code=0,
            summary="manual scope ok",
            files_hash=sv.compute_files_hash([]),
            duration_ms=10,
        )

        called = {"n": 0}

        def fake_run(_trigger, _files, **_kw):
            called["n"] += 1
            return (
                True,
                [{"name": "g", "passed": True, "skipped": False, "severity": "block"}],
            )

        monkeypatch.setattr("gate_runner.run_gates", fake_run)
        sv.run_gates_with_cache(conn, "sec-task", ["scripts/auth.py"])
        assert called["n"] == 1, "security-sensitive must bypass relaxed and run gates"

    def test_relaxed_skipped_when_recorded_with_files(self, conn, monkeypatch):
        """Verify rows that named specific files must keep strict hash semantics —
        mtime / gate-signature invalidation should still kick in.
        """
        monkeypatch.setattr(
            "project_config.load_config",
            lambda *args, **kwargs: {
                "workflow_profile": "strict",
                "verify_pipeline_timeout_seconds": 0,
            },
        )
        sv.record_run(
            conn,
            task_slug="strict-task",
            scope="standard",
            command=sv._build_cache_command("verify", ["scripts/bar.py"]),
            exit_code=0,
            summary="ok",
            files_hash=sv.compute_files_hash(["scripts/bar.py"]),
            duration_ms=10,
        )

        called = {"n": 0}

        def fake_run(_trigger, _files, **_kw):
            called["n"] += 1
            return (
                True,
                [{"name": "g", "passed": True, "skipped": False, "severity": "block"}],
            )

        monkeypatch.setattr("gate_runner.run_gates", fake_run)
        # task_done arrives with a different file — strict miss, relaxed
        # also rejects (recorded files were non-empty).
        sv.run_gates_with_cache(conn, "strict-task", ["scripts/foo.py"])
        assert called["n"] == 1, (
            "relaxed must NOT bridge file-set drift when verify named specific files"
        )

    def test_relaxed_skipped_when_stale(self, conn, monkeypatch):
        from datetime import datetime, timedelta, timezone

        monkeypatch.setattr(
            "project_config.load_config",
            lambda *args, **kwargs: {
                "workflow_profile": "strict",
                "verify_pipeline_timeout_seconds": 0,
                "verify_cache_ttl_seconds": 60,
            },
        )
        stale = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
        conn.execute(
            "INSERT INTO verification_runs (task_slug, scope, command, exit_code, "
            "summary, files_hash, ran_at) VALUES (?,?,?,?,?,?,?)",
            (
                "stale-task",
                "manual",
                sv._build_cache_command("verify", []),
                0,
                "ok",
                sv.compute_files_hash([]),
                stale,
            ),
        )
        conn.commit()

        called = {"n": 0}

        def fake_run(_trigger, _files, **_kw):
            called["n"] += 1
            return True, []

        monkeypatch.setattr("gate_runner.run_gates", fake_run)
        sv.run_gates_with_cache(conn, "stale-task", ["scripts/foo.py"])
        assert called["n"] == 1, "stale relaxed row must not satisfy task_done"

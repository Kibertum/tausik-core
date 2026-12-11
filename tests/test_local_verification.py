"""Local verification accepts real checks and rejects stale or unrelated runs."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import canonical_ddl
from backend_schema_gate_runs import GATE_RUNS_SQL
from local_verification import check, snapshot, store
from verify_run_descriptor import VerificationRunDescriptor
from verify_run_record import record_run
from workflow_policy import ordinary_review_route, resolve_profile, signed_receipts
from scope_policy import decision
import gate_runner

_REAL_RUN_GATES = gate_runner.run_gates
pytestmark = pytest.mark.workflow_standard


@pytest.mark.parametrize(
    "path,declared,config,expected",
    [
        ("src/related.py", ["src/main.py"], {}, "warn"),
        ("tests/test_related.py", ["src/main.py"], {}, "warn"),
        ("src/main.py", ["src/main.py"], {}, "allow"),
        (".github/workflows/tests.yml", ["src/"], {}, "block"),
        (".env.production", ["src/"], {}, "block"),
        (".github/workflows/tests.yml", [".github/workflows/"], {}, "allow"),
        ("src/main.py", ["src/"], {"scope": {"denied_paths": ["src/main.py"]}}, "block"),
        ("src/related.py", ["src/main.py"], {"workflow_profile": "strict"}, "block"),
    ],
)
def test_scope_policy(path, declared, config, expected):
    assert decision(path, declared=declared, config=config) == expected


@pytest.mark.parametrize(
    "config,expected,signed",
    [
        ({}, "standard", False),
        ({"workflow_profile": "light"}, "light", False),
        ({"workflow_profile": "strict"}, "strict", True),
        ({"governance_profile": "full"}, "strict", True),
        ({"governance_profile": "full", "workflow_profile": "standard"}, "standard", False),
        ({"audit": {"signed_receipts": True}}, "standard", True),
    ],
)
def test_profiles_preserve_legacy_opt_in(config, expected, signed):
    assert resolve_profile(config) == expected
    assert signed_receipts(config) == signed


@pytest.mark.parametrize("value", ["", "typo", False, 42])
def test_unknown_profile_is_not_silently_accepted(value):
    with pytest.raises(ValueError, match="workflow_profile"):
        resolve_profile({"workflow_profile": value})


def test_critical_review_is_advice_in_standard():
    route = ordinary_review_route({"depth": "L3", "hard_floor": "L3"})
    assert route["depth"] == "L1"
    assert route["execution"]["reviewer_invocations"] == 0
    assert route["hard_floor"] is None
    assert "recommendation" in route


@pytest.mark.parametrize(
    "mutation",
    [
        "none",
        "source",
        "test",
        "new_test",
        "contract",
        "config",
        "red",
        "red_check",
        "other_task",
        "missing",
        "no_checks",
    ],
)
def test_local_run_matches_current_real_inputs(tmp_path, monkeypatch, mutation):
    monkeypatch.chdir(tmp_path)
    state_dir = tmp_path / ".tausik"
    state_dir.mkdir()
    (state_dir / "config.json").write_text(json.dumps({"workflow_profile": "standard"}))
    source = tmp_path / "app.py"
    source.write_text("value = 1\n")
    test = tmp_path / "test_app.py"
    test.write_text("from app import value\nassert value == 1\n")
    conn = sqlite3.connect(state_dir / "tausik.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(canonical_ddl("verification_runs") + ";" + GATE_RUNS_SQL)
    conn.executescript(canonical_ddl("tasks"))
    conn.execute(
        "INSERT INTO tasks (slug,title,goal,acceptance_criteria,created_at,updated_at) "
        "VALUES ('demo','Fix value','Fix value','Value is one',"
        "'2026-12-11T00:00:00Z','2026-12-11T00:00:00Z')"
    )
    files = ["app.py", "test_app.py"]
    before = snapshot(conn, "demo", str(tmp_path), files)
    completed = subprocess.run([sys.executable, str(test)], capture_output=True, check=False)
    assert completed.returncode == 0, completed.stderr.decode()
    results = [
        {
            "name": "python-test",
            "passed": completed.returncode == 0,
            "skipped": False,
            "severity": "block",
            "output": "",
            "duration_ms": 1,
        }
    ]
    descriptor = VerificationRunDescriptor.create(
        trigger="verify",
        files=files,
        gate_signature=before["gates"],
        replayable=False,
        presentable_once=False,
    )
    run_id = record_run(
        conn,
        task_slug="demo",
        scope="standard",
        command="python test_app.py",
        exit_code=0,
        summary="1 passed",
        files_hash="unused",
        duration_ms=1,
        gate_results=results,
        descriptor=descriptor,
        project_dir=str(tmp_path),
    )
    store(conn, run_id, "demo", files, before, results)
    if mutation == "source":
        source.write_text("value = 2\n")
    elif mutation == "test":
        test.write_text("assert False\n")
    elif mutation == "new_test":
        (tmp_path / "test_new.py").write_text("assert False\n")
    elif mutation == "contract":
        conn.execute("UPDATE tasks SET acceptance_criteria='Value is two'")
    elif mutation == "config":
        (state_dir / "config.json").write_text(
            json.dumps(
                {
                    "workflow_profile": "standard",
                    "gates": {
                        "extra": {
                            "enabled": True,
                            "command": "python check.py",
                            "trigger": ["verify"],
                            "severity": "block",
                        }
                    },
                }
            )
        )
    elif mutation == "red":
        conn.execute("UPDATE verification_runs SET exit_code=1")
    elif mutation == "red_check":
        failed = subprocess.run([sys.executable, "-c", "raise SystemExit(1)"], check=False)
        record_run(
            conn,
            task_slug="demo",
            scope="standard",
            command="failing quick check",
            exit_code=failed.returncode,
            summary="quick failed",
            files_hash="unused",
            trigger="check",
            project_dir=str(tmp_path),
            descriptor=VerificationRunDescriptor.create(
                trigger="check",
                files=files,
                gate_signature=before["gates"],
                replayable=False,
                presentable_once=False,
            ),
        )
    elif mutation == "other_task":
        conn.execute("UPDATE verification_runs SET task_slug='another'")
    elif mutation == "missing":
        conn.execute("UPDATE verification_runs SET receipt_json=NULL")
    elif mutation == "no_checks":
        store(conn, run_id, "demo", files, before, [])
    accepted, message = check(conn, "demo", str(tmp_path), files)
    assert accepted is (mutation == "none"), message
    if not accepted:
        assert "verify" in message.lower()
    conn.close()


@pytest.mark.verify_first
@pytest.mark.parametrize("profile", [None, "light", "standard"])
def test_standard_task_resumes_and_closes_without_keys_or_reviewer(tmp_path, monkeypatch, profile):
    from default_gates import DEFAULT_GATES
    from project_backend import SQLiteBackend
    from project_service import ProjectService
    from tausik_utils import ServiceError

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(gate_runner, "run_gates", _REAL_RUN_GATES)
    state_dir = tmp_path / ".tausik"
    state_dir.mkdir()
    config = {
        "gates": {name: {"enabled": False} for name in DEFAULT_GATES},
    }
    if profile is not None:
        config["workflow_profile"] = profile
    config["gates"]["behavior"] = {
        "enabled": True,
        "command": "python check.py",
        "trigger": ["verify"],
        "severity": "block",
        "timeout_seconds": 30,
    }
    (state_dir / "config.json").write_text(json.dumps(config))
    user_policy = state_dir / "test-user-policy.json"
    user_policy.write_text(json.dumps(config))
    monkeypatch.setenv("TAUSIK_USER_CONFIG", str(user_policy))
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text(
        "from app import value\ndef test_value():\n    assert value == 1\n"
    )
    (tmp_path / "app.py").write_text("value = 1\n")
    (tmp_path / "check.py").write_text(
        "from app import value\nassert value == 1\n"
        "from pathlib import Path\np = Path('.tausik/check-count')\n"
        "p.write_text(str(int(p.read_text()) + 1) if p.exists() else '1')\n"
    )
    backend = SQLiteBackend(str(state_dir / "tausik.db"))
    service = ProjectService(backend)
    service.task_add(None, "demo", "Fix value", goal="Value is one", complexity="complex")
    service.task_update(
        "demo",
        acceptance_criteria="Value is one",
        relevant_files=json.dumps(["app.py", "check.py"]),
    )
    service.task_start("demo")
    service.task_plan("demo", ["implement", "verify"])
    service.task_step("demo", 1)
    service.task_log("demo", "AC verified: 1. Value is one, checked by python check.py")
    with pytest.raises(ServiceError, match="verification"):
        service.task_done("demo", ac_verified=True)
    quick = service.run_verify_for_task("demo", trigger="check")
    assert quick["passed"], quick
    with pytest.raises(ServiceError, match="verification"):
        service.task_done("demo", ac_verified=True)
    report = service.run_verify_for_task("demo", scope="standard", trigger="verify")
    assert report["passed"], report
    assert not report.get("verify_handle")
    # A passing quick check cannot erase an unchanged final verification.
    quick_after_final = service.run_verify_for_task("demo", trigger="check")
    assert quick_after_final["passed"], quick_after_final
    backend.close()
    # A new service process/session reads persisted proof without a lease-local nonce.
    backend = SQLiteBackend(str(state_dir / "tausik.db"))
    service = ProjectService(backend)
    service.task_done("demo", ac_verified=True, no_knowledge=True)
    assert service.task_show("demo")["status"] == "done"
    assert (state_dir / "check-count").read_text() == "3"
    assert not (state_dir / "keys").exists()
    from status_view import build_status_view, render_status_cli, render_status_mcp

    view = build_status_view(service)
    assert render_status_cli(view) == render_status_mcp(view)
    assert len(render_status_cli(view).splitlines()) == 3
    assert "RENAR" not in render_status_cli(view)
    backend.close()


@pytest.mark.parametrize(
    "cwd_kind,override,foreign",
    [
        ("self", False, False),
        ("other", False, True),
        ("unknown", False, False),
        ("other", True, False),
    ],
)
def test_cli_binding_follows_the_actual_project(tmp_path, monkeypatch, cwd_kind, override, foreign):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts/hooks"))
    from codex_write_gate import _foreign_cli_project

    project = tmp_path / "self"
    other = tmp_path / "other"
    unknown = tmp_path / "unknown"
    for root in (project, other):
        (root / ".tausik").mkdir(parents=True)
        (root / ".tausik" / "tausik.db").touch()
        (root / ".tausik" / "config.json").write_text('{"workflow_profile":"standard"}')
    unknown.mkdir()
    monkeypatch.delenv("TAUSIK_DIR", raising=False)
    if override:
        monkeypatch.setenv("TAUSIK_DIR", str(project / ".tausik"))
    cwd = {"self": project, "other": other, "unknown": unknown}[cwd_kind]
    assert _foreign_cli_project(str(cwd), str(project), "tausik verify --task demo") is foreign
    assert _foreign_cli_project(str(cwd), str(project), "TAUSIK_DIR=x tausik verify") is False


@pytest.mark.parametrize("profile", ["standard", "strict"])
def test_memory_preflight_ceremony_is_only_required_in_strict(tmp_path, monkeypatch, profile):
    from test_codex_write_gate import run_gate, _POST_GATE, assert_denied
    from project_backend import SQLiteBackend

    policy = tmp_path / "user-policy.json"
    policy.write_text(json.dumps({"workflow_profile": profile}))
    monkeypatch.setenv("TAUSIK_USER_CONFIG", str(policy))
    event = {
        "tool_name": "Bash",
        "tool_input": {"command": "gh auth status"},
        "session_id": "thread-a",
    }
    result = run_gate(tmp_path, event, "allowed")
    if profile == "strict":
        assert "TOKEN_MISSING" in assert_denied(result)
        return
    assert result.returncode == 0, result.stderr
    observed = subprocess.run(
        [sys.executable, "-X", "utf8", str(_POST_GATE), "--project", str(tmp_path)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )
    assert observed.returncode == 0, observed.stderr
    backend = SQLiteBackend(str(tmp_path / ".tausik/tausik.db"))
    assert backend._execution_lease_state()["mode"] == "ready"
    assert backend._q1("SELECT COUNT(*) AS n FROM memory_preflight_tokens")["n"] == 0
    backend.close()


def test_large_standard_contract_and_refresh_do_not_strand_the_session(tmp_path, monkeypatch):
    from project_backend import SQLiteBackend
    from project_service import ProjectService
    from task_context_package import load_task_context_package
    from test_execution_lease import trusted_assertion, prepare
    from service_execution_lease import (
        issue_execution_lease,
        require_execution_lease,
        ExecutionLeaseError,
    )

    monkeypatch.chdir(tmp_path)
    svc = ProjectService(SQLiteBackend(str(tmp_path / ".tausik/tausik.db")))
    assertion = trusted_assertion(tmp_path)
    prepare(svc, assertion)
    lease = issue_execution_lease(svc, assertion)
    svc.task_add(None, "wide", "Wide task", goal="Update shared interfaces")
    svc.task_update(
        "wide",
        acceptance_criteria="Interfaces compile",
        relevant_files=json.dumps([f"src/module_{i}.py" for i in range(150)]),
    )
    svc.task_start("wide", execution_lease_id=lease["id"], package_max_bytes=1024)
    assert svc.task_show("wide")["status"] == "active"
    package = load_task_context_package(svc, "wide")
    assert package["overflow"] is True
    assert len(package["required"]["relevant_files"]) == 150
    svc.task_update("wide", goal="Update shared interfaces and their types")
    current = require_execution_lease(
        svc,
        project_dir=str(tmp_path),
        host_instance="codex",
        thread_id="thread-a",
        nonce=lease["nonce"],
    )
    assert current["_package_stale_advisory"]
    with pytest.raises(ExecutionLeaseError, match="IDENTITY_MISMATCH"):
        require_execution_lease(
            svc,
            project_dir=str(tmp_path),
            host_instance="codex",
            thread_id="other-thread",
            nonce=lease["nonce"],
        )
    svc.be.close()

"""Real observation transactions preserve counts without blocking tool results."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import pytest

from project_backend import SQLiteBackend
from hooks.codex_observer import record_observation


@pytest.fixture
def project(tmp_path):
    backend = SQLiteBackend(str(tmp_path / ".tausik/tausik.db"))
    backend._ex("INSERT INTO sessions(started_at) VALUES('2026-12-11T00:00:00Z')")
    backend._ex(
        "INSERT INTO tasks(slug,title,status,created_at,updated_at) "
        "VALUES('work','Work','active','2026-12-11','2026-12-11')"
    )
    yield tmp_path, backend
    backend.close()


@pytest.mark.parametrize("tool,counted", [("Write", True), ("Read", False), ("apply_patch", True)])
def test_observation_is_atomic_and_repeated_host_event_is_idempotent(project, tool, counted):
    root, backend = project
    event = {"tool_name": tool, "tool_use_id": "same-real-event"}
    assert record_observation(str(root), event)
    assert record_observation(str(root), event)
    row = backend._q1("SELECT COUNT(*) AS n, tokens_total, cost_usd FROM usage_events")
    assert row == {"n": 1, "tokens_total": None, "cost_usd": None}
    assert backend._q1("SELECT COUNT(*) AS n FROM events WHERE action='tool_use'") == {"n": 1}
    assert backend.meta_get("tool_calls:work") == ("1" if counted else None)


def test_failed_counter_rolls_back_usage_and_activity(project):
    root, backend = project
    backend._ex(
        "CREATE TRIGGER reject_counter BEFORE INSERT ON meta "
        "WHEN NEW.key LIKE 'tool_calls:%' BEGIN SELECT RAISE(ABORT,'planted failure'); END"
    )
    assert not record_observation(str(root), {"tool_name": "Write", "tool_use_id": "event-a"})
    assert backend._q1("SELECT COUNT(*) AS n FROM usage_events") == {"n": 0}
    assert backend._q1("SELECT COUNT(*) AS n FROM events WHERE action='tool_use'") == {"n": 0}


@pytest.mark.parametrize("bound", [True, False])
def test_observation_never_charges_another_threads_active_task(project, bound):
    root, backend = project
    backend._ex(
        "INSERT INTO tasks(slug,title,status,created_at,updated_at) "
        "VALUES('other','Other work','active','2026-12-11','2026-12-11')"
    )
    if bound:
        backend._execution_lease_issue(
            session_id=1,
            project_identity=str(root),
            host_instance="codex",
            thread_id="native-thread",
            assertion_nonce="fixture-assertion",
            assertion_issued_at="2026-12-11T00:00:00Z",
            assertion_expires_at="2030-01-01T00:00:00Z",
            nonce="fixture-lease",
            issued_at="2026-12-11T00:00:00Z",
            expires_at="2030-01-01T00:00:00Z",
            projection_build="fixture",
            capability_min=1,
            capability_max=1,
            task_slug="work",
            task_package_fingerprint="fixture-package",
        )
    assert record_observation(str(root), {"tool_name": "Write", "session_id": "native-thread"})
    assert backend.meta_get("tool_calls:work") == ("1" if bound else None)
    assert backend.meta_get("tool_calls:other") is None
    assert backend._q1("SELECT task_slug FROM usage_events") == {
        "task_slug": "work" if bound else None
    }


def test_locked_database_returns_before_host_deadline_without_partial_writes(project):
    root, backend = project
    lock = sqlite3.connect(root / ".tausik/tausik.db", isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    script = Path(__file__).parents[1] / "scripts/hooks/codex_observer.py"
    started = time.monotonic()
    try:
        result = subprocess.run(
            [sys.executable, str(script), "--project", str(root)],
            input=json.dumps({"tool_name": "Write"}),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=3,
        )
    finally:
        lock.rollback()
        lock.close()
    assert result.returncode == 0
    assert "not persisted" in result.stderr
    assert time.monotonic() - started < 3
    assert backend._q1("SELECT COUNT(*) AS n FROM usage_events") == {"n": 0}

"""Real service/SQLite regressions for bounded sequential delivery."""

from __future__ import annotations

import json

import pytest

from delivery_budget import bind, create, finish, projection, reserve, resume
from delivery_observation import observe
from project_backend import SQLiteBackend
from project_cli_delivery import cmd_delivery
from project_parser import build_parser
from project_service import ProjectService
from tausik_utils import ServiceError


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CODEX_THREAD_ID", "first")
    monkeypatch.setenv("TAUSIK_DISABLE_SESSION_METRICS", "1")
    svc = ProjectService(SQLiteBackend(str(tmp_path / ".tausik" / "tausik.db")))
    svc.session_start(host_session_id="first")
    svc.task_add(None, "work", "Work", goal="Bound work", call_budget=10)
    svc.task_update(
        "work",
        acceptance_criteria="AC-1: bounded attempts. Negative: invalid input and budget overflow are refused.",
        scope="src.py",
        relevant_files=json.dumps(["src.py"]),
    )
    (tmp_path / "src.py").write_text("VERSION = 1\n")
    yield svc, tmp_path
    svc.be.close()


def test_two_fresh_sessions_resume_same_operation_and_counters(delivery, monkeypatch):
    svc, root = delivery
    first = create(svc, "work", review_limit=2, verify_limit=2)
    observe(svc, "work")
    op = reserve(svc.be._conn, "work", "verify", "native-operation-123")
    svc.session_handoff({"next_steps": ["Resume native-operation-123"]}, host_session_id="first")
    svc.session_end(host_session_id="first")
    svc.be.close()
    monkeypatch.setenv("CODEX_THREAD_ID", "second")
    other = ProjectService(SQLiteBackend(str(root / ".tausik" / "tausik.db")))
    try:
        other.session_start(host_session_id="second")
        with pytest.raises(ServiceError, match="OBSERVE_REQUIRED"):
            resume(other, "work", op["operation_id"])
        observe(other, "work")
        resumed = resume(other, "work", op["operation_id"])
        assert resumed["owner_session"] == op["owner_session"]
        assert resumed["observer_session"] != op["owner_session"]
        assert resumed["operation_key"] == "native-operation-123"
        assert projection(other.be._conn, "work")["candidate_id"] == first["candidate_id"]
        assert projection(other.be._conn, "work")["used"] == {"review": 0, "verify": 1}
        with pytest.raises(ServiceError, match="RESUME_REQUIRED"):
            reserve(other.be._conn, "work", "verify", "duplicate")
    finally:
        other.be.close()


@pytest.mark.parametrize("transition", ["rename", "defect", "decomposition"])
def test_task_changes_cannot_renew_budget(delivery, transition):
    svc, _ = delivery
    initial = create(svc, "work", review_limit=1, verify_limit=1)
    observe(svc, "work")
    op = reserve(svc.be._conn, "work", "review", "cohort:1")
    finish(svc.be._conn, op["operation_id"], passed=True, result={})
    slug = "next"
    if transition == "rename":
        from service_task_rename import task_rename

        task_rename(svc, "work", slug)
    else:
        svc.task_add(None, slug, "Next", defect_of="work" if transition == "defect" else None)
        if transition == "decomposition":
            bind(svc, slug, "work")
    assert projection(svc.be._conn, slug)["candidate_id"] == initial["candidate_id"]
    with pytest.raises(ServiceError, match="ALREADY_BOUND"):
        create(svc, slug, review_limit=99, verify_limit=99)
    observe(svc, slug)
    with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
        reserve(svc.be._conn, slug, "review", "cohort:2")


def test_repeated_failure_requires_strategy_and_cannot_close(delivery):
    svc, _ = delivery
    create(svc, "work", review_limit=5, verify_limit=5)
    observe(svc, "work")
    for key in ("one", "two"):
        op = reserve(svc.be._conn, "work", "review", key)
        finish(
            svc.be._conn,
            op["operation_id"],
            passed=False,
            result={"findings": ["confirmed finding"]},
        )
    state = projection(svc.be._conn, "work")
    assert state["state"] == "strategy_required"
    assert state["failures"] == 2
    with pytest.raises(ServiceError, match="STRATEGY_REQUIRED"):
        reserve(svc.be._conn, "work", "verify", "another-cycle")
    with pytest.raises(ServiceError, match="STRATEGY_REQUIRED"):
        svc.task_done("work", ac_verified=True)
    assert svc.be.task_get("work")["status"] != "done"


def test_changed_content_requires_actual_state_observation(delivery):
    svc, root = delivery
    create(svc, "work", review_limit=2, verify_limit=2)
    observe(svc, "work")
    (root / "src.py").write_text("VERSION = 2\n")
    with pytest.raises(ServiceError, match="OBSERVE_REQUIRED"):
        reserve(svc.be._conn, "work", "verify", "new")
    observe(svc, "work")
    assert reserve(svc.be._conn, "work", "verify", "new")["state"] == "running"


def test_cli_exposes_same_candidate_and_immutable_budget(delivery, capsys):
    svc, _ = delivery
    parser = build_parser()
    cmd_delivery(
        svc,
        parser.parse_args(
            ["delivery", "create", "work", "--review-limit", "2", "--verify-limit", "1"]
        ),
    )
    created = json.loads(capsys.readouterr().out)
    cmd_delivery(svc, parser.parse_args(["delivery", "status", "work"]))
    assert json.loads(capsys.readouterr().out) == created
    with pytest.raises(ServiceError, match="ALREADY_BOUND"):
        cmd_delivery(
            svc,
            parser.parse_args(
                ["delivery", "create", "work", "--review-limit", "20", "--verify-limit", "20"]
            ),
        )


def test_package_projection_refreshes_operations_without_granting_new_authority(delivery):
    from task_context_package import build_task_context_package, serialize_task_context_package

    svc, _ = delivery
    create(svc, "work", review_limit=2, verify_limit=2)
    before = build_task_context_package(svc, "work")
    observe(svc, "work")
    reserve(svc.be._conn, "work", "review", "first")
    after = json.loads(serialize_task_context_package(svc, "work", max_bytes=16384))
    assert before["fingerprint"] == after["fingerprint"]
    assert before["delivery"]["used"]["review"] == 0
    assert after["delivery"]["used"]["review"] == 1


def test_shared_deadline_does_not_restart_with_new_session(delivery, monkeypatch):
    import delivery_budget
    from datetime import datetime, timedelta, timezone

    svc, _ = delivery
    create(svc, "work", review_limit=3, verify_limit=3, max_minutes=1)
    svc.session_end(host_session_id="first")
    monkeypatch.setenv("CODEX_THREAD_ID", "second")
    svc.session_start(host_session_id="second")

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(timezone.utc) + timedelta(minutes=2)

    monkeypatch.setattr(delivery_budget, "datetime", Later)
    observe(svc, "work")
    assert projection(svc.be._conn, "work")["deadline_expired"]
    with pytest.raises(ServiceError, match="STRATEGY_REQUIRED"):
        reserve(svc.be._conn, "work", "review", "new-session")


def test_explicit_strategy_diagnosis_keeps_counters_and_cannot_extend_limits(delivery):
    from delivery_budget import diagnose

    svc, _ = delivery
    create(svc, "work", review_limit=2, verify_limit=1)
    observe(svc, "work")
    for key in ("one", "two"):
        op = reserve(svc.be._conn, "work", "review", key)
        finish(svc.be._conn, op["operation_id"], passed=False, result={"findings": [key]})
    before = projection(svc.be._conn, "work")
    after = diagnose(
        svc,
        "work",
        cause="two complete inventories identified related defects",
        changed_strategy="repair the full related batch before the remaining verify",
        rejected="single finding repairs and new cohorts",
        next_action="implement confirmed batch then verify once",
    )
    assert after["used"] == before["used"]
    assert after["remaining"] == before["remaining"]
    assert after["failures"] == 2
    assert after["strategy_diagnosis"]["next_action"]
    with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
        reserve(svc.be._conn, "work", "review", "three")
    op = reserve(svc.be._conn, "work", "verify", "remaining")
    finish(svc.be._conn, op["operation_id"], passed=False, result={})
    assert projection(svc.be._conn, "work")["state"] == "strategy_required"

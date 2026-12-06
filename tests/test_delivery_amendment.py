"""Owner additions preserve identity, original stops and historical spending."""

import json
import sqlite3
from datetime import datetime, timedelta

import pytest

from delivery_amendment import amend
from delivery_budget import create, diagnose, finish, projection, reserve
from delivery_observation import observe
from test_delivery_budget import delivery as delivery
from tausik_utils import ServiceError


def add(svc, **changes):
    args = dict(
        authorization_id="owner-request-1",
        authorization_ref="owner.txt",
        reason="Owner adds two verify attempts in this continuation",
        add_verify=2,
        max_minutes=120,
    )
    return amend(svc, "work", **(args | changes))


@pytest.mark.parametrize("extra_verify,extra_review", [(0, 0), (2, 0), (0, 2)])
def test_addition_is_idempotent_append_only_and_preserves_stop_history(
    delivery, extra_verify, extra_review
):
    svc, root = delivery
    (root / "owner.txt").write_text("Explicit owner instruction")
    create(svc, "work", review_limit=2, verify_limit=1, failure_limit=1)
    observe(svc, "work")
    op = reserve(svc.be._conn, "work", "verify", "old")
    finish(svc.be._conn, op["operation_id"], passed=False, result={"confirmed": "defect"})
    before = projection(svc.be._conn, "work")
    first = add(svc, add_verify=extra_verify, add_review=extra_review)
    assert add(svc, add_verify=extra_verify, add_review=extra_review) == {
        "amendment_id": first["amendment_id"],
        "replayed": True,
    }
    after = projection(svc.be._conn, "work")
    for key in (
        "candidate_id",
        "contract",
        "original_limits",
        "used",
        "failures",
        "operations",
        "state",
        "stop_reasons",
    ):
        assert after[key] == before[key]
    assert after["effective_limits"] == {"review": 2 + extra_review, "verify": 1 + extra_verify}
    assert after["remaining"] == {"review": 2 + extra_review, "verify": extra_verify}
    assert after["amendments"][0]["payload"]["before"]["state"] == "strategy_required"
    started = datetime.fromisoformat(svc.be.session_current()["started_at"])
    assert datetime.fromisoformat(after["effective_deadline"]) == started + timedelta(minutes=120)
    for statement in (
        "UPDATE delivery_amendments SET authorization_id='changed'",
        "DELETE FROM delivery_amendments",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            with svc.be.transaction():
                svc.be._conn.execute(statement)
    with pytest.raises(ServiceError, match="STRATEGY_REQUIRED"):
        reserve(svc.be._conn, "work", "verify", "new")
    diagnose(
        svc,
        "work",
        cause="complete inventory",
        changed_strategy="one batch",
        rejected="one defect cycles",
        next_action="one coherent verify",
    )
    observe(svc, "work")
    if extra_verify == 0:
        with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
            reserve(svc.be._conn, "work", "verify", "new")
        return
    assert reserve(svc.be._conn, "work", "verify", "new")["state"] == "running"


@pytest.mark.parametrize(
    "case",
    [
        "changed_request",
        "changed_source",
        "running",
        "missing_source",
        "negative",
        "negative_calls",
        "bool_calls",
    ],
)
def test_rejected_amendment_cannot_add_budget(delivery, case):
    from tausik_utils import ServiceError

    svc, root = delivery
    (root / "owner.txt").write_text("Owner instruction")
    create(svc, "work", review_limit=2, verify_limit=1)
    if case in {"changed_request", "changed_source"}:
        add(svc)
    if case == "changed_source":
        (root / "owner.txt").write_text("Different instruction")
    if case == "running":
        observe(svc, "work")
        reserve(svc.be._conn, "work", "verify", "existing")
    before = projection(svc.be._conn, "work")
    changes = (
        {"add_verify": 3}
        if case == "changed_request"
        else {"add_verify": -1}
        if case == "negative"
        else {"add_calls": -1}
        if case == "negative_calls"
        else {"add_calls": True}
        if case == "bool_calls"
        else {"authorization_ref": "absent"}
        if case == "missing_source"
        else {}
    )
    with pytest.raises(ServiceError):
        add(svc, **changes)
    assert projection(svc.be._conn, "work")["remaining"] == before["remaining"]


def test_call_addition_unblocks_same_candidate_without_resetting_usage(delivery):
    from delivery_usage import record_tool_call

    svc, root = delivery
    (root / "owner.txt").write_text("Owner authorizes ten additional calls")
    create(svc, "work", review_limit=2, verify_limit=1)
    with svc.be.transaction():
        for i in range(10):
            record_tool_call(svc.be._conn, ["work"], str(i))
    before = projection(svc.be._conn, "work")
    assert "call_budget_exhausted" in before["stop_reasons"]
    first = add(svc, add_verify=0, add_calls=10)
    assert add(svc, add_verify=0, add_calls=10)["amendment_id"] == first["amendment_id"]
    after = projection(svc.be._conn, "work")
    assert after["contract"] == before["contract"]
    assert after["used"] == before["used"]
    assert after["calls"]["observed"] == 10
    assert after["calls"]["limit"] == 20
    assert "call_budget_exhausted" not in after["stop_reasons"]
    with pytest.raises(ServiceError, match="AUTHORIZATION_CONFLICT"):
        add(svc, add_verify=0, add_calls=11)
    observe(svc, "work")
    assert reserve(svc.be._conn, "work", "verify", "after-addition")["state"] == "running"


@pytest.mark.parametrize("extra_verify", [0, 2])
def test_cli_amendment_and_history_survive_rename_and_fresh_session(
    delivery, monkeypatch, capsys, extra_verify
):
    from project_cli_delivery import cmd_delivery
    from project_parser import build_parser
    from service_task_rename import task_rename

    svc, root = delivery
    (root / "owner.txt").write_text("Owner instruction")
    original = create(svc, "work", review_limit=2, verify_limit=1)
    cmd_delivery(
        svc,
        build_parser().parse_args(
            [
                "delivery",
                "amend",
                "work",
                "--authorization-id",
                "owner",
                "--authorization-ref",
                "owner.txt",
                "--reason",
                "one batch",
                "--add-verify",
                str(extra_verify),
                "--add-calls",
                "10",
                "--add-review",
                "2",
                "--max-minutes",
                "120",
            ]
        ),
    )
    assert json.loads(capsys.readouterr().out)["amendment_id"]
    deadline = projection(svc.be._conn, "work")["effective_deadline"]
    state = projection(svc.be._conn, "work")
    assert state["effective_limits"] == {"review": 4, "verify": 1 + extra_verify}
    assert state["used"] == {"review": 0, "verify": 0}
    assert state["calls"]["limit"] == 20
    task_rename(svc, "work", "renamed")
    svc.session_end(host_session_id="first")
    monkeypatch.setenv("CODEX_THREAD_ID", "second")
    svc.session_start(host_session_id="second")
    cmd_delivery(svc, build_parser().parse_args(["delivery", "history", original["candidate_id"]]))
    full = json.loads(capsys.readouterr().out)
    assert full["contract"] == original["contract"]
    assert full["members"] == ["renamed"]
    assert len(full["amendments"]) == 1
    assert projection(svc.be._conn, "renamed")["effective_deadline"] == deadline
    assert projection(svc.be._conn, "renamed")["calls"]["limit"] == 20

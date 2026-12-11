"""The real verification entrypoint reserves only one in-flight operation."""

import pytest

from delivery_budget import create, projection, reserve
from delivery_observation import observe
from tausik_utils import ServiceError

from test_delivery_budget import delivery as delivery


def test_retained_independent_contract_does_not_recharge_its_historical_ancestor(delivery):
    import json
    from delivery_verify import operation_targets, pooled_verification_members

    svc, root = delivery
    old = create(svc, "work", review_limit=1, verify_limit=1)
    svc.task_add(None, "new", "Already recorded independent goal", goal="New work", call_budget=10)
    svc.task_update(
        "new",
        scope="other.py",
        acceptance_criteria="AC-1: new behavior",
        relevant_files=json.dumps(["other.py"]),
    )
    (root / "other.py").write_text("VALUE=1\n")
    new = create(svc, "new", review_limit=1, verify_limit=1)
    retained = {
        **new["contract"],
        "independent_work": {"previous_candidate_ids": [old["candidate_id"]]},
    }
    with svc.be.transaction():
        svc.be._conn.execute(
            "UPDATE delivery_packages SET contract_json=? WHERE candidate_id=?",
            (json.dumps(retained), new["candidate_id"]),
        )
    svc.task_update("new", relevant_files=json.dumps(["src.py"]))
    assert operation_targets(svc.be._conn, "new", ["src.py"]) == ["new"]
    with pooled_verification_members(["work", "new"]):
        assert set(operation_targets(svc.be._conn, "new", ["src.py"])) == {"work", "new"}
    assert projection(svc.be._conn, "work")["used"] == old["used"]


def test_service_verify_refuses_duplicate_running_operation(delivery):
    svc, _ = delivery
    create(svc, "work", review_limit=2, verify_limit=2)
    observe(svc, "work")
    op = reserve(svc.be._conn, "work", "verify", "already-dispatched")
    with pytest.raises(ServiceError, match="RESUME_REQUIRED"):
        svc.run_verify_for_task("work", ["src.py"])
    state = projection(svc.be._conn, "work")
    assert state["used"]["verify"] == 1
    assert state["operations"][0]["operation_id"] == op["operation_id"]


def test_service_verify_records_real_scope_refusal(delivery):
    svc, _ = delivery
    create(svc, "work", review_limit=2, verify_limit=1)
    observe(svc, "work")
    # This project has no configured testing roots: exercise the real refusal path.
    result = svc.run_verify_for_task("work", ["src.py"])
    assert result["passed"] is False
    state = projection(svc.be._conn, "work")
    assert state["used"]["verify"] == 1
    assert state["operations"][0]["state"] == "failed"
    with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
        svc.run_verify_for_task("work", ["src.py"])


@pytest.mark.parametrize("empty_files", [False, True])
def test_union_scope_cannot_hide_a_nonleading_exhausted_candidate(delivery, empty_files):
    from delivery_budget import finish
    from verify_cohort import run_cohort_verify
    import json

    svc, _ = delivery
    create(svc, "work", review_limit=2, verify_limit=1)
    svc.task_add(None, "a", "Unbounded leading member")
    svc.task_update("a", relevant_files=json.dumps(["other.py"]))
    observe(svc, "work")
    op = reserve(svc.be._conn, "work", "verify", "already-used")
    finish(svc.be._conn, op["operation_id"], passed=True, result={})
    if empty_files:
        svc.task_update("work", relevant_files="[]")
    observe(svc, "work")
    with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
        run_cohort_verify(svc, ["a", "work"], prepare=False)
    assert projection(svc.be._conn, "work")["used"]["verify"] == 1


def test_union_scope_charges_every_distinct_candidate(delivery):
    import json

    svc, root = delivery
    create(svc, "work", review_limit=2, verify_limit=2)
    svc.task_add(None, "z", "Other candidate", goal="Other work", call_budget=10)
    svc.task_update(
        "z",
        scope="other.py",
        acceptance_criteria="AC-1: bounded",
        relevant_files=json.dumps(["other.py"]),
    )
    (root / "other.py").write_text("VERSION=1\n")
    create(svc, "z", review_limit=2, verify_limit=2)
    svc.task_add(None, "a", "Unbounded leading member")
    observe(svc, "work")
    observe(svc, "z")
    report = svc.run_verify_for_task("a", ["src.py", "other.py"])
    assert report["passed"] is False  # real no-testing-roots refusal
    for slug in ("work", "z"):
        state = projection(svc.be._conn, slug)
        assert state["used"]["verify"] == 1
        assert state["operations"][0]["state"] == "failed"


def test_cheap_close_gates_do_not_consume_a_second_verify_allowance(delivery):
    from delivery_budget import finish

    svc, _ = delivery
    create(svc, "work", review_limit=2, verify_limit=1)
    observe(svc, "work")
    op = reserve(svc.be._conn, "work", "verify", "explicit")
    finish(svc.be._conn, op["operation_id"], passed=True, result={})
    report = svc.run_verify_for_task("work", ["src.py"], trigger="task-done")
    assert "passed" in report
    assert projection(svc.be._conn, "work")["used"]["verify"] == 1

"""An unlinked decomposition retains the package budget."""

import json

import pytest

from delivery_budget import create, finish, projection, reserve
from delivery_observation import observe
from tausik_utils import ServiceError
from test_delivery_budget import delivery as delivery


@pytest.mark.workflow_standard
def test_standard_does_not_infer_package_membership_from_related_files(delivery):
    from delivery_budget import candidate_for
    from delivery_verify import operation_targets

    svc, _ = delivery
    package = create(svc, "work", review_limit=1, verify_limit=1)
    observe(svc, "work")
    op = reserve(svc.be._conn, "work", "verify", "first")
    finish(svc.be._conn, op["operation_id"], passed=True, result={})
    svc.task_add(None, "related", "Independent task", goal="Different work")
    svc.task_update("related", relevant_files=json.dumps(["src.py"]))
    assert candidate_for(svc.be._conn, "related") is None
    assert operation_targets(svc.be._conn, "related", ["src.py"]) == []
    assert candidate_for(svc.be._conn, "work") == package["candidate_id"]
    with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
        reserve(svc.be._conn, "work", "verify", "second")


def test_unlinked_task_on_same_scope_inherits_exhausted_budget(delivery):
    svc, _ = delivery
    initial = create(svc, "work", review_limit=1, verify_limit=1)
    observe(svc, "work")
    op = reserve(svc.be._conn, "work", "review", "first")
    finish(svc.be._conn, op["operation_id"], passed=True, result={})
    svc.task_add(None, "renamed-cycle", "Different title", goal="Different goal")
    svc.task_update(
        "renamed-cycle",
        acceptance_criteria="AC-1: same candidate",
        scope="new wording",
        relevant_files=json.dumps(["src.py"]),
    )
    assert projection(svc.be._conn, "renamed-cycle")["candidate_id"] == initial["candidate_id"]
    observe(svc, "renamed-cycle")
    with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
        reserve(svc.be._conn, "renamed-cycle", "review", "new-cohort")


def test_ambiguity_is_local_and_does_not_poison_other_candidates(delivery):
    from delivery_budget import candidate_for

    svc, root = delivery
    create(svc, "work", review_limit=2, verify_limit=2)
    svc.task_add(None, "other", "Other", goal="Other", call_budget=10)
    svc.task_update(
        "other",
        scope="other.py",
        acceptance_criteria="AC-1: bounded",
        relevant_files=json.dumps(["other.py"]),
    )
    (root / "other.py").write_text("VALUE=2\n")
    create(svc, "other", review_limit=2, verify_limit=2)
    svc.task_add(None, "ambiguous", "Integration")
    svc.task_update("ambiguous", relevant_files=json.dumps(["src.py", "other.py"]))
    with pytest.raises(ServiceError, match="AMBIGUOUS"):
        candidate_for(svc.be._conn, "ambiguous")
    for slug in ("work", "other"):
        observe(svc, slug)
        assert reserve(svc.be._conn, slug, "review", slug)["state"] == "running"

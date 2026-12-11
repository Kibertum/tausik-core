"""Canonical cohort issuance cannot reset the delivery budget."""

import pytest

from delivery_budget import create, projection
from delivery_observation import observe
from review_cohort import cohort_status, open_review_cohort
from review_cohort_record import record_review_round
from tausik_utils import ServiceError
from test_review_cohort import AUTHOR, REVIEWER, _result
from test_review_cohort import cohort_project as cohort_project


def test_round_two_reservation_refusal_rolls_back_every_candidate(cohort_project, monkeypatch):
    svc, _ = cohort_project
    monkeypatch.setenv("CODEX_THREAD_ID", "review-owner")
    svc.session_start(host_session_id="review-owner")
    for slug, limit in (("a", 3), ("b", 1)):
        create(svc, slug, review_limit=limit, verify_limit=2)
        observe(svc, slug)
    opened = open_review_cohort(svc, tasks=["a", "b"])
    results = [
        {**_result(slug, high=1), "findings_complete": True, "finding_refs": [f"report#{slug}"]}
        for slug in ("a", "b")
    ]
    record_review_round(
        svc,
        opened["cohort_id"],
        1,
        results,
        packet_digest=opened["packet"]["packet_digest"],
        author_model=AUTHOR,
        reviewer_model=REVIEWER,
    )
    for slug in ("a", "b"):
        observe(svc, slug)
    before = {slug: projection(svc.be._conn, slug) for slug in ("a", "b")}
    with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
        cohort_status(svc, opened["cohort_id"])
    for slug in ("a", "b"):
        after = projection(svc.be._conn, slug)
        assert after["operations"] == before[slug]["operations"]
        assert after["used"] == before[slug]["used"]


def test_new_cohort_selector_cannot_reset_used_review_round(cohort_project, monkeypatch):
    svc, _ = cohort_project
    monkeypatch.setenv("CODEX_THREAD_ID", "review-owner")
    svc.session_start(host_session_id="review-owner")
    create(svc, "a", review_limit=1, verify_limit=2)
    observe(svc, "a")
    opened = open_review_cohort(svc, tasks=["a"])
    assert cohort_status(svc, opened["cohort_id"])["packet"] == opened["packet"]
    result = {
        **_result("a", high=1),
        "findings_complete": True,
        "finding_refs": ["full-report#one"],
    }
    record_review_round(
        svc,
        opened["cohort_id"],
        1,
        [result],
        packet_digest=opened["packet"]["packet_digest"],
        author_model=AUTHOR,
        reviewer_model=REVIEWER,
    )
    assert projection(svc.be._conn, "a")["used"]["review"] == 1
    assert projection(svc.be._conn, "a")["failures"] == 1
    with pytest.raises(ServiceError, match="BUDGET_EXHAUSTED"):
        open_review_cohort(svc, story="s")
    assert projection(svc.be._conn, "a")["used"]["review"] == 1


@pytest.mark.parametrize("complete,refs", [(False, ["report#one"]), (True, [])])
def test_partial_findings_inventory_cannot_be_recorded(cohort_project, monkeypatch, complete, refs):
    svc, _ = cohort_project
    monkeypatch.setenv("CODEX_THREAD_ID", "review-owner")
    svc.session_start(host_session_id="review-owner")
    create(svc, "a", review_limit=2, verify_limit=2)
    observe(svc, "a")
    opened = open_review_cohort(svc, tasks=["a"])
    result = {**_result("a", high=1), "findings_complete": complete, "finding_refs": refs}
    with pytest.raises(ServiceError, match="INVENTORY_REQUIRED"):
        record_review_round(
            svc,
            opened["cohort_id"],
            1,
            [result],
            packet_digest=opened["packet"]["packet_digest"],
            author_model=AUTHOR,
            reviewer_model=REVIEWER,
        )
    assert (
        svc.be._q1("SELECT current_round FROM review_cohorts WHERE id=?", (opened["cohort_id"],))[
            "current_round"
        ]
        == 0
    )
    assert projection(svc.be._conn, "a")["operations"][0]["state"] == "running"


def test_stale_packet_retirement_preserves_attempts_and_allows_remaining_generation(
    cohort_project, monkeypatch
):
    svc, root = cohort_project
    monkeypatch.setenv("CODEX_THREAD_ID", "review-owner")
    svc.session_start(host_session_id="review-owner")
    create(svc, "a", review_limit=3, verify_limit=2)
    observe(svc, "a")
    first = open_review_cohort(svc, tasks=["a"])
    (root / "src/a.py").write_text("VALUE='new candidate contents'\n")
    observe(svc, "a")
    second = open_review_cohort(svc, tasks=["a"])
    assert second["cohort_id"] != first["cohort_id"]
    state = projection(svc.be._conn, "a")
    assert state["used"]["review"] == 2
    assert state["remaining"]["review"] == 1
    assert [op["state"] for op in state["operations"]] == ["failed", "running"]
    assert "review_packet_invalidated" in state["operations"][0]["result_json"]


# These tests exercise the explicitly selected strict workflow.
pytestmark = pytest.mark.usefixtures("strict_workflow_config")

"""Freshness and unfinished lifecycle state survive canonical transfer."""

import pytest

from delivery_budget import create
from delivery_evidence import evidence_projection
from delivery_observation import observe
from task_context_package import build_task_context_package
from verify_cache import resolve_gate_signature
from verify_files_hash import compute_files_hash
from verify_run_descriptor import VerificationRunDescriptor
from verify_run_record import record_run
from test_delivery_budget import delivery as delivery


def test_historical_pass_becomes_stale_after_changed_content(delivery):
    svc, root = delivery
    create(svc, "work", review_limit=2, verify_limit=2)
    descriptor = VerificationRunDescriptor.create(
        trigger="verify",
        files=["src.py"],
        gate_signature=resolve_gate_signature("verify"),
        replayable=True,
        presentable_once=True,
    )
    record_run(
        svc.be._conn,
        task_slug="work",
        scope="standard",
        command="fixture",
        exit_code=0,
        summary="fixture evidence",
        files_hash=compute_files_hash(["src.py"], root=str(root)),
        descriptor=descriptor,
        trigger="verify",
    )
    assert evidence_projection(svc, "work")["verification"]["state"] == "current"
    (root / "src.py").write_text("VERSION=2\n")
    package = build_task_context_package(svc, "work")
    assert package["evidence"]["verification"]["state"] == "stale"


@pytest.mark.parametrize("lifecycle", ["review", "blocked"])
def test_canonical_handoff_retains_nonactive_budget_and_operations(delivery, lifecycle):
    from delivery_budget import reserve

    svc, _ = delivery
    create(svc, "work", review_limit=2, verify_limit=2)
    svc.task_start("work")
    observe(svc, "work")
    operation = reserve(svc.be._conn, "work", "review", "owned-review")
    if lifecycle == "review":
        svc.task_review("work")
    else:
        svc.task_block(
            "work",
            reason="External input",
            question="Which integration boundary is intended?",
            unblock_criteria="Owner defines boundary",
        )
    svc.session_handoff(host_session_id="first")
    handoff = svc.session_last_handoff()
    row = next(t for t in handoff["unfinished_continuity"] if t["slug"] == "work")
    assert row["delivery"]["used"]["review"] == 1
    assert row["delivery"]["operations"][0]["operation_id"] == operation["operation_id"]
    assert row["evidence"]["verification"]["state"] == "unknown"

"""Operation history growth cannot overflow the live delivery projection."""

import json

from delivery_budget import create, reserve, finish
from delivery_observation import observe
from delivery_projection import history
from task_context_package import build_task_context_package, serialize_task_context_package
from test_delivery_budget import delivery as delivery


def test_compact_package_keeps_full_history_and_fresh_live_state(delivery):
    svc, _ = delivery
    first = create(svc, "work", review_limit=2, verify_limit=100)
    before = build_task_context_package(svc, "work")
    observe(svc, "work")
    for i in range(40):
        op = reserve(svc.be._conn, "work", "verify", str(i))
        finish(
            svc.be._conn,
            op["operation_id"],
            passed=True,
            result={"evidence": "large receipt " * 1000},
        )
    after = json.loads(serialize_task_context_package(svc, "work", max_bytes=16384))
    assert not after["overflow"]
    assert after["bytes"] < 16384
    assert after["fingerprint"] == before["fingerprint"]
    assert after["delivery"]["used"]["verify"] == 40
    assert after["delivery"]["history"]["operations"] == 40
    assert after["delivery"]["history"]["command"].endswith(first["candidate_id"])
    full = history(svc, first["candidate_id"])
    assert full["contract"] == first["contract"]
    assert len(full["operations"]) == 40
    assert json.loads(full["operations"][-1]["result_json"])["evidence"] == "large receipt " * 1000

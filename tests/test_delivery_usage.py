"""PostToolUse calls keep one candidate total across task/session boundaries."""

import pytest

from delivery_budget import bind, create, projection, reserve
from delivery_observation import observe
from hooks.task_call_counter import _increment_all
from tausik_utils import ServiceError

from test_delivery_budget import delivery as delivery


def test_call_accounting_is_deduplicated_and_never_renewed(delivery):
    svc, _ = delivery
    create(svc, "work", review_limit=3, verify_limit=3)
    svc.task_add(None, "child", "Child")
    bind(svc, "child", "work")
    for number in range(10):
        _increment_all(svc.be._conn, ["work", "child"], f"tool-{number}")
    _increment_all(svc.be._conn, ["child"], "tool-9")
    # Legacy task counter resets do not erase the candidate history.
    svc.be.meta_set("tool_calls:work", "0")
    state = projection(svc.be._conn, "child")
    assert state["calls"]["observed"] == 10
    assert state["calls"]["remaining"] == 0
    assert state["state"] == "strategy_required"
    observe(svc, "child")
    with pytest.raises(ServiceError, match="STRATEGY_REQUIRED"):
        reserve(svc.be._conn, "child", "verify", "after-reset")

"""Delivery uses the same genuine task-bound CLI authorization boundary."""

from datetime import datetime, timedelta, timezone

import pytest

from project_cli_delivery import cmd_delivery
from project_parser import build_parser
from service_execution_lease import (
    ExecutionLeaseError,
    assertion_from_session_start,
    reconcile_execution_lease_state,
    issue_execution_lease,
    authorize_mcp_mutation,
)
from hooks.codex_cli_authorization import cli_authorization_requests
from test_delivery_budget import delivery as delivery


@pytest.mark.parametrize("action", ["create", "amend"])
@pytest.mark.parametrize("case", ["missing", "expired", "wrong_task", "valid"])
def test_delivery_mutation_requires_its_own_current_authorization(
    delivery, monkeypatch, case, action
):
    svc, root = delivery
    svc.task_update("work", complexity="simple", rollback_plan="Restore fixture")
    assertion = assertion_from_session_start(
        {"hook_event_name": "SessionStart", "session_id": "first"}, str(root), trusted_host="codex"
    )
    reconcile_execution_lease_state(svc, assertion)
    lease = issue_execution_lease(svc, assertion)
    svc.task_start("work", include_memory=False, execution_lease_id=lease["id"])
    bound = svc.be._execution_lease_by_nonce(lease["nonce"])
    monkeypatch.setenv("TAUSIK_ENFORCE_EXECUTION_LEASE", "1")
    arguments = {"slug": "work", "action": "delivery." + action}
    if case == "wrong_task":
        with pytest.raises(ExecutionLeaseError, match="TASK_BINDING_MISMATCH"):
            authorize_mcp_mutation(
                svc,
                lease=bound,
                route="cli_task_mutation",
                arguments={"slug": "other", "action": "delivery." + action},
            )
        return
    if case != "missing":
        authorize_mcp_mutation(
            svc,
            lease=bound,
            route="cli_task_mutation",
            arguments=arguments,
            now=datetime.now(timezone.utc) - timedelta(seconds=60) if case == "expired" else None,
        )
    if action == "amend":
        from delivery_budget import create

        create(svc, "work", review_limit=2, verify_limit=2)
        (root / "owner.txt").write_text("Owner instruction")
    args = build_parser().parse_args(
        ["delivery", "create", "work", "--review-limit", "2", "--verify-limit", "2"]
        if action == "create"
        else [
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
            "2",
            "--max-minutes",
            "120",
        ]
    )
    table = "delivery_packages" if action == "create" else "delivery_amendments"
    if case == "valid":
        cmd_delivery(svc, args)
        assert svc.be._q1("SELECT COUNT(*) AS n FROM " + table)["n"] == 1
    else:
        with pytest.raises(ExecutionLeaseError, match="IDENTITY_MISSING"):
            cmd_delivery(svc, args)
        assert svc.be._q1("SELECT COUNT(*) AS n FROM " + table)["n"] == 0


@pytest.mark.parametrize("action", ["create", "bind", "observe", "diagnose", "amend"])
def test_hook_and_dispatch_share_the_exact_delivery_binding(action):
    requests, seen = cli_authorization_requests(f".tausik/tausik delivery {action} work")
    assert seen
    assert requests == [("cli_task_mutation", {"slug": "work", "action": "delivery." + action})]

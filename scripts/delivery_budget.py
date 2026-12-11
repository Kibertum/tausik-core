"""Candidate-wide accounting. Task/cohort/session names never own the budget.

This ledger grants no execution authority and issues no verification evidence.
It reserves work before dispatch, including work interrupted before a result.
"""

from __future__ import annotations

import json
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from tausik_utils import ServiceError, utcnow_iso


@contextmanager
def atomic(conn):
    nested = conn.in_transaction
    conn.execute("SAVEPOINT delivery" if nested else "BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK TO delivery" if nested else "ROLLBACK")
        if nested:
            conn.execute("RELEASE delivery")
        raise
    else:
        conn.execute("RELEASE delivery" if nested else "COMMIT")


def candidate_for(conn, slug: str) -> str | None:
    """Numeric task identity survives rename; defect children inherit transitively."""
    original = slug
    seen = set()
    while slug and slug not in seen:
        seen.add(slug)
        row = conn.execute(
            "SELECT t.defect_of,m.candidate_id FROM tasks t LEFT JOIN delivery_members m "
            "ON m.task_id=t.id WHERE t.slug=?",
            (slug,),
        ).fetchone()
        if row is None:
            break
        if row["candidate_id"]:
            return str(row["candidate_id"])
        slug = row["defect_of"]
    from delivery_identity import overlapping_candidate
    from verify_run_record import _project_dir_from_conn
    from workflow_policy import is_strict

    if not is_strict(os.path.join(_project_dir_from_conn(conn), ".tausik")):
        return None
    return overlapping_candidate(conn, original)


def current_session(conn) -> int:
    host = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CLAUDE_SESSION_ID")
    if (
        not host
        and conn.execute("SELECT COUNT(*) FROM sessions WHERE ended_at IS NULL").fetchone()[0] != 1
    ):
        raise ServiceError(
            "DELIVERY_SESSION_REQUIRED: ambiguous session; supply genuine host session context"
        )
    row = conn.execute(
        "SELECT id FROM sessions WHERE ended_at IS NULL "
        + ("AND host_session_id=? " if host else "")
        + "ORDER BY id DESC LIMIT 1",
        (host,) if host else (),
    ).fetchone()
    if row is None:
        raise ServiceError("DELIVERY_SESSION_REQUIRED: open your own session")
    return int(row["id"])


def create(
    svc,
    slug: str,
    *,
    review_limit: int,
    verify_limit: int,
    failure_limit: int = 2,
    max_minutes: int = 150,
) -> dict:
    for limit in (review_limit, verify_limit, failure_limit, max_minutes):
        if type(limit) is not int or limit < 1:
            raise ServiceError("delivery limits must be positive integers")
    conn = svc.be._conn
    with atomic(conn):
        current_session(conn)
        if candidate_for(conn, slug):
            raise ServiceError("DELIVERY_ALREADY_BOUND: budget cannot be reset")
        task = svc._require_task(slug)
        if not task.get("goal") or not task.get("acceptance_criteria") or not task.get("scope"):
            raise ServiceError("delivery requires goal, acceptance criteria and scope")
        candidate = str(uuid.uuid4())
        contract = {
            k: task.get(k)
            for k in (
                "goal",
                "scope",
                "scope_exclude",
                "acceptance_criteria",
                "call_budget",
                "plan",
                "relevant_files",
            )
        }
        contract["deadline"] = (
            datetime.now(timezone.utc) + timedelta(minutes=max_minutes)
        ).isoformat()
        conn.execute(
            "INSERT INTO delivery_packages(candidate_id,contract_json,review_limit,verify_limit,failure_limit,created_at) VALUES(?,?,?,?,?,?)",
            (
                candidate,
                json.dumps(contract),
                review_limit,
                verify_limit,
                failure_limit,
                utcnow_iso(),
            ),
        )
        conn.execute(
            "INSERT INTO delivery_members(task_id,candidate_id) VALUES(?,?)",
            (task["id"], candidate),
        )
    result = projection(conn, slug)
    if result is None:
        raise ServiceError("delivery binding disappeared")
    return result


def bind(svc, slug: str, source: str) -> dict:
    conn = svc.be._conn
    with atomic(conn):
        current_session(conn)
        candidate = candidate_for(conn, source)
        if candidate is None:
            raise ServiceError("source task has no delivery package")
        existing = candidate_for(conn, slug)
        if existing and existing != candidate:
            raise ServiceError("DELIVERY_ALREADY_BOUND: cannot replace candidate")
        task = svc._require_task(slug)
        conn.execute(
            "INSERT OR IGNORE INTO delivery_members(task_id,candidate_id) VALUES(?,?)",
            (task["id"], candidate),
        )
    result = projection(conn, slug)
    if result is None:
        raise ServiceError("delivery binding disappeared")
    return result


def projection(conn, slug: str) -> dict | None:
    candidate = candidate_for(conn, slug)
    if candidate is None:
        return None
    row = dict(
        conn.execute(
            "SELECT * FROM delivery_packages WHERE candidate_id=?", (candidate,)
        ).fetchone()
    )
    operations = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM delivery_operations WHERE candidate_id=? ORDER BY created_at,rowid",
            (candidate,),
        )
    ]
    used = {kind: sum(op["kind"] == kind for op in operations) for kind in ("review", "verify")}
    failures = sum(op["state"] == "failed" for op in operations)
    contract = json.loads(row["contract_json"])
    from delivery_amendment import amendments

    additions = amendments(conn, candidate)
    original_limits = {k: row[k + "_limit"] for k in used}
    limits = {
        **original_limits,
        "review": original_limits["review"]
        + sum(a["payload"]["request"].get("add_review", 0) for a in additions),
        "verify": original_limits["verify"]
        + sum(a["payload"]["request"]["add_verify"] for a in additions),
    }
    deadline = additions[-1]["payload"]["deadline"] if additions else contract.get("deadline")
    expired = bool(deadline and datetime.now(timezone.utc) >= datetime.fromisoformat(deadline))
    from delivery_usage import call_projection

    call_contract = dict(contract)
    if isinstance(contract.get("call_budget"), int):
        call_contract["call_budget"] += sum(
            a["payload"]["request"].get("add_calls", 0) for a in additions
        )
    calls = call_projection(conn, candidate, call_contract)
    call_exhausted = isinstance(calls["limit"], int) and calls["observed"] >= calls["limit"]
    task = conn.execute("SELECT plan FROM tasks WHERE slug=?", (slug,)).fetchone()
    plan = json.loads(task["plan"] or "[]")
    first_step = next(
        (
            {"id": i + 1, "step": item.get("step")}
            for i, item in enumerate(plan)
            if not item.get("done")
        ),
        None,
    )
    strategy_row = conn.execute(
        "SELECT details FROM events WHERE entity_type='delivery' AND entity_id=? "
        "AND action='strategy_diagnosis' ORDER BY id DESC LIMIT 1",
        (candidate,),
    ).fetchone()
    strategy = json.loads(strategy_row["details"]) if strategy_row else None
    diagnosed = strategy.get("failures", 0) if strategy else 0
    stops = (
        (["deadline_expired"] if expired else [])
        + (["call_budget_exhausted"] if call_exhausted else [])
        + (
            ["repeated_failure"]
            if failures >= row["failure_limit"] and diagnosed < failures
            else []
        )
    )
    return {
        "candidate_id": candidate,
        "contract": contract,
        "used": used,
        "original_limits": original_limits,
        "effective_limits": limits,
        "amendments": additions,
        "effective_deadline": deadline,
        "remaining": {k: limits[k] - used[k] for k in used},
        "failures": failures,
        "failure_limit": row["failure_limit"],
        "state": "strategy_required" if stops else "active",
        "stop_reasons": stops,
        "deadline_expired": expired,
        "calls": calls,
        "first_incomplete_step": first_step,
        "strategy_diagnosis": strategy,
        "operations": operations,
        "next_action": "Resume running operation by id; otherwise execute first incomplete task step. "
        "At strategy_required record diagnosis/decomposition; budgets cannot be renewed here.",
    }


def status(svc, slug: str) -> dict | None:
    svc._require_task(slug)
    return projection(svc.be._conn, slug)


def diagnose(
    svc, slug: str, *, cause: str, changed_strategy: str, rejected: str, next_action: str
) -> dict:
    """Record an explicit strategy change without renewing any remaining allowance."""
    detail: dict[str, Any] = {
        "cause": cause,
        "changed_strategy": changed_strategy,
        "rejected": rejected,
        "next_action": next_action,
    }
    if any(not isinstance(value, str) or not value.strip() for value in detail.values()):
        raise ServiceError(
            "delivery diagnosis requires cause, changed strategy, rejected approach and next action"
        )
    with svc.be.transaction():
        current_session(svc.be._conn)
        state = status(svc, slug)
        if state is None:
            raise ServiceError("task has no delivery package")
        detail["failures"] = state["failures"]
        detail["used"] = state["used"]
        svc.be.event_add(
            "delivery", state["candidate_id"], "strategy_diagnosis", json.dumps(detail)
        )
    result = status(svc, slug)
    if result is None:
        raise ServiceError("delivery binding disappeared")
    return result


def require_can_work(conn, slug: str) -> None:
    state = projection(conn, slug)
    if state and state["state"] == "strategy_required":
        raise ServiceError(
            "DELIVERY_STRATEGY_REQUIRED: repeated failure; save diagnosis and handoff"
        )


def require_can_close(conn, slug: str) -> None:
    require_can_work(conn, slug)
    state = projection(conn, slug)
    if state and any(op["state"] == "running" for op in state["operations"]):
        raise ServiceError("DELIVERY_RESUME_REQUIRED: unfinished operation cannot become DONE")


def reserve(conn, slug: str, kind: str, key: str) -> dict | None:
    with atomic(conn):
        state = projection(conn, slug)
        if state is None:
            return None
        task = conn.execute("SELECT id FROM tasks WHERE slug=?", (slug,)).fetchone()
        lifecycle = conn.execute("SELECT status FROM tasks WHERE slug=?", (slug,)).fetchone()
        if lifecycle["status"] == "done":
            raise ServiceError("DELIVERY_TERMINAL: completed tasks cannot reserve new work")
        conn.execute(
            "INSERT OR IGNORE INTO delivery_members(task_id,candidate_id) VALUES(?,?)",
            (task["id"], state["candidate_id"]),
        )
        owner = current_session(conn)
        from delivery_observation import require_observed

        require_observed(conn, state["candidate_id"], owner)
        existing = conn.execute(
            "SELECT * FROM delivery_operations WHERE candidate_id=? AND kind=? AND operation_key=?",
            (state["candidate_id"], kind, key),
        ).fetchone()
        if existing:
            return dict(existing)
        require_can_work(conn, slug)
        running = [
            op for op in state["operations"] if op["kind"] == kind and op["state"] == "running"
        ]
        if running:
            raise ServiceError("DELIVERY_RESUME_REQUIRED: " + running[0]["operation_id"])
        if state["remaining"].get(kind, 0) <= 0:
            raise ServiceError(
                "DELIVERY_BUDGET_EXHAUSTED: strategy review required; no new " + kind
            )
        op = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO delivery_operations(operation_id,candidate_id,kind,operation_key,owner_session,state,result_json,created_at) VALUES(?,?,?,?,?,'running',?,?)",
            (
                op,
                state["candidate_id"],
                kind,
                key,
                owner,
                json.dumps(
                    {
                        "dispatch": {
                            "pid": os.getpid(),
                            "transport": "service",
                            "poll": f"delivery resume {slug} {op}",
                        }
                    }
                ),
                utcnow_iso(),
            ),
        )
        return dict(
            conn.execute("SELECT * FROM delivery_operations WHERE operation_id=?", (op,)).fetchone()
        )


def finish(conn, operation_id: str, *, passed: bool, result: Any) -> None:
    with atomic(conn):
        changed = conn.execute(
            "UPDATE delivery_operations SET state=?,result_json=? WHERE operation_id=? AND state='running'",
            ("passed" if passed else "failed", json.dumps(result, default=str), operation_id),
        ).rowcount
        if changed != 1:
            raise ServiceError("delivery operation already finished or missing")


def resume(svc, slug: str, operation_id: str) -> dict:
    """Return the durable poll target; preserve original owner, never redispatch."""
    current_session(svc.be._conn)
    state = projection(svc.be._conn, slug)
    if state is None:
        raise ServiceError("task has no delivery package")
    for op in state.get("operations", []):
        if op["operation_id"] == operation_id:
            from delivery_observation import require_observed

            require_observed(svc.be._conn, state["candidate_id"], current_session(svc.be._conn))
            return {
                **op,
                "observer_session": current_session(svc.be._conn),
                "action": "poll existing operation_key; do not launch another worker",
            }
    raise ServiceError("operation does not belong to this candidate")

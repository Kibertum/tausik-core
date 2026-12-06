"""Bounded live views with stable candidate-addressed recovery of full records."""

from __future__ import annotations

import hashlib
import json

from delivery_budget import candidate_for, projection
from tausik_utils import ServiceError


def compact(conn, slug):
    full = projection(conn, slug)
    if full is None:
        return None
    operations = full["operations"]
    command = ".tausik/tausik delivery history " + full["candidate_id"]
    return {
        k: full[k]
        for k in (
            "candidate_id",
            "original_limits",
            "effective_limits",
            "used",
            "remaining",
            "failures",
            "failure_limit",
            "state",
            "stop_reasons",
            "deadline_expired",
            "effective_deadline",
            "calls",
            "first_incomplete_step",
        )
    } | {
        "history": {
            "command": command,
            "contract_sha256": hashlib.sha256(
                json.dumps(full["contract"], sort_keys=True).encode()
            ).hexdigest(),
            "operations": len(operations),
            "amendments": len(full["amendments"]),
            "includes": [
                "original_contract",
                "operations_and_results",
                "amendments",
                "strategy_history",
                "task_logs_and_evidence_refs",
            ],
        },
        "operations": [
            {k: op[k] for k in ("operation_id", "kind", "operation_key", "owner_session", "state")}
            for op in operations
            if op["state"] == "running"
        ],
        "latest_operation": {k: operations[-1][k] for k in ("operation_id", "kind", "state")}
        if operations
        else None,
        "next_action": "Poll running operation by id. At strategy_required read full history and diagnose; otherwise continue first incomplete step. Observation grants no lease.",
    }


def history(svc, candidate_id):
    conn = svc.be._conn
    package = conn.execute(
        "SELECT * FROM delivery_packages WHERE candidate_id=?", (candidate_id,)
    ).fetchone()
    if package is None:
        raise ServiceError("delivery candidate not found")
    members = []
    for row in conn.execute("SELECT slug FROM tasks ORDER BY id"):
        from delivery_identity import DeliveryAmbiguous

        try:
            if candidate_for(conn, row["slug"]) == candidate_id:
                members.append(row["slug"])
        except DeliveryAmbiguous:
            continue
    from delivery_amendment import amendments

    return {
        "candidate_id": candidate_id,
        "package": dict(package),
        "contract": json.loads(package["contract_json"]),
        "members": members,
        "operations": [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM delivery_operations WHERE candidate_id=? ORDER BY created_at,rowid",
                (candidate_id,),
            )
        ],
        "amendments": amendments(conn, candidate_id),
        "events": [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM events WHERE entity_type='delivery' AND entity_id=? ORDER BY id",
                (candidate_id,),
            )
        ],
        "task_logs": {slug: svc.be.task_log_list(slug) for slug in members},
        "authority": "Read-only history; no execution lease or evidence reuse granted",
    }

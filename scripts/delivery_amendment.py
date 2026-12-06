"""Record explicit owner instructions through the normal protected CLI boundary.

The authorization reference is an auditable owner instruction, not a signature
or a replacement for host identity. Time-only extensions preserve attempt limits.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

from delivery_budget import current_session, status
from project_root import root_from_service
from tausik_utils import ServiceError, utcnow_iso


def amendments(conn, candidate):
    return [
        {**dict(row), "payload": json.loads(row["payload_json"])}
        for row in conn.execute(
            "SELECT * FROM delivery_amendments WHERE candidate_id=? ORDER BY id", (candidate,)
        )
    ]


def amend(
    svc,
    slug,
    *,
    authorization_id,
    authorization_ref,
    reason,
    add_verify,
    max_minutes,
    add_calls=0,
    add_review=0,
):
    if any(
        not isinstance(s, str) or not s.strip()
        for s in (authorization_id, authorization_ref, reason)
    ):
        raise ServiceError("delivery amendment requires owner instruction id, reference and reason")
    if type(add_verify) is not int or add_verify < 0:
        raise ServiceError("delivery amendment verify addition must be a nonnegative integer")
    if type(max_minutes) is not int or max_minutes <= 0:
        raise ServiceError("delivery amendment duration must be a positive integer")
    if type(add_calls) is not int or add_calls < 0:
        raise ServiceError("delivery amendment call addition must be a nonnegative integer")
    if type(add_review) is not int or add_review < 0:
        raise ServiceError("delivery amendment review addition must be a nonnegative integer")
    root = root_from_service(svc)
    if root is None:
        raise ServiceError("delivery amendment requires project root")
    path = (Path(root) / authorization_ref).resolve()
    if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
        raise ServiceError("owner instruction reference must be a retained project file")
    source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    conn = svc.be._conn
    with svc.be.transaction():
        sid = current_session(conn)
        state = status(svc, slug)
        if state is None:
            raise ServiceError("task has no delivery package")
        if svc._require_task(slug)["status"] == "done":
            raise ServiceError("DELIVERY_TERMINAL: cannot amend completed work")
        request = {
            "authorization_ref": authorization_ref,
            "source_sha256": source_hash,
            "reason": reason,
            "add_verify": add_verify,
            "max_minutes": max_minutes,
        }
        # Preserve the byte shape of historical zero-call requests for replay.
        if add_calls:
            if not isinstance(state["contract"].get("call_budget"), int):
                raise ServiceError("delivery call addition requires a finite original call budget")
            request["add_calls"] = add_calls
        if add_review:
            request["add_review"] = add_review
        existing = conn.execute(
            "SELECT * FROM delivery_amendments WHERE authorization_id=?", (authorization_id,)
        ).fetchone()
        if existing:
            old = json.loads(existing["payload_json"])
            if existing["candidate_id"] != state["candidate_id"] or old["request"] != request:
                raise ServiceError("DELIVERY_AUTHORIZATION_CONFLICT: instruction already recorded")
            return {"amendment_id": existing["id"], "replayed": True}
        if any(op["state"] == "running" for op in state["operations"]):
            raise ServiceError(
                "DELIVERY_RESUME_REQUIRED: finish existing operation before amendment"
            )
        session = conn.execute("SELECT started_at FROM sessions WHERE id=?", (sid,)).fetchone()
        deadline = (
            datetime.fromisoformat(session["started_at"]) + timedelta(minutes=max_minutes)
        ).isoformat()
        payload = {
            "request": request,
            "deadline": deadline,
            "before": {
                k: state[k]
                for k in (
                    "original_limits",
                    "used",
                    "remaining",
                    "failures",
                    "state",
                    "stop_reasons",
                )
            },
            "authority": "Recorded owner instruction; host authorization remains independently required",
        }
        cursor = conn.execute(
            "INSERT INTO delivery_amendments(candidate_id,authorization_id,owner_session,payload_json,created_at) "
            "VALUES(?,?,?,?,?)",
            (state["candidate_id"], authorization_id, sid, json.dumps(payload), utcnow_iso()),
        )
        svc.be.event_add(
            "delivery",
            state["candidate_id"],
            "budget_amended",
            json.dumps({"amendment_id": cursor.lastrowid, **payload}),
        )
        return {"amendment_id": cursor.lastrowid, "replayed": False}

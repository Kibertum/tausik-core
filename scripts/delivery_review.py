"""Bind complete review inventories to the durable candidate ledger."""

from __future__ import annotations

from typing import Any
from functools import wraps

from delivery_budget import atomic, candidate_for, finish, projection
from tausik_utils import ServiceError


def atomic_packet(issue):
    @wraps(issue)
    def wrapped(svc, *args, **kwargs):
        with svc.be.transaction():
            return issue(svc, *args, **kwargs)

    return wrapped


def validate_inventory(conn, results):
    for slug, item in results.items():
        if candidate_for(conn, slug) is None:
            continue
        if item.get("findings_complete") is not True:
            raise ServiceError(
                "DELIVERY_INVENTORY_REQUIRED: complete agreed review scope before repair"
            )
        if len(set(item.get("finding_refs", []))) < item["high"] + item["critical"]:
            raise ServiceError(
                "DELIVERY_INVENTORY_REQUIRED: confirmed findings need durable references"
            )


def finish_round(svc, cohort_id, round_number, results):
    conn = svc.be._conn
    key = f"cohort:{cohort_id}:round:{round_number}"
    candidates: dict[str, Any] = {}
    for slug, item in results.items():
        state = projection(conn, slug)
        if state:
            candidates.setdefault(state["candidate_id"], [state, {}])[1][slug] = item
    with atomic(conn):
        for state, items in candidates.values():
            operation = next(op for op in state["operations"] if op["operation_key"] == key)
            if operation["state"] != "running":
                continue
            passed = all(
                not (i["high"] or i["critical"]) and i["dependency_map_complete"]
                for i in items.values()
            )
            finish(conn, operation["operation_id"], passed=passed, result=items)


def retire_stale_packets(svc, members):
    """Retire only deterministically stale issued work; never fabricate a review verdict."""
    import json

    from review_cohort import _packet, _root, _now

    conn = svc.be._conn
    candidates = {candidate_for(conn, slug) for slug in members} - {None}
    with svc.be.transaction():
        for candidate in candidates:
            for operation in conn.execute(
                "SELECT * FROM delivery_operations WHERE candidate_id=? AND kind='review' AND state='running'",
                (candidate,),
            ).fetchall():
                key = operation["operation_key"].split(":")
                if len(key) != 4 or key[0] != "cohort" or key[2] != "round":
                    continue
                cohort_id, number = int(key[1]), int(key[3])
                cohort = conn.execute(
                    "SELECT * FROM review_cohorts WHERE id=?", (cohort_id,)
                ).fetchone()
                issued = conn.execute(
                    "SELECT * FROM review_cohort_packets WHERE cohort_pk=? AND round_number=?",
                    (cohort_id, number),
                ).fetchone()
                if issued is None or cohort is None:
                    continue
                packet = json.loads(issued["packet_json"])
                current = _packet(
                    conn, packet["members"], _root(svc), number, json.loads(cohort["routes_json"])
                )
                if current["packet_digest"] == issued["packet_digest"]:
                    continue
                result = {
                    "reason": "review_packet_invalidated",
                    "cohort_id": cohort_id,
                    "packet_digest": issued["packet_digest"],
                    "product_verdict": None,
                }
                finish(conn, operation["operation_id"], passed=False, result=result)
                conn.execute(
                    "UPDATE review_cohorts SET state='invalidated',updated_at=? WHERE id=?",
                    (_now(), cohort_id),
                )
                svc.be.event_add("delivery", candidate, "packet_invalidated", json.dumps(result))

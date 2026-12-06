"""Conservative overlap fallback for decompositions missing an explicit binding."""

from __future__ import annotations

import json

from tausik_utils import ServiceError


class DeliveryAmbiguous(ServiceError):
    """Only the task with ambiguous membership must stop."""


def _files(raw):
    return {str(p).replace("\\", "/").casefold() for p in json.loads(raw or "[]")}


def overlapping_candidate(conn, slug) -> str | None:
    task = conn.execute(
        "SELECT scope,relevant_files,status FROM tasks WHERE slug=?", (slug,)
    ).fetchone()
    if task is None or task["status"] == "done":
        return None
    paths = _files(task["relevant_files"])
    matches = set()
    for member in conn.execute(
        "SELECT m.candidate_id,t.scope,t.relevant_files,p.contract_json FROM delivery_members m "
        "JOIN tasks t ON t.id=m.task_id JOIN delivery_packages p ON p.candidate_id=m.candidate_id"
    ):
        original = json.loads(member["contract_json"])
        same_scope = task["scope"] and task["scope"] in (member["scope"], original["scope"])
        if same_scope or paths & (
            _files(member["relevant_files"]) | _files(original.get("relevant_files"))
        ):
            matches.add(member["candidate_id"])
    if len(matches) > 1:
        raise DeliveryAmbiguous(
            "DELIVERY_AMBIGUOUS: scope overlaps multiple packages; resolve decomposition"
        )
    return str(next(iter(matches))) if matches else None

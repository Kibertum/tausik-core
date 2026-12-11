"""Reserve verification before dispatch; an interrupted run remains resumable."""

from __future__ import annotations

import uuid
import json
from functools import wraps
from contextlib import contextmanager
from contextvars import ContextVar

from delivery_budget import atomic, candidate_for, finish, reserve, require_can_close
from delivery_identity import DeliveryAmbiguous
from tausik_utils import ServiceError

_POOL_MEMBERS: ContextVar[tuple[str, ...]] = ContextVar("delivery_pool_members", default=())


@contextmanager
def pooled_verification_members(members):
    token = _POOL_MEMBERS.set(tuple(members))
    try:
        yield
    finally:
        _POOL_MEMBERS.reset(token)


def bounded_verify(run):
    @wraps(run)
    def wrapped(conn, slug, *args, **kwargs):
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='delivery_packages'"
        ).fetchone():
            return run(conn, slug, *args, **kwargs)
        files = args[0] if args else kwargs.get("relevant_files")
        targets = operation_targets(conn, slug, files)
        if kwargs.get("trigger", "task-done") == "task-done":
            for target in targets:
                require_can_close(conn, target)
            return run(conn, slug, *args, **kwargs)
        if not targets:
            return run(conn, slug, *args, **kwargs)
        operations = []
        with atomic(conn):
            for target in targets:
                operation = reserve(conn, target, "verify", "verify:" + str(uuid.uuid4()))
                if operation is None:
                    raise ServiceError("delivery binding disappeared before dispatch")
                operations.append(operation)
        try:
            result = run(conn, slug, *args, **kwargs)
        except Exception as exc:
            with atomic(conn):
                for operation in operations:
                    finish(
                        conn, operation["operation_id"], passed=False, result={"error": str(exc)}
                    )
            raise
        with atomic(conn):
            for operation in operations:
                finish(
                    conn,
                    operation["operation_id"],
                    passed=result[0],
                    result={
                        "status": result[2],
                        "evidence": kwargs.get("details"),
                    },
                )
        return result

    return wrapped


def operation_targets(conn, slug, files):
    """Union-scope verification charges every distinct affected package."""
    candidates: dict[str, str] = {}
    for member in (*_POOL_MEMBERS.get(), *((slug,) if slug else ())):
        candidate = candidate_for(conn, member)
        if candidate:
            candidates.setdefault(candidate, member)
    from verify_run_record import _project_dir_from_conn
    from workflow_policy import is_strict
    import os

    if not is_strict(os.path.join(_project_dir_from_conn(conn), ".tausik")):
        return list(candidates.values())
    independent_from = set()
    for candidate in candidates:
        row = conn.execute(
            "SELECT contract_json FROM delivery_packages WHERE candidate_id=?", (candidate,)
        ).fetchone()
        origin = json.loads(row["contract_json"]).get("independent_work", {})
        independent_from.update(origin.get("previous_candidate_ids", []))
    paths = {str(p).replace("\\", "/").casefold() for p in (files or [])}
    for row in conn.execute(
        "SELECT slug,relevant_files FROM tasks WHERE status!='done' ORDER BY id"
    ):
        member_paths = {
            str(p).replace("\\", "/").casefold() for p in json.loads(row["relevant_files"] or "[]")
        }
        if (not slug and not files) or paths & member_paths:
            try:
                candidate = candidate_for(conn, row["slug"])
            except DeliveryAmbiguous:
                continue
            if candidate and candidate not in independent_from:
                candidates.setdefault(candidate, row["slug"])
    return list(candidates.values())

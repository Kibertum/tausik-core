"""Re-read actual candidate inputs in each session; observations confer no lease."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from delivery_budget import atomic, candidate_for, current_session
from delivery_identity import DeliveryAmbiguous
from review_routing import review_state_fingerprint
from tausik_utils import ServiceError, utcnow_iso


def snapshot(conn, candidate):
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    root = Path(path).resolve().parent.parent
    tasks = []
    for row in conn.execute("SELECT slug FROM tasks ORDER BY id"):
        try:
            if candidate_for(conn, row["slug"]) == candidate:
                tasks.append(row["slug"])
        except DeliveryAmbiguous:
            continue
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        text=True,
        timeout=10,
        check=False,
    )
    state = {
        "head": head.stdout.strip() if head.returncode == 0 else None,
        "tasks": {slug: review_state_fingerprint(conn, slug, root) for slug in tasks},
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def observe(svc, slug):
    conn = svc.be._conn
    with atomic(conn):
        candidate = candidate_for(conn, slug)
        if candidate is None:
            raise ServiceError("task has no delivery package")
        sid = current_session(conn)
        digest = snapshot(conn, candidate)
        conn.execute(
            "INSERT INTO delivery_observations(candidate_id,session_id,snapshot,observed_at) VALUES(?,?,?,?) "
            "ON CONFLICT(candidate_id,session_id) DO UPDATE SET "
            "snapshot=excluded.snapshot,observed_at=excluded.observed_at",
            (candidate, sid, digest, utcnow_iso()),
        )
    return {
        "candidate_id": candidate,
        "session_id": sid,
        "snapshot": digest,
        "authority": "observation only; existing host identity and lease rules still apply",
    }


def require_observed(conn, candidate, sid):
    row = conn.execute(
        "SELECT snapshot FROM delivery_observations WHERE candidate_id=? AND session_id=?",
        (candidate, sid),
    ).fetchone()
    if row is None or row["snapshot"] != snapshot(conn, candidate):
        raise ServiceError("DELIVERY_OBSERVE_REQUIRED: re-read actual state with delivery observe")

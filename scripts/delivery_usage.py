"""Use existing PostToolUse accounting, without session/task counter resets."""

from __future__ import annotations

import sqlite3
import uuid

from delivery_budget import candidate_for
from tausik_utils import utcnow_iso


def record_tool_call(conn, slugs, invocation_id=None):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='delivery_calls'").fetchone():
        return
    previous = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        candidates = {candidate_for(conn, slug) for slug in slugs} - {None}
        key = invocation_id or str(uuid.uuid4())
        for candidate in candidates:
            conn.execute(
                "INSERT OR IGNORE INTO delivery_calls(candidate_id,invocation_id,recorded_at) "
                "VALUES(?,?,?)",
                (candidate, key, utcnow_iso()),
            )
    finally:
        conn.row_factory = previous


def call_projection(conn, candidate, contract):
    used = conn.execute(
        "SELECT COUNT(*) FROM delivery_calls WHERE candidate_id=?", (candidate,)
    ).fetchone()[0]
    limit = contract.get("call_budget")
    return {
        "observed": used,
        "limit": limit,
        "remaining": max(0, limit - used) if isinstance(limit, int) else None,
        "coverage": "existing PostToolUse mutating-tool accounting; absent hooks are unknown",
    }

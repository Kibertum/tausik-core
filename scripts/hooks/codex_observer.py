#!/usr/bin/env python3
"""One bounded, best-effort Codex observer; memory-preflight audit stays separate."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from posttool_usage import _current_session_id, _extract_usage, _insert_event
from cost_pricing import calculate_cost_usd
from delivery_usage import record_tool_call
from write_tools import WRITE_TOOLS, MCP_SHELL_TOOLS

OBSERVATION_SECONDS = 1.0
BUSY_SECONDS = 0.1
RECENT_INVOCATIONS = 128
_COUNTED_TOOLS = frozenset((*WRITE_TOOLS, *MCP_SHELL_TOOLS, "Bash", "PowerShell", "apply_patch"))


def record_observation(project: str, event: dict, *, deadline: float | None = None) -> bool:
    """Commit usage, activity and counters together, or leave all unchanged."""
    db = Path(project) / ".tausik/tausik.db"
    if not db.is_file():
        return False
    stop_at = deadline if deadline is not None else time.monotonic() + OBSERVATION_SECONDS
    remaining = stop_at - time.monotonic()
    if remaining <= 0:
        return False
    connection = sqlite3.connect(db, timeout=min(BUSY_SECONDS, remaining), isolation_level=None)
    connection.set_progress_handler(lambda: int(time.monotonic() >= stop_at), 100)
    try:
        connection.execute("BEGIN IMMEDIATE")
        active = [
            row[0] for row in connection.execute("SELECT slug FROM tasks WHERE status='active'")
        ]
        thread = event.get("session_id")
        bindings = (
            connection.execute(
                "SELECT session_id,task_slug FROM execution_leases WHERE host_instance='codex' "
                "AND thread_id=? AND revoked_at IS NULL ORDER BY id DESC LIMIT 2",
                (thread,),
            ).fetchall()
            if isinstance(thread, str)
            else []
        )
        session_id = (
            bindings[0][0]
            if len(bindings) == 1
            else (None if thread else _current_session_id(connection))
        )
        bound = bindings[0][1] if len(bindings) == 1 else None
        slugs = [bound] if bound in active else (active if not thread and len(active) == 1 else [])
        invocation = event.get("tool_use_id")
        seen_key = f"codex_observer_seen:{session_id}"
        seen = []
        if isinstance(invocation, str) and invocation:
            row = connection.execute("SELECT value FROM meta WHERE key=?", (seen_key,)).fetchone()
            if row:
                seen = json.loads(row[0])
            if invocation in seen:
                connection.rollback()
                return True
        tool = event.get("tool_name")
        tokens_in, tokens_out, model = _extract_usage(event)
        _insert_event(
            connection,
            session_id,
            slugs[0] if len(slugs) == 1 else None,
            model,
            tokens_in,
            tokens_out,
            calculate_cost_usd(model, tokens_in, tokens_out),
            tool if isinstance(tool, str) else None,
            commit=False,
        )
        connection.execute(
            "INSERT INTO events(entity_type,entity_id,action) VALUES('session','agent','tool_use')"
        )
        if tool in _COUNTED_TOOLS:
            for slug in slugs:
                connection.execute(
                    "INSERT INTO meta(key,value) VALUES(?, '1') ON CONFLICT(key) DO UPDATE "
                    "SET value=CAST(value AS INTEGER)+1",
                    (f"tool_calls:{slug}",),
                )
            record_tool_call(connection, slugs, invocation)
        if isinstance(invocation, str) and invocation:
            connection.execute(
                "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (seen_key, json.dumps([*seen, invocation][-RECENT_INVOCATIONS:])),
            )
        if time.monotonic() >= stop_at:
            connection.rollback()
            return False
        connection.commit()
        return True
    except (sqlite3.Error, ValueError, TypeError):
        connection.set_progress_handler(None, 0)
        connection.rollback()
        return False
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    if os.environ.get("TAUSIK_SKIP_HOOKS"):
        return 0
    deadline = time.monotonic() + OBSERVATION_SECONDS
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            return 0
        if not record_observation(args.project, event, deadline=deadline):
            print(
                "Codex observation not persisted within its budget; tool result is unaffected.",
                file=sys.stderr,
            )
    except (OSError, sqlite3.Error, ValueError, TypeError):
        print("Codex observation unavailable; tool result is unaffected.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

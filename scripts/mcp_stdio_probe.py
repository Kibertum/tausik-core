"""Shared stdio MCP initialize probe for doctor (Cursor, Kilo, …)."""

from __future__ import annotations

import contextlib
import json
import subprocess
import threading

_WS_VAR = "${workspaceFolder}"
_DEFAULT_TIMEOUT_S = 25.0
_DEFAULT_SERVER = "tausik-project"


def probe_mcp_server(
    command: list[str],
    project_dir: str,
    timeout: float = _DEFAULT_TIMEOUT_S,
    expected_name: str = _DEFAULT_SERVER,
) -> tuple[bool, str]:
    """Run the configured MCP command and perform an initialize handshake.

    Returns (ok, detail). Separates "the config parses" from "the host can load
    the server". The child is terminated before returning.
    """
    cmd = [str(c).replace(_WS_VAR, project_dir) for c in command]
    request = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "tausik-doctor", "version": "1"},
            },
        }
    )
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=project_dir,
        )
    except OSError as e:
        return False, f"spawn failed: {e}"

    try:
        if proc.stdin is None or proc.stdout is None:
            raise OSError("pipes unavailable")
        proc.stdin.write(request + "\n")
        proc.stdin.flush()
    except Exception as e:  # noqa: BLE001 — a broken pipe is a probe finding
        with contextlib.suppress(Exception):
            proc.terminate()
            proc.wait(timeout=5)
        return False, f"failed to send initialize: {e}"

    box: dict[str, str] = {}

    def _read() -> None:
        try:
            box["line"] = proc.stdout.readline()  # type: ignore[union-attr]
        except Exception as e:  # noqa: BLE001 — a dead pipe is a probe finding
            box["error"] = str(e)

    reader = threading.Thread(target=_read, daemon=True)
    reader.start()
    reader.join(timeout)
    with contextlib.suppress(Exception):
        proc.terminate()
        proc.wait(timeout=5)

    line = box.get("line", "")
    if not line.strip():
        if "error" in box:
            return False, f"no initialize response (read error: {box['error']})"
        return False, f"no initialize response within {timeout:.0f}s"
    try:
        resp = json.loads(line)
        info = resp["result"]["serverInfo"]
        name = str(info.get("name", ""))
        version = str(info.get("version", "?"))
    except Exception as e:  # noqa: BLE001 — malformed reply is a finding
        return False, f"unreadable initialize response: {e}: {line[:120]!r}"
    if name != expected_name:
        return False, f"unexpected server name {name!r} (expected {expected_name!r})"
    return True, f"initialize handshake OK ({name} {version})"

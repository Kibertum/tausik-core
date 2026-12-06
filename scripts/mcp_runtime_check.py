"""Verify the project venv can run TAUSIK MCP servers (mcp 1.x + list_tools).

Broken wrappers or mcp>=2 look like Cursor MCP Error / fake credential prompts.
Remediation must never steer to host Authenticate flows — only venv repair.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

# Byte-exact agent/doctor remediation — no Authenticate / OAuth wording.
MCP_VENV_REMEDIATION = (
    "venv broken or wrong mcp major (need mcp>=1.0,<2 with Server.list_tools). "
    "Fix: delete .tausik/venv then run: python bootstrap/bootstrap.py --ide cursor "
    "Or: .tausik/venv/Scripts/python.exe -m pip install 'mcp>=1.0.0,<2.0.0' "
    "(Unix: .tausik/venv/bin/python -m pip install 'mcp>=1.0.0,<2.0.0'); "
    "then toggle the MCP server off/on or Reload Window."
)

_SMOKE_CODE = (
    "import importlib.metadata as m\n"
    "from mcp.server import Server\n"
    "v = m.version('mcp')\n"
    "maj = int(v.split('.', 1)[0])\n"
    "assert 1 <= maj < 2, f'mcp major {maj} not in [1,2)'\n"
    "assert hasattr(Server('t'), 'list_tools'), 'Server.list_tools missing'\n"
    "print(v)\n"
)

_MCP_REQ_LINE = re.compile(r"^\s*mcp(\s*[<=>!~]|$)", re.IGNORECASE | re.MULTILINE)


def requirements_expect_mcp(req_file: str | os.PathLike[str]) -> bool:
    """Require the MCP smoke when declared or when present requirements cannot be read."""
    path = Path(req_file)
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return True
    return bool(_MCP_REQ_LINE.search(text))


def parse_mcp_major(version: str) -> int | None:
    """Return major version int, or None if unparsable."""
    head = version.strip().split(".", 1)[0]
    if not head.isdigit():
        return None
    return int(head)


def classify_mcp_version(version: str) -> tuple[bool, str]:
    """Return (ok, detail) for an installed mcp version string."""
    major = parse_mcp_major(version)
    if major is None:
        return False, f"unreadable mcp version {version!r}"
    if major < 1 or major >= 2:
        return False, f"mcp {version} major={major} outside [1,2)"
    return True, f"mcp {version}"


def verify_mcp_runtime(python_exe: str, *, timeout: float = 30.0) -> tuple[bool, str]:
    """Run smoke in *python_exe*: import mcp, major in [1,2), Server.list_tools."""
    if not python_exe or not os.path.isfile(python_exe):
        return False, f"python not found: {python_exe!r}"
    try:
        result = subprocess.run(
            [python_exe, "-c", _SMOKE_CODE],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return False, f"mcp smoke timed out after {timeout:.0f}s"
    except OSError as exc:
        return False, f"mcp smoke spawn failed: {exc}"
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "").strip()
        snippet = err.splitlines()[-1] if err else f"exit {result.returncode}"
        return False, f"mcp smoke failed: {snippet}"
    lines = (result.stdout or "").strip().splitlines()
    if not lines:
        return False, f"mcp smoke returned no version — {MCP_VENV_REMEDIATION}"
    version = lines[-1].strip()
    ok, detail = classify_mcp_version(version)
    if not ok:
        return False, detail
    return True, detail


def doctor_venv_mcp_status(project_dir: str) -> tuple[str, str, str]:
    """Return (severity, label, detail) for doctor Python venv + mcp smoke."""
    label = "Python venv"
    venv_dir = os.path.join(project_dir, ".tausik", "venv")
    if not os.path.isdir(venv_dir):
        return (
            "fail",
            label,
            "not found at .tausik/venv — run: python bootstrap/bootstrap.py",
        )
    try:
        from skill_deps import _resolve_venv_python

        venv_python = _resolve_venv_python(os.path.join(project_dir, ".tausik"))
    except Exception as exc:  # noqa: BLE001 — doctor stays up
        return ("warn", label, f"{venv_dir} (interpreter lookup failed: {exc})")
    if not venv_python:
        return ("fail", label, f"{venv_dir} has no python — {MCP_VENV_REMEDIATION}")
    ok, detail = verify_mcp_runtime(venv_python)
    if ok:
        return ("ok", label, f"{venv_dir} ({detail})")
    return ("fail", label, f"{detail} — {MCP_VENV_REMEDIATION}")


def venv_scripts_look_broken(tausik_dir: str | os.PathLike[str]) -> bool:
    """True when pip/mcp console scripts exist but import mcp fails (hollow venv)."""
    root = Path(tausik_dir) / "venv"
    if os.name == "nt":
        scripts = root / "Scripts"
        python = scripts / "python.exe"
        markers = [scripts / "pip.exe", scripts / "mcp.exe"]
    else:
        scripts = root / "bin"
        python = scripts / "python"
        if not python.is_file():
            python = scripts / "python3"
        markers = [scripts / "pip", scripts / "mcp"]
    if not python.is_file():
        return False
    if not any(m.is_file() for m in markers):
        return False
    ok, _ = verify_mcp_runtime(str(python))
    return not ok

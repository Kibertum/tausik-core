"""Attest the Cursor hook transport before issuing trusted authority."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import sys

from hooks.cursor_command import split_cursor_command
from testing_venv_pytest import tausik_venv_python


def _supported_interpreter(project_dir: str, configured: str) -> bool:
    actual = configured
    if os.name != "nt" and actual.startswith("${workspaceFolder}/"):
        actual = os.path.join(project_dir, actual.removeprefix("${workspaceFolder}/"))
    expected = tausik_venv_python(project_dir)
    if expected is None:
        if os.path.lexists(os.path.join(project_dir, ".tausik", "venv")):
            return False
        expected = sys.executable  # Standalone generation before venv provisioning.
    try:
        return (
            os.path.isabs(actual)
            and (os.name != "nt" or bool(os.path.splitdrive(actual)[0]))
            and os.path.isfile(actual)
            and os.access(actual, os.X_OK)
            and os.path.samefile(actual, expected)
            and os.path.samefile(os.path.dirname(actual), os.path.dirname(expected))
        )
    except (OSError, ValueError):
        return False


def _literal_command(parts: list[str]) -> str:
    """The generated shell form preserves literal values as well as token identity."""
    if os.name == "nt":
        return "& " + " ".join("'" + part.replace("'", "''") + "'" for part in parts)
    return " ".join(shlex.quote(part) for part in parts)


def _same_path(actual: str, expected: str) -> bool:
    # Windows 8.3 aliases and case do not change the file being attested.
    # Preserve the portable workspace token as literal config grammar.
    if "${workspaceFolder}" in actual or "${workspaceFolder}" in expected:
        return actual == expected
    return os.path.normcase(os.path.realpath(actual)) == os.path.normcase(
        os.path.realpath(expected)
    )


def cursor_preflight_hooks_ready(project_dir: str) -> bool:
    """Return whether Cursor's native config invokes exact critical adapters."""
    profile = os.path.join(project_dir, ".cursor")
    try:
        with open(os.path.join(profile, "hooks.json"), encoding="utf-8") as file:
            hooks_text = file.read()
        payload = json.loads(hooks_text)
        with open(os.path.join(profile, "tausik-capability.json"), encoding="utf-8") as file:
            manifest = json.load(file)
    except (OSError, ValueError, TypeError):
        return False
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != 2
        or manifest.get("host") != "cursor"
        or manifest.get("hooks_sha256") != hashlib.sha256(hooks_text.encode("utf-8")).hexdigest()
    ):
        return False
    adapters = manifest.get("adapters")
    if not isinstance(adapters, dict):
        return False
    hooks_dir = os.path.realpath(os.path.join(profile, "scripts", "hooks"))
    required = {
        "cursor_hook.py",
        "cursor_command.py",
        "session_start.py",
        "codex_write_gate.py",
        "memory_preflight_posttool.py",
        "user_prompt_submit.py",
    }
    for name in required:
        path = os.path.join(hooks_dir, name)
        try:
            with open(path, "rb") as file:
                digest = hashlib.sha256(file.read()).hexdigest()
        except OSError:
            return False
        if adapters.get(name) != digest:
            return False
    hooks = payload.get("hooks", {}) if isinstance(payload, dict) else {}
    if not isinstance(hooks, dict):
        return False
    expected = {
        "sessionStart": "session_start.py",
        "beforeSubmitPrompt": "user_prompt_submit.py",
        "preToolUse": "codex_write_gate.py",
        "postToolUse": "memory_preflight_posttool.py",
        "postToolUseFailure": "memory_preflight_posttool.py",
    }
    python_exe = manifest.get("python")
    if (
        not isinstance(python_exe, str)
        or not python_exe
        or not _supported_interpreter(project_dir, python_exe)
    ):
        return False
    project_root = os.path.normpath(project_dir).replace("\\", "/")
    if os.name == "nt":
        adapter = f"{project_root}/.cursor/scripts/hooks/cursor_hook.py"
        project = project_root
    else:
        adapter = "${workspaceFolder}/.cursor/scripts/hooks/cursor_hook.py"
        project = "${workspaceFolder}"
    for event, script in expected.items():
        entries = hooks.get(event, [])
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            return False
        matching = []
        for entry in entries:
            command = str(entry.get("command", ""))
            try:
                parts = split_cursor_command(command)
            except ValueError:
                continue
            call_operator = parts[:1] == ["&"]
            if call_operator != (os.name == "nt"):
                continue
            if call_operator:
                parts = parts[1:]
            if command.strip(" \t") != _literal_command(parts):
                continue
            if parts[:3] != [python_exe, "-X", "utf8"]:
                continue
            if (
                len(parts) != 10
                or (os.name == "nt" and not os.path.isfile(parts[3]))
                or not _same_path(parts[3], adapter)
                or parts[4:9] != ["--event", event, "--script", script, "--project"]
                or not _same_path(parts[9], project)
            ):
                continue
            matching.append(entry)
        # Bootstrap omits matcher for these critical adapters: authority and its
        # audit must see every event, including MCP and future tool categories.
        # A digest-consistent custom filter does not establish that coverage.
        if not matching or not any("matcher" not in entry for entry in matching):
            return False
        if event in {"preToolUse", "stop"} and not all(
            entry.get("failClosed") is True for entry in matching
        ):
            return False
        if event == "stop" and not all(entry.get("loop_limit") == 10 for entry in matching):
            return False
    return True

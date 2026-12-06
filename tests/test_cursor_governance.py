"""Behavioral contract for Cursor rules, hooks, adapter, and host coexistence."""

from __future__ import annotations

import json
import hashlib
import builtins
import os
import subprocess
import sys
import shlex
import shutil
import venv
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "bootstrap"), str(ROOT / "scripts"), str(ROOT / "scripts" / "hooks")]

from bootstrap_generate import (  # noqa: E402
    generate_cursor_hooks_json,
    generate_cursor_rule,
    generate_cursorrules,
)
from bootstrap_rules_upgrade import (  # noqa: E402
    LegacyCursorRuleMigrationError,
    retire_generated_legacy_cursor_rule,
)
from bootstrap_copy import copy_scripts  # noqa: E402
from bootstrap_modes import resolve_bootstrap_targets, run_post_bootstrap  # noqa: E402
from claudemd_state import resolve_claudemd  # noqa: E402
from hooks.cursor_capability import cursor_preflight_hooks_ready  # noqa: E402
from hooks.cursor_hook import adapt_output, map_exit, normalize_event  # noqa: E402
from hooks.cursor_command import split_cursor_command  # noqa: E402
from hooks.codex_write_gate import check_event  # noqa: E402
from ide_utils import detect_ide  # noqa: E402
from service_execution_lease import assertion_from_session_start  # noqa: E402


def test_cursor_rule_is_current_owned_format_and_preserves_user_rules(tmp_path: Path):
    custom = tmp_path / ".cursor" / "rules" / "team.mdc"
    custom.parent.mkdir(parents=True)
    custom.write_text("---\nalwaysApply: true\n---\ncustom\n", encoding="utf-8")
    legacy = tmp_path / ".cursorrules"
    legacy.write_text("user legacy content\n", encoding="utf-8")

    generate_cursor_rule(str(tmp_path), "demo", ["python"])
    generated = tmp_path / ".cursor" / "rules" / "tausik.mdc"
    text = generated.read_text(encoding="utf-8")
    assert text.startswith("---")
    assert "alwaysApply: true" in text
    assert "TAUSIK:GENERATED-SHA256" in text
    assert custom.read_text(encoding="utf-8").endswith("custom\n")
    assert legacy.read_text(encoding="utf-8") == "user legacy content\n"


def test_current_cursor_rule_retires_only_generated_legacy_projection(tmp_path: Path):
    legacy = tmp_path / ".cursorrules"
    generate_cursorrules(str(tmp_path), "demo", ["python"])
    generate_cursor_rule(str(tmp_path), "demo", ["python"])

    assert retire_generated_legacy_cursor_rule(str(tmp_path)) is True
    assert not legacy.exists()
    assert retire_generated_legacy_cursor_rule(str(tmp_path)) is False


@pytest.mark.parametrize(
    "mutation",
    ["stale-digest", "user-edit", "duplicate-marker", "malformed-marker"],
)
def test_current_cursor_rule_preserves_unproven_legacy_projection(tmp_path: Path, mutation: str):
    legacy = tmp_path / ".cursorrules"
    generate_cursorrules(str(tmp_path), "demo", ["python"])
    generate_cursor_rule(str(tmp_path), "demo", ["python"])
    content = legacy.read_text(encoding="utf-8")
    marker = "<!-- TAUSIK:GENERATED-SHA256:"
    if mutation == "stale-digest":
        start = content.index(marker) + len(marker)
        content = content[:start] + ("0" * 64) + content[start + 64 :]
    elif mutation == "user-edit":
        content += "\nUser-owned edit.\n"
    elif mutation == "duplicate-marker":
        content += f"\n{marker}{'0' * 64} -->\n"
    else:
        content = content.replace(" -->", "", 1)
    legacy.write_text(content, encoding="utf-8")
    before = legacy.read_bytes()

    assert retire_generated_legacy_cursor_rule(str(tmp_path)) is False
    assert legacy.read_bytes() == before


@pytest.mark.parametrize("failure", ["read", "unlink"])
def test_current_cursor_rule_operational_retirement_failure_is_not_silent(
    tmp_path: Path, monkeypatch, failure: str
):
    legacy = tmp_path / ".cursorrules"
    generate_cursorrules(str(tmp_path), "demo", ["python"])
    generate_cursor_rule(str(tmp_path), "demo", ["python"])
    if failure == "read":
        original_open = builtins.open

        def refuse_read(path, *args, **kwargs):
            if Path(path) == legacy:
                raise PermissionError("locked legacy rule")
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(builtins, "open", refuse_read)
    else:

        def refuse_unlink(_path):
            raise PermissionError("locked legacy rule")

        monkeypatch.setattr(os, "unlink", refuse_unlink)

    with pytest.raises(LegacyCursorRuleMigrationError, match="close processes"):
        retire_generated_legacy_cursor_rule(str(tmp_path))


def test_cursor_hooks_preserve_user_entries_and_are_idempotent(tmp_path: Path):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    custom = {"command": ".cursor/hooks/custom.ps1", "matcher": "Shell"}
    name_collision = {
        "command": "python tools/cursor_hook.py --event custom",
        "matcher": "Shell",
    }
    (profile / "hooks.json").write_text(
        json.dumps({"version": 1, "hooks": {"preToolUse": [custom, name_collision]}}),
        encoding="utf-8",
    )
    generate_cursor_hooks_json(str(tmp_path), str(profile))
    first = (profile / "hooks.json").read_bytes()
    generate_cursor_hooks_json(str(tmp_path), str(profile))
    assert (profile / "hooks.json").read_bytes() == first
    data = json.loads(first)
    pre = data["hooks"]["preToolUse"]
    assert custom in pre
    assert name_collision in pre
    managed = [entry for entry in pre if ".cursor/scripts/hooks/cursor_hook.py" in entry["command"]]
    assert managed and all(entry["failClosed"] is True for entry in managed)
    assert any("Shell" in entry.get("matcher", "") for entry in managed)
    assert all(entry["failClosed"] is True for entry in data["hooks"]["stop"])
    assert not any("can_stop_gate.py" in entry["command"] for entry in data["hooks"]["stop"])
    assert data["hooks"]["postToolUseFailure"]
    assert any(
        "--script-arg=--auto" in entry["command"] and "--script-arg=--record" in entry["command"]
        for entry in data["hooks"]["sessionEnd"]
    )


@pytest.mark.parametrize("project_name", ["plain", "100% & O'Brien (x) $value"])
def test_cursor_security_capability_is_digest_attested(tmp_path: Path, project_name):
    project = tmp_path / project_name
    profile = project / ".cursor"
    profile.mkdir(parents=True)
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(project), str(profile))
    assert cursor_preflight_hooks_ready(str(project)) is True
    adapter = profile / "scripts" / "hooks" / "cursor_hook.py"
    adapter.write_text(adapter.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
    assert cursor_preflight_hooks_ready(str(project)) is False


@pytest.mark.parametrize(
    "kind", ["missing", "directory", "text", "directory_form", "copy", "relative"]
)
def test_cursor_capability_rejects_unsupported_interpreter(tmp_path, monkeypatch, kind):
    monkeypatch.chdir(tmp_path)
    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path), str(profile))
    assert cursor_preflight_hooks_ready(str(tmp_path)) is True
    target = tmp_path / ("other-python.exe" if os.name == "nt" else "other-python")
    if kind == "text":
        target.write_text("This is not a Python executable.\n", encoding="utf-8")
    elif kind == "copy":
        shutil.copy2(sys.executable, target)
    candidate = {
        "missing": str(target),
        "directory": str(tmp_path),
        "text": str(target),
        "directory_form": sys.executable + "/",
        "copy": str(target),
        # Relative interpreter tokens are unsupported regardless of whether
        # the test temp directory and interpreter occupy the same Windows drive.
        "relative": os.path.basename(sys.executable),
    }[kind]
    hooks_path = profile / "hooks.json"
    payload = json.loads(hooks_path.read_text(encoding="utf-8"))
    manifest_path = profile / "tausik-capability.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    def quote(value):
        return "'" + value.replace("'", "''") + "'" if os.name == "nt" else shlex.quote(value)

    for entries in payload["hooks"].values():
        for entry in entries:
            entry["command"] = entry["command"].replace(
                quote(manifest["python"]), quote(candidate), 1
            )
    hooks_text = json.dumps(payload)
    hooks_path.write_text(hooks_text, encoding="utf-8")
    manifest.update(
        python=candidate, hooks_sha256=hashlib.sha256(hooks_text.encode("utf-8")).hexdigest()
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    if kind in {"missing", "directory", "text", "directory_form"}:
        try:
            result = subprocess.run(
                [candidate, "-c", "print('INTERPRETER_PROBE_EXECUTED')"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
        except OSError:
            pass
        else:
            assert result.returncode != 0 and "INTERPRETER_PROBE_EXECUTED" not in result.stdout
    assert cursor_preflight_hooks_ready(str(tmp_path)) is False


def test_cursor_capability_binds_the_project_venv_context(tmp_path):
    project = tmp_path / "project"
    profile = project / ".cursor"
    profile.mkdir(parents=True)
    copy_scripts(str(ROOT), str(profile))
    builder = venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt")
    local = project / ".tausik/venv"
    foreign = tmp_path / "foreign-venv"
    builder.create(local)
    builder.create(foreign)
    relative = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    generate_cursor_hooks_json(str(project), str(profile), venv_python=str(local / relative))
    assert cursor_preflight_hooks_ready(str(project)) is True
    if os.name == "nt":
        import ctypes

        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetShortPathNameW(str(local / relative), buffer, len(buffer)):
            generate_cursor_hooks_json(str(project), str(profile), venv_python=buffer.value)
            assert cursor_preflight_hooks_ready(str(project)) is True
    generate_cursor_hooks_json(str(project), str(profile), venv_python=str(foreign / relative))
    assert cursor_preflight_hooks_ready(str(project)) is False


@pytest.mark.parametrize(
    "event,script",
    [
        ("sessionStart", "session_start.py"),
        ("beforeSubmitPrompt", "user_prompt_submit.py"),
        ("preToolUse", "codex_write_gate.py"),
        ("postToolUse", "memory_preflight_posttool.py"),
        ("postToolUseFailure", "memory_preflight_posttool.py"),
    ],
)
@pytest.mark.parametrize(
    "field,value",
    [("matcher", value) for value in ["Read", "", "Shell|Write|Delete", None, 42, {}]]
    + [
        ("command_suffix", value)
        for value in [
            "--unsupported-option",
            "--event preToolUse",
            "--script task_gate.py",
            "--project /other",
            "--script-arg=--help",
        ]
    ]
    + [("call_operator", "wrong_host_form")]
    + [("quoted_operator", quoted) for quoted in ["'&'", '"&"']]
    + [("adapter_suffix", suffix) for suffix in sorted({"/", os.sep})],
)
def test_cursor_capability_requires_unfiltered_critical_dispatch(
    tmp_path, event, script, field, value
):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path), str(profile))
    assert cursor_preflight_hooks_ready(str(tmp_path)) is True
    hooks_path = profile / "hooks.json"
    payload = json.loads(hooks_path.read_text(encoding="utf-8"))
    for entry in payload["hooks"][event]:
        if script in entry["command"]:
            if field == "matcher":
                entry["matcher"] = value
            elif field == "command_suffix":
                entry["command"] += " " + value
            elif field == "adapter_suffix":
                entry["command"] = entry["command"].replace(
                    "cursor_hook.py", "cursor_hook.py" + value
                )
                probe = tmp_path / "launch_probe.py"
                probe.write_text("print('LAUNCH_PROBE_EXECUTED')\n", encoding="utf-8")
                for suffix in ("", value):
                    result = subprocess.run(
                        [sys.executable, str(probe) + suffix],
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=30,
                    )
                    assert (result.returncode == 0) == (suffix == "")
                    assert ("LAUNCH_PROBE_EXECUTED" in result.stdout) == (suffix == "")
            elif field == "quoted_operator":
                entry["command"] = value + " " + entry["command"].removeprefix("& ")
            else:
                entry["command"] = (
                    entry["command"].removeprefix("& ")
                    if os.name == "nt"
                    else "& " + entry["command"]
                )
            if field == "call_operator" or (field == "quoted_operator" and os.name == "nt"):
                parser = (
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        "$errors=$null; [System.Management.Automation.Language.Parser]::ParseInput("
                        "[Console]::In.ReadToEnd(),[ref]$null,[ref]$errors)|Out-Null; "
                        "if($errors.Count){exit 1}",
                    ]
                    if os.name == "nt"
                    else ["/bin/sh", "-n"]
                )
                parsed = subprocess.run(
                    parser,
                    input=entry["command"],
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    capture_output=True,
                    timeout=30,
                )
                assert parsed.returncode != 0
    hooks_text = json.dumps(payload)
    hooks_path.write_text(hooks_text, encoding="utf-8")
    manifest_path = profile / "tausik-capability.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["hooks_sha256"] = hashlib.sha256(hooks_text.encode("utf-8")).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert cursor_preflight_hooks_ready(str(tmp_path)) is False


@pytest.mark.parametrize(
    "section,value",
    [
        (section, value)
        for section in ("hooks", "sessionStart")
        for value in (None, [], {}, "invalid", 42)
    ]
    + [("entry", value) for value in (None, [], "invalid", 42)],
)
def test_cursor_capability_refuses_invalid_configuration_containers(tmp_path, section, value):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path), str(profile))
    assert cursor_preflight_hooks_ready(str(tmp_path)) is True
    hooks_path = profile / "hooks.json"
    payload = json.loads(hooks_path.read_text(encoding="utf-8"))
    if section == "hooks":
        payload["hooks"] = value
    elif section == "entry":
        payload["hooks"]["sessionStart"].insert(0, value)
    else:
        payload["hooks"][section] = value
    hooks_text = json.dumps(payload)
    hooks_path.write_text(hooks_text, encoding="utf-8")
    manifest_path = profile / "tausik-capability.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["hooks_sha256"] = hashlib.sha256(hooks_text.encode("utf-8")).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert cursor_preflight_hooks_ready(str(tmp_path)) is False


@pytest.mark.skipif(os.name != "nt", reason="Windows absolute path transport")
def test_cursor_hooks_bake_absolute_paths_on_windows(tmp_path: Path):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path), str(profile), venv_python=sys.executable)
    hooks_text = (profile / "hooks.json").read_text(encoding="utf-8")
    assert "${workspaceFolder}" not in hooks_text
    project_root = os.path.normpath(str(tmp_path)).replace("\\", "/")
    assert project_root in hooks_text
    assert cursor_preflight_hooks_ready(str(tmp_path)) is True


@pytest.mark.skipif(os.name != "nt", reason="Windows short path aliases")
def test_cursor_capability_accepts_same_project_short_path_but_rejects_drift(tmp_path: Path):
    import ctypes

    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path.resolve()), str(profile), venv_python=sys.executable)
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(tmp_path), buffer, len(buffer))
    if not size:
        pytest.skip("filesystem does not expose a short path alias")
    assert cursor_preflight_hooks_ready(buffer.value) is True
    adapter = profile / "scripts/hooks/cursor_hook.py"
    adapter.write_text(adapter.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")
    assert cursor_preflight_hooks_ready(buffer.value) is False


@pytest.mark.skipif(os.name != "nt", reason="Windows absolute path transport")
def test_cursor_capability_rejects_workspace_placeholder_on_windows(tmp_path: Path):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path), str(profile), venv_python=sys.executable)
    hooks_path = profile / "hooks.json"
    hooks = json.loads(hooks_path.read_text(encoding="utf-8"))
    command = hooks["hooks"]["postToolUse"][-1]["command"]
    project_root = os.path.normpath(str(tmp_path)).replace("\\", "/")
    hooks["hooks"]["postToolUse"][-1]["command"] = command.replace(
        project_root, "${workspaceFolder}"
    )
    hooks_text = json.dumps(hooks, indent=2) + "\n"
    hooks_path.write_text(hooks_text, encoding="utf-8")
    manifest_path = profile / "tausik-capability.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["hooks_sha256"] = hashlib.sha256(hooks_text.encode("utf-8")).hexdigest()
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    assert cursor_preflight_hooks_ready(str(tmp_path)) is False


def test_cursor_capability_attests_session_start_authority(tmp_path: Path):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path), str(profile), venv_python=sys.executable)
    (profile / "scripts" / "hooks" / "session_start.py").unlink()
    assert cursor_preflight_hooks_ready(str(tmp_path)) is False


def test_cursor_capability_rejects_inert_command_even_with_script_substrings(tmp_path: Path):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path), str(profile), venv_python=sys.executable)
    hooks_path = profile / "hooks.json"
    hooks = json.loads(hooks_path.read_text(encoding="utf-8"))
    hooks["hooks"]["preToolUse"][-1]["command"] = (
        "echo cursor_hook.py --event preToolUse --script codex_write_gate.py "
        "--project ${workspaceFolder}"
    )
    hooks_path.write_text(json.dumps(hooks, indent=2), encoding="utf-8")
    assert cursor_preflight_hooks_ready(str(tmp_path)) is False


def test_cursor_session_start_can_mint_host_bound_assertion(tmp_path: Path):
    assertion = assertion_from_session_start(
        {"hook_event_name": "SessionStart", "session_id": "conversation"},
        str(tmp_path),
        trusted_host="cursor",
    )
    assert assertion.host_instance == "cursor"
    assert assertion.thread_id == "conversation"


def test_cursor_prompt_stays_advisory_and_does_not_mint_authority(tmp_path: Path):
    from project_backend import SQLiteBackend
    from service_execution_lease import normalize_project_identity

    backend = SQLiteBackend(str(tmp_path / ".tausik" / "tausik.db"))
    backend.close()
    profile = tmp_path / ".cursor"
    profile.mkdir()
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(tmp_path), str(profile), venv_python=sys.executable)
    adapter = profile / "scripts" / "hooks" / "cursor_hook.py"
    result = subprocess.run(
        [
            sys.executable,
            str(adapter),
            "--event",
            "beforeSubmitPrompt",
            "--script",
            "user_prompt_submit.py",
            "--project",
            str(tmp_path),
        ],
        input=json.dumps(
            {
                "conversation_id": "already-open-thread",
                "generation_id": "turn-1",
                "prompt": "check TAUSIK",
            }
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    check = SQLiteBackend(str(tmp_path / ".tausik" / "tausik.db"))
    try:
        lease = check._execution_lease_current(
            normalize_project_identity(str(tmp_path)), "cursor", "already-open-thread"
        )
        assert lease is None
    finally:
        check.close()


def test_transient_cursor_hook_drift_refuses_without_poisoning_project(tmp_path: Path, monkeypatch):
    from hooks import session_start
    from project_backend import SQLiteBackend

    db_path = tmp_path / ".tausik" / "tausik.db"
    backend = SQLiteBackend(str(db_path))
    backend.close()
    monkeypatch.setattr(session_start, "cursor_preflight_hooks_ready", lambda _project: False)

    notice = session_start._issue_execution_lease(
        str(tmp_path),
        {"hook_event_name": "SessionStart", "session_id": "thread"},
        trusted_host="cursor",
    )

    assert "CAPABILITY_MISMATCH" in notice
    assert "bootstrap/bootstrap.py --ide cursor" in notice
    assert "external one-liner" in notice
    check = SQLiteBackend(str(db_path))
    try:
        assert check._q1("SELECT value FROM meta WHERE key='execution_lease_maintenance'") is None
        state = check._execution_lease_state()
        assert state is None or state["mode"] == "ready"
    finally:
        check.close()


def test_cursor_maintenance_notice_gives_safe_owner_recovery(tmp_path: Path):
    from hooks import session_start

    tausik_dir = tmp_path / ".tausik"
    tausik_dir.mkdir()
    (tausik_dir / "tausik.db").touch()
    (tausik_dir / "execution-lease-maintenance").write_text("audit failed", encoding="utf-8")

    notice = session_start._issue_execution_lease(
        str(tmp_path),
        {"hook_event_name": "SessionStart", "session_id": "thread"},
        trusted_host="cursor",
    )

    assert ".tausik/tausik doctor --reconcile-execution-leases revoke-and-reconcile" in notice
    assert "Existing chats, tasks and files are preserved" in notice


@pytest.mark.parametrize(
    "original",
    [
        b'{"hooks": ',
        b'{"hooks":{"preToolUse":{}}}',
        b'{"hooks":{"preToolUse":["not-an-object"]}}',
    ],
)
def test_cursor_hooks_refuse_malformed_user_config_without_rewrite(tmp_path: Path, original: bytes):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    path = profile / "hooks.json"
    path.write_bytes(original)
    with pytest.raises(RuntimeError, match="refusing to overwrite"):
        generate_cursor_hooks_json(str(tmp_path), str(profile))
    assert path.read_bytes() == original


def test_fresh_multi_host_init_refreshes_every_instruction_file(tmp_path: Path, monkeypatch):
    (tmp_path / ".tausik").mkdir()
    targets = [
        tmp_path / "CLAUDE.md",
        tmp_path / ".cursor" / "rules" / "tausik.mdc",
        tmp_path / "AGENTS.md",
        tmp_path / "QWEN.md",
    ]
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("dynamic", encoding="utf-8")
    calls: list[list[str]] = []

    def record(command, **_kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("subprocess.run", record)
    run_post_bootstrap(SimpleNamespace(init="demo"), str(tmp_path))

    refreshes = [call for call in calls if "update-claudemd" in call]
    assert [Path(call[call.index("--claudemd") + 1]) for call in refreshes] == [
        targets[0],
        targets[1],
        targets[2],
        targets[3],
    ]


def test_existing_project_upgrade_refreshes_rewritten_instruction_state(
    tmp_path: Path, monkeypatch
):
    (tmp_path / ".tausik").mkdir()
    (tmp_path / ".tausik" / "tausik.db").write_bytes(b"database")
    agents = tmp_path / "AGENTS.md"
    agents.write_text("dynamic", encoding="utf-8")
    calls: list[list[str]] = []

    def record(command, **_kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("subprocess.run", record)
    run_post_bootstrap(SimpleNamespace(init=None), str(tmp_path))

    refresh = next(call for call in calls if "update-claudemd" in call)
    assert Path(refresh[refresh.index("--claudemd") + 1]) == agents


@pytest.mark.parametrize("init", ["demo", None])
def test_post_bootstrap_refresh_failure_is_one_controlled_nonzero_contract(
    tmp_path: Path, monkeypatch, capsys, init
):
    (tmp_path / ".tausik").mkdir()
    (tmp_path / ".tausik" / "tausik.db").write_bytes(b"database")
    for name in ("CLAUDE.md", "QWEN.md"):
        (tmp_path / name).write_text("dynamic", encoding="utf-8")
    calls: list[list[str]] = []

    def record(command, **_kwargs):
        calls.append(command)
        failed = any(str(part).endswith("CLAUDE.md") for part in command)
        return SimpleNamespace(
            returncode=1 if failed else 0,
            stdout=b"",
            stderr=b"refresh failed" if failed else b"",
        )

    monkeypatch.setattr("subprocess.run", record)
    with pytest.raises(SystemExit) as stopped:
        run_post_bootstrap(SimpleNamespace(init=init), str(tmp_path))

    output = capsys.readouterr()
    assert stopped.value.code == 1
    assert "REFUSED: post-bootstrap dynamic-state refresh failed" in output.err
    assert "CLAUDE.md" in output.err
    assert "initialized and ready" not in output.out
    assert "Traceback" not in output.err
    assert any(any(str(part).endswith("QWEN.md") for part in call) for call in calls)


@pytest.mark.parametrize("init_literal", ["'demo'", "None"])
def test_post_bootstrap_refresh_refusal_is_visible_to_the_calling_process(
    tmp_path: Path, init_literal: str
):
    (tmp_path / ".tausik").mkdir()
    (tmp_path / ".tausik" / "tausik.db").write_bytes(b"database")
    (tmp_path / "CLAUDE.md").write_text("dynamic", encoding="utf-8")
    program = f"""
import subprocess
import sys
from types import SimpleNamespace
sys.path.insert(0, {str(ROOT / "bootstrap")!r})
from bootstrap_modes import run_post_bootstrap
def record(command, **kwargs):
    failed = any(str(part).endswith('CLAUDE.md') for part in command)
    return SimpleNamespace(
        returncode=1 if failed else 0,
        stdout=b'',
        stderr=b'refresh failed' if failed else b'',
    )
subprocess.run = record
run_post_bootstrap(SimpleNamespace(init={init_literal}), {str(tmp_path)!r})
"""

    result = subprocess.run(
        [sys.executable, "-c", program],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )

    assert result.returncode == 1
    assert "REFUSED: post-bootstrap dynamic-state refresh failed" in result.stderr
    assert "Traceback" not in result.stderr
    assert "initialized and ready" not in result.stdout


def test_cursor_adapter_normalizes_native_tools(monkeypatch):
    monkeypatch.setattr(os, "name", "nt")
    shell = normalize_event({"tool_name": "Shell", "tool_input": {"command": "x"}}, "preToolUse")
    assert shell["tool_name"] == "PowerShell"
    assert normalize_event({"tool_name": "Delete"}, "preToolUse")["tool_name"] == "Write"
    assert (
        normalize_event({"tool_name": "MCP:FileSystem"}, "preToolUse")["tool_name"]
        == "mcp__windows-mcp__FileSystem"
    )
    identity = normalize_event({"conversation_id": "chat", "generation_id": "turn"}, "stop")
    assert identity["session_id"] == "chat" and identity["turn_id"] == "turn"
    null_identity = normalize_event(
        {
            "session_id": None,
            "turn_id": " ",
            "conversation_id": "chat-2",
            "generation_id": "turn-2",
        },
        "beforeSubmitPrompt",
    )
    assert (null_identity["session_id"], null_identity["turn_id"]) == ("chat-2", "turn-2")
    assert (
        normalize_event({"tool_name": "MCP:tausik_task_quick"}, "preToolUse")["tool_name"]
        == "mcp__tausik-project__tausik_task_quick"
    )
    failed = normalize_event(
        {"failure_type": "PERMISSION_DENIED", "error_message": "denied"},
        "postToolUseFailure",
    )
    assert failed["hook_event_name"] == "PostToolUse"
    assert failed["tool_response"] == {
        "is_error": True,
        "error_code": "PERMISSION_DENIED",
        "error": "denied",
    }


def test_cursor_prompt_refusal_is_adapted_to_visible_native_context():
    shared = json.dumps(
        {"hookSpecificOutput": {"additionalContext": "LEASE REFUSED: retry safely"}}
    )
    assert json.loads(adapt_output(shared, "beforeSubmitPrompt", 0)) == {
        "additional_context": "LEASE REFUSED: retry safely"
    }


def test_cursor_write_gate_uses_cursor_bound_lease(monkeypatch, tmp_path: Path):
    observed = {}

    def accept(_event, _project, **kwargs):
        observed.update(kwargs)
        return True, ""

    monkeypatch.setattr("hooks.codex_write_gate.execution_lease_gate.require_live_lease", accept)
    event = {"tool_name": "Write", "tool_input": {"file_path": str(tmp_path / "x")}}
    assert check_event(event, str(tmp_path), trusted_host="cursor") == 0
    assert observed["trusted_host"] == "cursor"


def test_generated_cursor_adapter_executes_read_gate_in_space_path(tmp_path: Path):
    project = tmp_path / "cursor project with spaces"
    profile = project / ".cursor"
    profile.mkdir(parents=True)
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(project), str(profile), venv_python=sys.executable)
    hooks = json.loads((profile / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    managed = next(
        entry
        for entry in hooks["preToolUse"]
        if "codex_write_gate.py" in split_cursor_command(entry["command"])
    )
    command = [
        part.replace("${workspaceFolder}", str(project))
        for part in split_cursor_command(managed["command"])
    ]
    if command[:1] == ["&"]:
        command = command[1:]
    result = subprocess.run(
        command,
        input=json.dumps(
            {
                "conversation_id": "cursor-thread",
                "tool_name": "Read",
                "tool_input": {"file_path": str(project / "README.md")},
            }
        ),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"permission": "allow"}


def test_cursor_hook_command_quotes_external_python_with_spaces_for_host_shell(tmp_path: Path):
    profile = tmp_path / ".cursor"
    profile.mkdir()
    generate_cursor_hooks_json(
        str(tmp_path), str(profile), venv_python="C:/Python With Spaces/python.exe"
    )
    command = json.loads((profile / "hooks.json").read_text(encoding="utf-8"))["hooks"][
        "preToolUse"
    ][-1]["command"]
    parts = split_cursor_command(command)
    if os.name == "nt":
        assert parts[:2] == ["&", "C:/Python With Spaces/python.exe"]
    else:
        assert parts[:2] == ["C:/Python With Spaces/python.exe", "-X"]


@pytest.mark.skipif(os.name != "nt", reason="PowerShell hook contract is Windows-specific")
def test_cursor_hook_command_preserves_powershell_path_metacharacters(tmp_path: Path):
    project = tmp_path / "cursor-project"
    profile = project / ".cursor"
    profile.mkdir(parents=True)
    runner = tmp_path / "100% & O'Brien (x)" / "runner.cmd"
    runner.parent.mkdir()
    runner.write_text("@echo cmd-quoted\n", encoding="utf-8")
    generate_cursor_hooks_json(str(project), str(profile), venv_python=str(runner))
    command = json.loads((profile / "hooks.json").read_text(encoding="utf-8"))["hooks"][
        "preToolUse"
    ][-1]["command"].replace("${workspaceFolder}", str(project))

    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "cmd-quoted" in result.stdout


def test_cursor_adapter_emits_valid_native_responses():
    assert json.loads(adapt_output("", "preToolUse", 0)) == {"permission": "allow"}
    denied = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": "blocked",
        }
    }
    assert json.loads(adapt_output(json.dumps(denied), "preToolUse", 0))["permission"] == "deny"
    post = adapt_output(
        json.dumps({"systemMessage": "attempt_event_id=7", "continue": True}),
        "postToolUse",
        0,
    )
    assert json.loads(post) == {"additional_context": "attempt_event_id=7"}
    failed_post = adapt_output(
        json.dumps({"systemMessage": "attempt_event_id=8", "continue": True}),
        "postToolUseFailure",
        0,
    )
    assert json.loads(failed_post) == {"additional_context": "attempt_event_id=8"}
    stop = adapt_output(json.dumps({"decision": "block", "reason": "continue"}), "stop", 0)
    assert json.loads(stop) == {"followup_message": "continue"}


def test_cursor_pretooluse_timeout_floor_covers_windows_cold_start(tmp_path: Path):
    from bootstrap_generate import _CURSOR_PRETOOLUSE_TIMEOUT_FLOOR_S

    profile = tmp_path / ".cursor"
    profile.mkdir()
    generate_cursor_hooks_json(str(tmp_path), str(profile))
    data = json.loads((profile / "hooks.json").read_text(encoding="utf-8"))
    managed = [
        entry
        for entry in data["hooks"]["preToolUse"]
        if ".cursor/scripts/hooks/cursor_hook.py" in entry["command"]
    ]
    assert managed
    assert all(int(entry["timeout"]) >= _CURSOR_PRETOOLUSE_TIMEOUT_FLOOR_S for entry in managed)


def test_cursor_hook_map_exit_never_returns_bare_exit_1():
    code, body = map_exit("preToolUse", 1, "", "warning only")
    assert code == 0
    assert json.loads(body)["permission"] == "allow"
    code, body = map_exit("preToolUse", 2, "", "BLOCKED: no ticket")
    assert code == 2
    assert json.loads(body)["permission"] == "deny"
    code, body = map_exit("preToolUse", 99, "", "boom")
    assert code == 0
    assert json.loads(body)["permission"] == "allow"


def test_cursor_hook_malformed_stdin_fail_opens(tmp_path: Path):
    hook = ROOT / "scripts" / "hooks" / "cursor_hook.py"
    adapter = tmp_path / "cursor_hook.py"
    adapter.write_text(hook.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "git_push_gate.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(adapter),
            "--event",
            "preToolUse",
            "--script",
            "git_push_gate.py",
            "--project",
            str(tmp_path),
        ],
        input="{not-json",
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert json.loads(result.stdout)["permission"] == "allow"


def test_cursor_hook_shell_child_exit_1_maps_to_allow_process_exit_0(tmp_path: Path):
    """Shell preToolUse must not freeze failClosed when a child exits 1 (Claude warn)."""
    hook = ROOT / "scripts" / "hooks" / "cursor_hook.py"
    adapter = tmp_path / "cursor_hook.py"
    adapter.write_text(hook.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "warn_gate.py").write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(adapter),
            "--event",
            "preToolUse",
            "--script",
            "warn_gate.py",
            "--project",
            str(tmp_path),
        ],
        input=json.dumps(
            {
                "conversation_id": "cursor-shell",
                "tool_name": "Shell",
                "tool_input": {"command": "echo ok"},
            }
        ),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"permission": "allow"}


def test_generated_cursor_adapter_executes_shell_gate_allow(tmp_path: Path):
    """Managed preToolUse command shape allows Shell through cursor_hook (AC-1)."""
    project = tmp_path / "cursor shell project"
    profile = project / ".cursor"
    profile.mkdir(parents=True)
    copy_scripts(str(ROOT), str(profile))
    generate_cursor_hooks_json(str(project), str(profile), venv_python=sys.executable)
    hooks = json.loads((profile / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    managed = next(
        entry
        for entry in hooks["preToolUse"]
        if "bash_firewall.py" in split_cursor_command(entry["command"])
        or "secret_scan.py" in split_cursor_command(entry["command"])
    )
    command = [
        part.replace("${workspaceFolder}", str(project))
        for part in split_cursor_command(managed["command"])
    ]
    if command[:1] == ["&"]:
        command = command[1:]
    result = subprocess.run(
        command,
        input=json.dumps(
            {
                "conversation_id": "cursor-shell-chain",
                "tool_name": "Shell",
                "tool_input": {"command": "echo consumer-unfreeze"},
            }
        ),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"permission": "allow"}


def test_cursor_dynamic_state_resolves_owned_rule(tmp_path: Path, monkeypatch):
    (tmp_path / ".tausik").mkdir()
    (tmp_path / ".tausik" / "config.json").write_text(
        json.dumps({"bootstrap": {"primary_ide": "cursor"}}), encoding="utf-8"
    )
    generate_cursor_rule(str(tmp_path), "demo", ["python"])
    monkeypatch.delenv("CODEX_SANDBOX_DIR", raising=False)
    monkeypatch.delenv("CURSOR_DIR", raising=False)
    assert resolve_claudemd(str(tmp_path)) == str(tmp_path / ".cursor" / "rules" / "tausik.mdc")


def test_runtime_host_env_wins_but_upgrade_preserves_recorded_targets(tmp_path: Path, monkeypatch):
    (tmp_path / ".tausik").mkdir()
    (tmp_path / ".tausik" / "config.json").write_text(
        json.dumps({"bootstrap": {"primary_ide": "codex", "ides": ["codex", "cursor"]}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("CURSOR_DIR", "1")
    monkeypatch.delenv("TAUSIK_IDE", raising=False)
    monkeypatch.delenv("CODEX_SANDBOX_DIR", raising=False)
    assert detect_ide(str(tmp_path)) == "cursor"
    assert resolve_bootstrap_targets(
        None, str(tmp_path), {"primary_ide": "codex", "ides": ["codex", "cursor"]}
    ) == ("codex", ["codex", "cursor"])

"""Doctor reports whether the installed Codex MCP transport can authorize mutations."""

from __future__ import annotations

import json
import hashlib

import pytest

from service_doctor_codex import check_codex_mcp_transport
from hooks.codex_capability import CAPABILITY_VERSION, CODEX_SECURITY_ADAPTERS, serialize_hook_argv


def _install(
    root,
    *,
    env: str,
    capability_version: int = CAPABILITY_VERSION,
    modes=None,
    adapter_state: str = "valid",
    hook_state: str = "valid",
):
    codex = root / ".codex"
    codex.mkdir()
    hooks_dir = codex / "scripts" / "hooks"
    hooks_dir.mkdir(parents=True)
    adapters = {}
    for name in CODEX_SECURITY_ADAPTERS:
        content = f"# {name}\n".encode()
        (hooks_dir / name).write_bytes(content)
        adapters[name] = hashlib.sha256(content).hexdigest()
    if adapter_state == "missing":
        (hooks_dir / "codex_composite_mcp.py").unlink()
    elif adapter_state == "drifted":
        (hooks_dir / "codex_composite_mcp.py").write_text("# drift\n", encoding="utf-8")
    elif adapter_state == "malformed":
        adapters = "invalid"
    (codex / "config.toml").write_text(
        "[mcp_servers.tausik-project]\n"
        'command = "python"\n'
        "[mcp_servers.tausik-project.env]\n"
        f"{env}\n",
        encoding="utf-8",
    )
    (codex / "tausik-capability.json").write_text(
        json.dumps(
            {
                "capability_version": capability_version,
                "mcp_transport_modes": modes or ["direct", "functions.exec"],
                "python_executable": "python",
                "adapters": adapters,
            }
        ),
        encoding="utf-8",
    )
    write_event, post_event = "PreToolUse", "PostToolUse"
    write_matcher = post_matcher = ""
    write_type = post_type = "command"
    write_script = hooks_dir / "codex_write_gate.py"
    post_script = hooks_dir / "memory_preflight_posttool.py"
    hook_project = root
    if hook_state == "swapped_events":
        write_event, post_event = post_event, write_event
    elif hook_state == "wrong_matcher":
        write_matcher = "functions.exec"
    elif hook_state == "wrong_type":
        write_type = "prompt"
    elif hook_state == "decoy_substring":
        write_script = hooks_dir / "prefix-codex_write_gate.py-decoy"
    elif hook_state == "wrong_project":
        hook_project = root / "other"
    elif hook_state == "wrong_path":
        write_script = root / "elsewhere" / "codex_write_gate.py"
    elif hook_state == "duplicate_project":
        hook_project = str(root) + '" --project "' + str(root / "other")
    python = "python-evil.exe" if hook_state == "wrong_python" else "python"
    trailing = ["--unknown"] if hook_state == "trailing_argument" else []
    document = {"hooks": {"PreToolUse": [], "PostToolUse": [], "UserPromptSubmit": [], "Stop": []}}
    document["hooks"][write_event].append(
        {
            "matcher": write_matcher,
            "hooks": [
                {
                    "type": write_type,
                    "command": serialize_hook_argv(
                        [
                            python,
                            "-X",
                            "utf8",
                            str(write_script),
                            "--project",
                            str(hook_project),
                            *trailing,
                        ]
                    ),
                }
            ],
        }
    )
    document["hooks"][post_event].append(
        {
            "matcher": post_matcher,
            "hooks": [
                {
                    "type": post_type,
                    "command": serialize_hook_argv(
                        ["python", "-X", "utf8", str(post_script), "--project", str(root)]
                    ),
                }
            ],
        }
    )
    for event, name in (
        ("SessionStart", "session_start.py"),
        ("UserPromptSubmit", "user_prompt_submit.py"),
        ("Stop", "can_stop_gate.py"),
    ):
        trusted_suffix = (
            ["--project", str(root)]
            if hook_state == "trusted_hook_wrong_suffix"
            else ["--trusted-host", "codex"]
        )
        document["hooks"].setdefault(event, []).append(
            {
                "matcher": "",
                "hooks": [
                    {
                        "type": "command",
                        "command": serialize_hook_argv(
                            [
                                "python",
                                "-X",
                                "utf8",
                                str(hooks_dir / name),
                                *trusted_suffix,
                            ]
                        ),
                    }
                ],
            }
        )
    (codex / "hooks.json").write_text(
        json.dumps(document),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "config", [None, "", "mcp_servers = {}", '[mcp_servers.other]\ncommand = "python"\n']
)
def test_doctor_is_silent_when_codex_mcp_is_not_installed(tmp_path, config):
    if config is not None:
        codex = tmp_path / ".codex"
        codex.mkdir()
        (codex / "config.toml").write_text(config, encoding="utf-8")
    assert check_codex_mcp_transport(str(tmp_path)) == []


@pytest.mark.parametrize("container", ["mcp_servers", "mcp_servers.tausik-project"])
@pytest.mark.parametrize("value", ["[]", '"invalid"', "42", "true"])
def test_doctor_diagnoses_invalid_mcp_configuration_containers(tmp_path, container, value):
    codex = tmp_path / ".codex"
    codex.mkdir()
    (codex / "config.toml").write_text(f"{container} = {value}\n", encoding="utf-8")
    rows = check_codex_mcp_transport(str(tmp_path))
    assert [row[0] for row in rows] == ["fail"]
    assert "config.toml" in rows[0][2] and container in rows[0][2]


@pytest.mark.parametrize("config", [b"# \xff\n", "[mcp_servers]\n".encode("utf-16")])
def test_doctor_reports_non_utf8_codex_configuration(tmp_path, config):
    codex = tmp_path / ".codex"
    codex.mkdir()
    (codex / "config.toml").write_bytes(config)
    rows = check_codex_mcp_transport(str(tmp_path))
    assert [row[0] for row in rows] == ["fail"]
    assert "config.toml is unreadable" in rows[0][2]


def test_doctor_accepts_attested_direct_and_composite_transport(tmp_path):
    _install(tmp_path, env='TAUSIK_ENFORCE_EXECUTION_LEASE = "1"')
    rows = check_codex_mcp_transport(str(tmp_path))
    assert [row[0] for row in rows] == ["ok", "warn"]
    assert "static" in rows[0][2]
    assert "not verified" in rows[1][2]
    assert "tausik_session_open" in rows[1][2]


def test_doctor_fails_on_bootstrap_capability_error(tmp_path):
    _install(
        tmp_path,
        env='TAUSIK_MCP_CAPABILITY_ERROR = "CAPABILITY_MISMATCH: rerun bootstrap"',
    )
    rows = check_codex_mcp_transport(str(tmp_path))
    assert [row[0] for row in rows] == ["fail"]
    assert "bootstrap" in rows[0][2]


def test_doctor_fails_on_stale_composite_manifest(tmp_path):
    _install(
        tmp_path,
        env='TAUSIK_ENFORCE_EXECUTION_LEASE = "1"',
        capability_version=2,
        modes=["direct"],
    )
    assert [row[0] for row in check_codex_mcp_transport(str(tmp_path))] == ["fail"]


@pytest.mark.parametrize("adapter_state", ["missing", "drifted", "malformed"])
def test_doctor_fails_when_an_attested_adapter_is_not_exact(tmp_path, adapter_state):
    _install(
        tmp_path,
        env='TAUSIK_ENFORCE_EXECUTION_LEASE = "1"',
        adapter_state=adapter_state,
    )
    rows = check_codex_mcp_transport(str(tmp_path))
    assert [row[0] for row in rows] == ["fail"]
    assert "CAPABILITY_MISMATCH" in rows[0][2]


def test_doctor_fails_when_hook_registration_is_missing(tmp_path):
    _install(tmp_path, env='TAUSIK_ENFORCE_EXECUTION_LEASE = "1"')
    (tmp_path / ".codex" / "hooks.json").write_text('{"hooks": {}}', encoding="utf-8")
    rows = check_codex_mcp_transport(str(tmp_path))
    assert [row[0] for row in rows] == ["fail"]
    assert "hook registrations" in rows[0][2]


@pytest.mark.parametrize("startup", ["missing", "wrong_host", "project_only"])
def test_doctor_rejects_installation_without_trusted_session_start(tmp_path, startup):
    _install(tmp_path, env='TAUSIK_ENFORCE_EXECUTION_LEASE = "1"')
    path = tmp_path / ".codex" / "hooks.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    if startup == "missing":
        document["hooks"].pop("SessionStart")
    else:
        suffix = (
            ["--trusted-host", "cursor"]
            if startup == "wrong_host"
            else ["--project", str(tmp_path)]
        )
        document["hooks"]["SessionStart"][0]["hooks"][0]["command"] = serialize_hook_argv(
            [
                "python",
                "-X",
                "utf8",
                str(tmp_path / ".codex/scripts/hooks/session_start.py"),
                *suffix,
            ]
        )
    path.write_text(json.dumps(document), encoding="utf-8")
    rows = check_codex_mcp_transport(str(tmp_path))
    assert rows[0][0] == "fail"
    assert "SessionStart" in rows[0][2]


@pytest.mark.parametrize(
    "hook_state",
    [
        "swapped_events",
        "wrong_matcher",
        "wrong_type",
        "decoy_substring",
        "wrong_project",
        "wrong_path",
        "duplicate_project",
        "trailing_argument",
        "wrong_python",
        "trusted_hook_wrong_suffix",
    ],
)
def test_doctor_fails_when_hook_registration_is_not_exact(tmp_path, hook_state):
    _install(
        tmp_path,
        env='TAUSIK_ENFORCE_EXECUTION_LEASE = "1"',
        hook_state=hook_state,
    )
    rows = check_codex_mcp_transport(str(tmp_path))
    assert [row[0] for row in rows] == ["fail"]
    assert "hook registrations" in rows[0][2]

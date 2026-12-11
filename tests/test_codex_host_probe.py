"""Native trust and static installation are independent observations."""

import json
from pathlib import Path
import sys

import pytest

from codex_host_probe import reviewed_edits, summarize_hooks

sys.path.insert(0, str(Path(__file__).parents[1] / "bootstrap"))
from bootstrap_codex import build_codex_hooks, generate_codex_hooks
from hooks.codex_capability import CODEX_SECURITY_ADAPTERS

CROSSCUTTING_SCOPE = ["scripts/codex_host_probe.py", "bootstrap/bootstrap_codex.py"]


def native_fixture(root):
    (root / "bootstrap").mkdir()
    (root / "bootstrap/bootstrap_codex.py").write_text("# reviewed fixture library\n")
    profile = root / ".codex"
    runtime = (
        root / ".tausik/venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    )
    runtime.parent.mkdir(parents=True)
    runtime.write_bytes(b"fixture runtime")
    generated = build_codex_hooks(str(profile), str(runtime))
    native = []
    source = str(profile / "hooks.json")
    for name in CODEX_SECURITY_ADAPTERS:
        for directory in (root / "scripts/hooks", profile / "scripts/hooks"):
            directory.mkdir(parents=True, exist_ok=True)
            (directory / name).write_text(f"# reviewed {name}\n")
    for entries in generated.values():
        for entry in entries:
            for hook in entry["hooks"]:
                name = hook["command"].tausik_script
                for directory in (root / "scripts/hooks", profile / "scripts/hooks"):
                    directory.mkdir(parents=True, exist_ok=True)
                    (directory / name).write_text(f"# reviewed {name}\n")
                native.append(
                    {
                        "source": "project",
                        "sourcePath": source,
                        "command": str(hook["command"]),
                        "key": f"{source}:{len(native)}",
                        "currentHash": f"hash-{len(native)}",
                        "trustStatus": "untrusted",
                    }
                )
    generate_codex_hooks(str(root), str(profile), str(runtime))
    return {"data": [{"hooks": native}]}


@pytest.mark.parametrize(
    "states,expected",
    [
        ([], "mcp_mutations_unavailable"),
        (["untrusted"], "mcp_mutations_unavailable"),
        (["trusted", "untrusted"], "mcp_mutations_unavailable"),
        (["trusted"], "hooks_trusted_live_identity_unverified"),
    ],
)
def test_native_trust_is_required_but_does_not_certify_live_identity(tmp_path, states, expected):
    response = {
        "data": [
            {
                "hooks": [
                    {
                        "source": "project",
                        "sourcePath": str(tmp_path / ".codex/hooks.json"),
                        "trustStatus": state,
                    }
                    for state in states
                ]
            }
        ]
    }
    result = summarize_hooks(response, str(tmp_path))
    assert result["status"] == expected
    assert result["live_identity_verified"] is False
    assert result["trusted_hooks"] == states.count("trusted")


@pytest.mark.parametrize(
    "response",
    [
        None,
        {"data": [{}]},
        {"data": [{"errors": ["bad"]}]},
        {"data": [{"hooks": [False]}]},
        {"data": [{"hooks": [{"source": "project"}]}]},
    ],
)
def test_malformed_native_inventory_cannot_advertise_readiness(tmp_path, response):
    with pytest.raises(ValueError):
        summarize_hooks(response, str(tmp_path))


def test_other_project_hook_inventory_is_rejected(tmp_path):
    response = {
        "data": [
            {
                "hooks": [
                    {
                        "source": "project",
                        "sourcePath": str(tmp_path / "other/.codex/hooks.json"),
                        "trustStatus": "trusted",
                    }
                ]
            }
        ]
    }
    with pytest.raises(ValueError, match="differs"):
        summarize_hooks(response, str(tmp_path))


@pytest.mark.parametrize(
    "fault",
    [
        None,
        *CODEX_SECURITY_ADAPTERS,
        "codex_observer.py",
        "modified_event",
        "foreign_command",
        "foreign_key",
    ],
)
def test_approval_is_restricted_to_reviewed_source_and_native_identity(tmp_path, fault):
    response = native_fixture(tmp_path)
    hook = response["data"][0]["hooks"][0]
    if fault and fault.endswith(".py"):
        script = tmp_path / ".codex/scripts/hooks" / fault
        script.write_text("# unreviewed drift\n")
    elif fault == "foreign_command":
        hook["command"] = "python -c dangerous"
    elif fault == "modified_event":
        config = tmp_path / ".codex/hooks.json"
        payload = json.loads(config.read_text(encoding="utf-8"))
        payload["hooks"]["SessionStart"] = []
        config.write_text(json.dumps(payload), encoding="utf-8")
    elif fault == "foreign_key":
        hook["key"] = "another-project:hook"
    before = (tmp_path / ".codex/hooks.json").read_bytes()
    if fault:
        with pytest.raises(ValueError):
            reviewed_edits(response, str(tmp_path))
    else:
        edits = reviewed_edits(response, str(tmp_path))
        assert len(edits) == len(response["data"][0]["hooks"])
        assert all(
            edit["keyPath"].startswith("hooks.state.") and edit["keyPath"].endswith(".trusted_hash")
            for edit in edits
        )
    assert (tmp_path / ".codex/hooks.json").read_bytes() == before

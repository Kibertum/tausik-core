"""v14-bootstrap-context-tier: context_tier drives bootstrap body size."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from project_config import resolve_context_tier

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bootstrap"))


def test_resolve_context_tier_defaults():
    assert resolve_context_tier({}) == "minimal"
    assert resolve_context_tier({"context_tier": None}) == "minimal"


def test_resolve_context_tier_accepts_aliases_case():
    assert resolve_context_tier({"context_tier": "MINIMAL"}) == "minimal"


def test_resolve_context_tier_rejects_unknown():
    with pytest.raises(ValueError, match="Invalid context_tier"):
        resolve_context_tier({"context_tier": "xl"})


def test_minimal_body_omits_skills_section():
    from bootstrap_templates import build_full_body

    std = build_full_body("p", ["python"], "agent", ".claude", ide=None, context_tier="standard")
    small = build_full_body("p", ["python"], "agent", ".claude", ide=None, context_tier="minimal")
    assert "## Skills" in std
    assert "## Skills" not in small
    assert "Rule pack size" in small


def test_full_tier_inserts_deep_section():
    from bootstrap_templates import build_full_body

    std = build_full_body("p", [], "agent", ".claude", ide=None, context_tier="standard")
    full = build_full_body("p", [], "agent", ".claude", ide=None, context_tier="full")
    assert "Deep onboarding" not in std
    assert "Deep onboarding" in full


def test_invalid_tier_string_falls_back_in_build_full_body():
    from bootstrap_templates import build_full_body

    std = build_full_body(
        "p",
        [],
        "agent",
        ".claude",
        ide=None,
        context_tier="not-a-real-tier-should-act-like-standard",
    )
    assert "## Skills" in std


@pytest.mark.qg0_substance
@pytest.mark.parametrize("tier", ["minimal", "full"])
@pytest.mark.parametrize("transport", ["mcp", "cli"])
def test_generated_basic_task_recipes_execute_without_help(
    tmp_path, monkeypatch, capsys, tier, transport
):
    import json
    import shlex

    from bootstrap_templates import build_full_body
    from project_backend import SQLiteBackend
    from project_service import ProjectService
    from tausik_utils import ServiceError

    body = build_full_body("example", [], "agent", ".claude", context_tier=tier)
    svc = ProjectService(SQLiteBackend(str(tmp_path / "tasks.db")))
    if transport == "mcp":
        monkeypatch.syspath_prepend(str(REPO / "harness/claude/mcp/project"))
        from handlers import handle_tool

        calls = json.loads(body.split("```json\n", 1)[1].split("\n```", 1)[0])
        recipes = {row["tool"].removeprefix("tausik_task_"): row["arguments"] for row in calls}

        def invoke(action, values):
            arguments = {
                key: values.get(value, value) if isinstance(value, str) else value
                for key, value in recipes[action].items()
            }
            return handle_tool(svc, "tausik_task_" + action, arguments)
    else:
        from project_cli_task_continuity import cmd_task
        from project_parser import build_parser

        words = [
            shlex.split(line, comments=True)
            for line in body.split("```bash\n", 1)[1].split("\n```", 1)[0].splitlines()
        ]
        recipes = {row[2]: row[1:] for row in words if len(row) > 2 and row[1] == "task"}

        def invoke(action, values):
            arguments = [values.get(word, word) for word in recipes[action]]
            cmd_task(svc, build_parser().parse_args(arguments))
            return capsys.readouterr().out

    values = {
        "<slug>": "document-workflow",
        "<title>": "Document the basic workflow",
        "<goal>": "Document one operational task workflow for a new agent",
        "<criteria>": "The task starts with its goal and records evidence. Negative: missing criteria prevents activation.",
        "<evidence>": "Verified the documented workflow through real task service behavior",
    }
    invoke("add", values)
    inspected = json.loads(invoke("show", values))
    assert inspected["required"]["goal"] == values["<goal>"]
    started = json.loads(invoke("start", values))
    assert started["started"] and started["context"]["required"]["slug"] == values["<slug>"]
    invoke("log", values)
    assert svc.task_show(values["<slug>"])["status"] == "active"
    assert any(row["message"] == values["<evidence>"] for row in svc.task_logs(values["<slug>"]))
    missing = {**values, "<slug>": "missing-criteria", "<criteria>": ""}
    with pytest.raises(ServiceError):
        invoke("add", missing)
    assert [task["slug"] for task in svc.task_list()] == [values["<slug>"]]

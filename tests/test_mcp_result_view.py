import json

import pytest

from mcp_result_view import COMPACT_BYTES, VERBOSE_BYTES, limit_text, project_view


@pytest.fixture(autouse=True)
def standard_config(tmp_path, monkeypatch):
    state = tmp_path / ".tausik"
    state.mkdir()
    (state / "config.json").write_text('{"workflow_profile":"standard"}', encoding="utf-8")
    user = state / "user.json"
    user.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("TAUSIK_USER_CONFIG", str(user))


def test_compact_task_list_keeps_discovery_fields_and_verbose_keeps_all_rows(tmp_path):
    body = "\n".join(f"[planning] task-{i}: Fix widget {i}" for i in range(70))
    result, notice = project_view("tausik_task_list", body, {}, str(tmp_path))
    assert notice is None
    assert result.splitlines()[:24] == body.splitlines()[:24]
    assert "task-24:" not in result and "verbose=true" in result
    assert project_view("tausik_task_list", body, {"verbose": True}, str(tmp_path)) == (body, None)


def test_json_result_budget_preserves_rows_and_has_separate_notice(tmp_path):
    rows = [
        {
            "slug": f"role-{i}",
            "name": f"Role {i}",
            "status": "active",
            "description": "Detailed context. " * 80,
        }
        for i in range(80)
    ]
    body = json.dumps(rows, indent=2)
    result, notice = project_view("tausik_role_list", body, {}, str(tmp_path))
    assert json.loads(result) == [
        {k: row[k] for k in ("slug", "name", "status")} for row in rows[:24]
    ]
    assert notice and "verbose=true" in notice
    assert len((result + notice).encode()) <= COMPACT_BYTES

    result, notice = project_view("tausik_role_list", body, {"verbose": True}, str(tmp_path))
    returned = json.loads(result)
    assert returned == rows[: len(returned)] and len(returned) < len(rows)
    assert notice and len((result + notice).encode()) <= VERBOSE_BYTES


@pytest.mark.parametrize("kind", ["task_show", "task_start"])
def test_brief_task_view_keeps_requirements_and_canonical_reply_is_available(kind, tmp_path):
    package = {
        "fingerprint": "stable",
        "required": {
            "slug": "one",
            "goal": "Fix widget bounds",
            "acceptance_criteria": "Reject invalid values",
            "status": "active",
            "scope_exclude": ["fixtures/**"],
            "relevant_files": ["widget.py"],
            "plan": [{"id": 1, "step": "Find the guard", "done": False}],
        },
        "relevant_memory": [
            {
                "type": "dead_end",
                "id": 2,
                "title": "Avoid truncating the count",
                "content": "history",
            },
            {"type": "dead_end", "id": 1, "title": "Old approach"},
        ],
    }
    original = (
        {"ok": True, "start": "Initial code context", "context": package}
        if kind == "task_start"
        else package
    )
    args = {"package": True} if kind == "task_start" else {"mode": "package"}
    body = json.dumps(original)
    reply, _notice = project_view(f"tausik_{kind}", body, args, str(tmp_path))
    view = json.loads(reply)
    if kind == "task_start":
        assert view["ok"] and view["start"] == original["start"]
        view = view["context"]
    assert view["projection"] == "brief"
    assert view["required"]["acceptance_criteria"] == "Reject invalid values"
    assert view["required"]["scope_exclude"] == ["fixtures/**"]
    assert view["required"]["current_step"]["id"] == 1
    assert view["dead_end"]["id"] == 2
    assert "fingerprint" not in view and "relevant_memory" not in view
    assert project_view(f"tausik_{kind}", body, {**args, "verbose": True}, str(tmp_path)) == (
        body,
        None,
    )


@pytest.mark.parametrize(
    "config",
    [
        {"workflow_profile": "strict"},
        {"workflow_profile": "standard", "review": {"external_agents": True}},
        {"mcp": {"compact_tool_results": False}},
    ],
)
def test_controlled_and_legacy_workflows_stay_byte_identical(config, tmp_path):
    state = tmp_path / ".tausik"
    (state / "config.json").write_text(json.dumps(config), encoding="utf-8")
    body = "[active] one: Fix widget\n" * 800
    assert project_view("tausik_task_list", body, {}, str(tmp_path)) == (body, None)


def test_long_unicode_text_respects_budget_and_preserves_a_valid_prefix():
    body = ("widget " + chr(0x1F680)) * 1500
    capped = limit_text(body, COMPACT_BYTES)
    assert len(capped.encode()) <= COMPACT_BYTES
    assert capped.startswith("widget " + chr(0x1F680)) and "verbose=true" in capped


def test_rag_default_returns_matching_ranges_with_a_short_preview(tmp_path, monkeypatch):
    from pathlib import Path

    rag = Path(__file__).resolve().parents[1] / "harness" / "claude" / "mcp" / "codebase-rag"
    monkeypatch.syspath_prepend(str(rag))
    from rag_handlers import call_tool_sync
    from rag_store import RAGStore

    index = tmp_path / ".tausik" / "rag" / "rag.db"
    index.parent.mkdir()
    store = RAGStore(str(index))
    try:
        store.upsert_file(
            "widget.py",
            [
                {
                    "content": "def clamp_widget():\n    marker = 0\n    return marker\n    LONG_TAIL = 100",
                    "start_line": 14,
                    "end_line": 17,
                    "language": "python",
                    "chunk_index": 0,
                    "chunk_type": "code",
                }
            ],
        )
    finally:
        store.close()

    compact = call_tool_sync("search_code", {"query": "clamp_widget"}, str(tmp_path))
    full = call_tool_sync("search_code", {"query": "clamp_widget", "verbose": True}, str(tmp_path))
    assert "widget.py:14-17" in compact and "FTS rank" in compact
    assert "Read the listed line ranges" in compact
    assert "LONG_TAIL" not in compact and "LONG_TAIL" in full

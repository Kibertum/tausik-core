"""Test memory_block: compact re-injection of decisions + conventions + dead ends.

This is the anti-drift mechanism: every /start and /checkpoint re-injects project
memory so the agent doesn't forget prior architectural choices.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))


def _fresh_service(tmp_path, monkeypatch):
    """Create a ProjectService pointing at an isolated DB inside tmp_path."""
    monkeypatch.setenv("TAUSIK_DIR", str(tmp_path / ".tausik"))
    (tmp_path / ".tausik").mkdir()
    from project_backend import SQLiteBackend
    from project_service import ProjectService

    db_path = str(tmp_path / ".tausik" / "tausik.db")
    be = SQLiteBackend(db_path)
    svc = ProjectService(be)
    return svc


class TestMemoryBlockContent:
    def test_empty_db_returns_empty_string(self, tmp_path, monkeypatch):
        svc = _fresh_service(tmp_path, monkeypatch)
        assert svc.memory_block() == ""

    def test_includes_decisions_conventions_deadends(self, tmp_path, monkeypatch):
        svc = _fresh_service(tmp_path, monkeypatch)
        svc.epic_add("e", "E")  # a dead end names a REAL task since 1.10
        svc.story_add("e", "s", "S")
        svc.task_add("s", "t1", "T", role="developer", goal="g")
        svc.decide("Use SQLite, not Postgres, for local storage")
        svc.memory_add("convention", "kebab-case slugs", "All task slugs must be kebab-case.")
        svc.dead_end(
            "Tried mypy with strict-optional",
            "Too many false positives in legacy code",
            task_slug="t1",
        )

        block = svc.memory_block()
        assert "## TAUSIK Memory Block" in block
        assert "Recent decisions" in block
        assert "SQLite" in block
        assert "Conventions" in block
        assert "kebab-case slugs" in block
        assert "Recent dead ends" in block
        assert "Tried mypy" in block

    def test_respects_max_lines_truncation(self, tmp_path, monkeypatch):
        svc = _fresh_service(tmp_path, monkeypatch)
        for i in range(60):
            svc.memory_add("convention", f"convention #{i}", f"Text for convention {i}")

        block = svc.memory_block(max_decisions=0, max_conventions=60, max_deadends=0, max_lines=20)
        lines = block.splitlines()
        assert len(lines) <= 21  # max_lines + optional truncation marker
        assert "truncated" in block

    def test_only_decisions(self, tmp_path, monkeypatch):
        svc = _fresh_service(tmp_path, monkeypatch)
        svc.decide("We will ship on Monday")
        block = svc.memory_block()
        assert "Recent decisions" in block
        assert "Conventions" not in block
        assert "Recent dead ends" not in block

    def test_long_title_is_trimmed(self, tmp_path, monkeypatch):
        svc = _fresh_service(tmp_path, monkeypatch)
        svc.memory_add("convention", "C" * 200, "body")
        block = svc.memory_block()
        for line in block.splitlines():
            if line.startswith("- #"):
                assert len(line) <= 120  # 80 char title + prefix

    def test_memory_policy_rule_at_top_of_block(self, tmp_path, monkeypatch):
        """Non-empty block must surface the memory policy rule before any sections."""
        svc = _fresh_service(tmp_path, monkeypatch)
        svc.decide("something")
        block = svc.memory_block()
        lines = [line for line in block.splitlines() if line.strip()]
        assert lines[0] == "## TAUSIK Memory Block"
        rule_line = lines[1]
        assert "⚠" in rule_line
        assert "confirm: cross-project" in rule_line
        assert "tausik memory add" in rule_line

    def test_policy_rule_ordering_before_decisions(self, tmp_path, monkeypatch):
        """NEGATIVE: if the rule ever drifts below 'Recent decisions', this fails."""
        svc = _fresh_service(tmp_path, monkeypatch)
        svc.decide("first decision")
        block = svc.memory_block()
        rule_idx = block.find("⚠")
        decisions_idx = block.find("Recent decisions")
        assert rule_idx != -1
        assert decisions_idx != -1
        assert rule_idx < decisions_idx


class TestMemoryBlockCli:
    def test_cli_memory_block_outputs(self, tmp_path, monkeypatch):
        """The `tausik memory block` CLI sub-command must print the block to stdout."""
        # Use a pre-populated service then invoke the CLI against the same DB
        svc = _fresh_service(tmp_path, monkeypatch)
        svc.decide("TestCli decision")
        svc.memory_add("convention", "test-convention", "body")

        # The CLI uses a different import path; easier to test the handler directly
        from project_cli_knowledge import cmd_memory

        class Args:
            memory_cmd = "block"
            max_decisions = 5
            max_conventions = 10
            max_deadends = 5
            max_lines = 50

        import io
        import contextlib

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cmd_memory(svc, Args())
        output = buf.getvalue()
        assert "TestCli decision" in output
        assert "test-convention" in output


class TestMemoryBlockMcp:
    def test_mcp_handler_returns_formatted_string(self, tmp_path, monkeypatch):
        svc = _fresh_service(tmp_path, monkeypatch)
        svc.decide("MCP handler test")

        sys.path.insert(
            0,
            os.path.join(os.path.dirname(__file__), "..", "harness", "claude", "mcp", "project"),
        )
        from handlers_knowledge import _do_memory_block

        result = _do_memory_block(svc, {})
        assert "MCP handler test" in result

    def test_mcp_handler_empty_db(self, tmp_path, monkeypatch):
        svc = _fresh_service(tmp_path, monkeypatch)
        sys.path.insert(
            0,
            os.path.join(os.path.dirname(__file__), "..", "harness", "claude", "mcp", "project"),
        )
        from handlers_knowledge import _do_memory_block

        result = _do_memory_block(svc, {})
        assert "empty" in result.lower()

    def test_mcp_tool_registered(self):
        sys.path.insert(
            0,
            os.path.join(os.path.dirname(__file__), "..", "harness", "claude", "mcp", "project"),
        )
        from tools import TOOLS

        names = {t["name"] for t in TOOLS}
        assert "tausik_memory_block" in names


class TestSessionStartIntegration:
    """SessionStart must not duplicate memory loaded on demand."""

    def test_hook_script_references_memory_block(self):
        """The hook uses compact status and leaves memory to task context."""
        hook_path = os.path.join(
            os.path.dirname(__file__), "..", "scripts", "hooks", "session_start.py"
        )
        source = Path(hook_path).read_text(encoding="utf-8")
        assert '["status", "--compact"]' in source
        assert '["memory", "block"]' not in source


class TestSkillsDocumentation:
    def test_start_skill_mentions_memory_block(self):
        path = os.path.join(
            os.path.dirname(__file__), "..", "harness", "skills", "start", "strict.md"
        )
        content = Path(path).read_text(encoding="utf-8")
        assert "tausik_memory_block" in content

    def test_checkpoint_skill_does_not_call_memory_block(self):
        """v14b-token-tier1 T1.6: memory_block is re-injected on /start ONLY,
        not on /checkpoint. Repeating it on every checkpoint costs ~600 tokens
        without adding new information (the block already lives in context).
        """
        path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "harness",
            "skills",
            "checkpoint",
            "SKILL.md",
        )
        content = Path(path).read_text(encoding="utf-8")
        # The skill may still mention memory_block in an explanatory note
        # ("intentionally NOT re-injected"). What we forbid is using it as
        # a runtime tool call in the algorithm. Pin the contract via
        # absence of the bullet-list "MCP tool" pattern.
        forbidden = "`tausik_memory_block` MCP tool"
        assert forbidden not in content, (
            "/checkpoint must not invoke tausik_memory_block at runtime "
            "(T1.6). Remove the line from the algorithm; an explanatory "
            "note is fine."
        )

"""Bootstrap skills coverage smoke-test.

Catches the v1.3 regression where 9 of 15 built-in skills (review, brain,
commit, debug, interview, markitdown, ship, skill-test, test) were silently
omitted from .claude/skills/ because copy_skills() iterated only the
config-driven allowlist, ignoring filesystem source-of-truth.

Run: pytest tests/test_bootstrap_skills_coverage.py -v
"""

from __future__ import annotations


import os
import shutil
import subprocess
import sys

import pytest

# v14b-pytest-fast-lane: every test here spawns the bootstrap process — ~36-86s each.
pytestmark = pytest.mark.slow

_repo_root = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
_bootstrap = os.path.join(_repo_root, "bootstrap", "bootstrap.py")
_builtin_skills_dir = os.path.join(_repo_root, "harness", "skills")


def _list_builtin_skills() -> list[str]:
    """All directories under harness/skills/ that contain a SKILL.md."""
    out = []
    for name in sorted(os.listdir(_builtin_skills_dir)):
        if name.startswith(".") or name.startswith("_"):
            continue
        d = os.path.join(_builtin_skills_dir, name)
        if os.path.isdir(d) and os.path.isfile(os.path.join(d, "SKILL.md")):
            out.append(name)
    return out


def _run_bootstrap(
    target: str, *extra_args: str, ide: str = "claude"
) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONUTF8": "1"}
    # This suite checks deployed skill coverage, not remote distribution.
    # Reuse real cached payloads for explicit opt-in rather than downloading
    # every provider again for a new temporary project.
    vendor_cache = os.path.join(_repo_root, ".tausik", "vendor")
    if "--include-official" in extra_args and os.path.isdir(vendor_cache):
        shutil.copytree(vendor_cache, os.path.join(target, ".tausik", "vendor"), dirs_exist_ok=True)
    return subprocess.run(
        [sys.executable, _bootstrap, "--project-dir", target, "--ide", ide, *extra_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        env=env,
    )


class TestBootstrapSkillsCoverage:
    def test_the_answer_rules_keep_evidence_outside_the_presentation_rule(self):
        """The boundary outlived the file that used to carry it.

        This asserted a vendored `i-have-adhd` SKILL.md and its MIT LICENSE. That copy is
        gone: its ideas are restated as ours in the block that ships every session, so
        there is no second licence to honour and no upstream to track. What must NOT be
        lost with it is the boundary — brevity is a rule about PRESENTATION and never
        shortens the evidence a later agent parses.
        """
        import sys

        sys.path.insert(0, os.path.join(_repo_root, "bootstrap"))
        from bootstrap_templates import ANSWER_SHAPE

        assert "- BYTE-EXACT:" in ANSWER_SHAPE
        assert "FULL:" in ANSWER_SHAPE
        assert "acceptance-criteria evidence" in ANSWER_SHAPE
        assert not os.path.isdir(os.path.join(_builtin_skills_dir, "i-have-adhd"))

    def test_codex_skills_match_claude_apply_overlay_and_preserve_agents(self, tmp_path):
        """Codex receives the same skills, then its session rebuild applies its delta."""
        project = tmp_path / "all-hosts"

        # Seed both negative and preservation fixtures before Codex's first
        # deployment. The production `--ide all` path creates the Claude and
        # Codex trees in one process, so parity does not need two full runs.
        stale_skill = project / ".codex" / "skills" / "stale"
        stale_skill.mkdir(parents=True)
        agent_dir = project / ".codex" / "agents"
        agent_dir.mkdir(exist_ok=True)
        user_agent = agent_dir / "user-agent.toml"
        user_agent.write_text('name = "user-agent"\n', encoding="utf-8")

        assert _run_bootstrap(str(project), ide="all").returncode == 0

        claude_skills = project / ".claude" / "skills"
        codex_skills = project / ".codex" / "skills"
        assert {path.name for path in claude_skills.iterdir()} == {
            path.name for path in codex_skills.iterdir()
        }
        assert all((path / "SKILL.md").is_file() for path in codex_skills.iterdir())
        assert not stale_skill.exists()
        assert user_agent.is_file()

        sys.path.insert(0, os.path.join(_repo_root, "scripts"))
        from skill_profile_rebuild import rebuild_skills

        rebuilt = rebuild_skills(str(codex_skills), ide="codex", force=True)
        assert not rebuilt["errors"]
        start_text = (codex_skills / "start" / "SKILL.md").read_text(encoding="utf-8")
        assert "Use the `tausik_*` MCP tools as the primary interface." in start_text

    def test_every_builtin_skill_lands_in_claude_skills(self, tmp_path):
        builtin = _list_builtin_skills()
        assert builtin, "harness/skills/ should contain at least one built-in skill"

        result = _run_bootstrap(str(tmp_path))
        assert result.returncode == 0, f"bootstrap failed: {result.stderr}"

        deployed = tmp_path / ".claude" / "skills"
        assert deployed.exists(), ".claude/skills/ not created"
        deployed_names = {p.name for p in deployed.iterdir() if p.is_dir()}

        missing = [s for s in builtin if s not in deployed_names]
        assert not missing, (
            f"Built-in skills not deployed to .claude/skills/: {missing}. "
            f"Built-in source-of-truth in harness/skills/ must always reach the IDE — "
            f"this is the v1.3 regression that hid /review, /brain, /commit, etc."
        )

    def test_deployed_skills_have_skill_md(self, tmp_path):
        result = _run_bootstrap(str(tmp_path))
        assert result.returncode == 0, f"bootstrap failed: {result.stderr}"

        deployed = tmp_path / ".claude" / "skills"
        empty_dirs = [
            p.name for p in deployed.iterdir() if p.is_dir() and not (p / "SKILL.md").is_file()
        ]
        assert not empty_dirs, f"Deployed skills with no SKILL.md: {empty_dirs}"

    def test_critical_skills_present(self, tmp_path):
        """Hard list — the always-on core skills.

        Workflow primitives: start/end/checkpoint (session), plan/task/ship/
        commit (task lifecycle), review/test/debug (quality), explore/
        interview (SENAR primitives), i-have-adhd (response shape). `brain`
        left with the Notion transport (decision #358) and is no longer a
        skill this test can wait for.
        """
        critical = {
            "review",
            "commit",
            "debug",
            "interview",
            "ship",
            "test",
            "start",
            "end",
            "task",
            "plan",
            "checkpoint",
            "explore",
        }
        result = _run_bootstrap(str(tmp_path))
        assert result.returncode == 0, f"bootstrap failed: {result.stderr}"

        deployed = tmp_path / ".claude" / "skills"
        deployed_names = {p.name for p in deployed.iterdir() if p.is_dir()}
        missing = critical - deployed_names
        assert not missing, f"Critical skills missing after bootstrap: {sorted(missing)}"

    def test_external_skills_coexist(self, tmp_path):
        """Built-in deploy must not strip registry/external skills WHEN they
        are explicitly opted in via --include-official (v14b-skill-core-cleanup
        made registry stubs opt-in to cut system-reminder budget by ~−1k/turn).
        """
        if not os.path.isfile(os.path.join(_repo_root, "skills-official", "registry.json")):
            pytest.skip("skills-official/ (a separate, gitignored repo) is not checked out here")
        result = _run_bootstrap(str(tmp_path), "--include-official")
        assert result.returncode == 0, f"bootstrap failed: {result.stderr}"

        deployed = tmp_path / ".claude" / "skills"
        deployed_names = {p.name for p in deployed.iterdir() if p.is_dir()}
        # These come from registry/extension lists, not harness/skills/.
        external_examples = {"docs", "excel", "pdf"}
        present = external_examples & deployed_names
        assert present, (
            "External/registry skills appear to have been stripped — "
            f"expected at least one of {sorted(external_examples)}, got none. "
            f"Built-in force-include must not break external skill resolution."
        )

    def test_default_excludes_official_stubs(self, tmp_path):
        """v14b-skill-core-cleanup negative scenario: without --include-official,
        registry skills (docs/excel/pdf) must NOT appear in the
        deployed set. Only built-in source skills + explicitly installed.
        """
        result = _run_bootstrap(str(tmp_path))
        assert result.returncode == 0, f"bootstrap failed: {result.stderr}"

        deployed = tmp_path / ".claude" / "skills"
        deployed_names = {p.name for p in deployed.iterdir() if p.is_dir()}
        # These come strictly from skills-official/registry.json — should NOT
        # be present without --include-official.
        registry_only = {"docs", "excel", "pdf"}
        leaked = registry_only & deployed_names
        assert not leaked, (
            f"Registry stubs leaked into default deploy: {sorted(leaked)}. "
            "Default since v1.4 must be source-only — opt in via --include-official."
        )

    def test_corrupt_config_does_not_crash(self, tmp_path):
        """Negative: a corrupt .tausik/config.json must not crash bootstrap,
        and the core skills must still deploy (the config is not what gates them)."""
        cfg_dir = tmp_path / ".tausik"
        cfg_dir.mkdir()
        (cfg_dir / "config.json").write_text("{not valid json")
        result = _run_bootstrap(str(tmp_path))
        assert result.returncode == 0, f"bootstrap crashed on corrupt config: {result.stderr}"
        deployed = tmp_path / ".claude" / "skills"
        deployed_names = {p.name for p in deployed.iterdir() if p.is_dir()}
        assert "start" in deployed_names and "plan" in deployed_names, (
            "a corrupt config took the core skills down with it"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

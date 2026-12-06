"""Tests for `scripts/hooks/check_docs.py` (v14-ci-doc-check).

Covers:
  AC-1 — exit 0 when constants are in sync (real repo + drift artificial test).
  AC-2 — developer README documents how to run locally.
  AC-3 (negative) — no pyproject.toml above cwd → SKIP, exit 0; never crashes
    a hook in an external checkout.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PYTHON = REPO / ".tausik" / "venv" / "Scripts" / "python.exe"
if not PYTHON.is_file():
    PYTHON = REPO / ".tausik" / "venv" / "bin" / "python"
HOOK = REPO / "scripts" / "hooks" / "check_docs.py"

# Cross-cutting: runs the doc-check hook, which compares docs/ against constants
# derived from scripts/ — a drift in either tree can flip its verdict.
CROSSCUTTING_SCOPE = ["scripts/", "docs/"]


def _run(
    cwd: Path, env_extra: dict[str, str] | None = None, *, skip_test_count=False
) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    if env_extra:
        env.update(env_extra)
    # Match the child's PYTHONIOENCODING so non-ASCII drift output (em-dashes,
    # arrows) doesn't crash decode on Windows where the parent's locale would
    # otherwise default to cp1252.
    return subprocess.run(
        [str(PYTHON), str(HOOK), *(["--skip-test-count"] if skip_test_count else [])],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


class TestRealRepoSync:
    def test_exit_0_when_in_sync(self):
        # AC-1: live repo's constants.json should match — pre-checked by /start
        # Like CI's generator check, compare declared constants across environments.
        # The generator's strict floor remains the default and has its own regressions.
        r = _run(REPO, skip_test_count=True)
        assert r.returncode == 0, r.stderr


class TestDriftDetected:
    @pytest.mark.parametrize("skip_test_count", [False, True])
    def test_drifted_json_returns_1(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, skip_test_count
    ):
        """Build a tiny TAUSIK-shaped tree with a stale constants.json."""
        # Layout
        (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "9.9.9"\n')
        scripts = tmp_path / "scripts"
        scripts.mkdir()
        # Copy the real generator + helper so the hook can call them.
        # Both encoding= calls are required: the sources contain non-ASCII
        # (em-dashes, arrows) and Path.write_text without encoding defaults
        # to the locale codec on Windows (cp1252) and crashes.
        for name in ("gen_doc_constants.py", "mcp_tool_counts.py"):
            (scripts / name).write_text(
                (REPO / "scripts" / name).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        # Stale constants.json (different version)
        gen_dir = tmp_path / "docs" / "_generated"
        gen_dir.mkdir(parents=True)
        (gen_dir / "constants.json").write_text(
            json.dumps({"tausik_version": "0.0.0", "schema_version": 1}, indent=2)
        )

        r = _run(tmp_path, skip_test_count=skip_test_count)
        assert r.returncode == 1
        assert "drift" in (r.stderr + r.stdout).lower()


class TestNegativeNoPyproject:
    def test_skip_when_no_pyproject_above(self, tmp_path: Path):
        # AC-3 negative: external checkout without pyproject.toml → exit 0 + skip msg
        r = _run(tmp_path)
        assert r.returncode == 0
        assert "skipping" in r.stderr.lower()


class TestDeveloperDocs:
    def test_dev_doc_checks_md_exists_en(self):
        # AC-2: developer-facing README in EN
        path = REPO / "docs" / "en" / "dev-doc-checks.md"
        assert path.is_file()
        text = path.read_text(encoding="utf-8")
        assert "gen_doc_constants.py --check" in text
        assert "scripts/hooks/check_docs.py" in text

    def test_dev_doc_checks_md_exists_ru(self):
        path = REPO / "docs" / "ru" / "dev-doc-checks.md"
        assert path.is_file()
        text = path.read_text(encoding="utf-8")
        assert "gen_doc_constants.py --check" in text


class TestCiWorkflow:
    def test_workflow_step_present(self):
        wf = REPO / ".github" / "workflows" / "tests.yml"
        assert wf.is_file()
        text = wf.read_text(encoding="utf-8")
        assert "Doc-constants drift check" in text
        assert "scripts/gen_doc_constants.py --check" in text


# Whole-tree / doctor-run meta-scanners (1.11.6 lane cut): each test here walks
# the repository or spawns the CLI, so the file costs minutes, not milliseconds
# (measured: senar_self_check 97s, doctor_trust_tier 94s, gen_doc_constants 74s
# on a 20-core box). They still gate every push through the ubuntu test-full
# job and the GitLab full lane; the fast lane does not pay for them twice.
pytestmark = pytest.mark.slow

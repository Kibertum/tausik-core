"""BLE001 (no-silent-errors) enforcement regression — qa-enforce-ble001-blind-except.

Guards that the rule stays enabled and that no unjustified blind `except Exception`
creeps back into the CI-linted tree. A new blind catch must carry
`# noqa: BLE001 — <why>` or be narrowed, or this test (and CI) fails.
"""

from __future__ import annotations

import os
import subprocess
import sys

_REPO = os.path.join(os.path.dirname(__file__), "..")


def test_ble001_enabled_in_config():
    with open(os.path.join(_REPO, "pyproject.toml"), encoding="utf-8") as f:
        cfg = f.read()
    assert "BLE001" in cfg and "extend-select" in cfg


def test_no_unannotated_blind_except_whole_tree():
    # Check the shipped tree. Untracked historical operational scratch is not
    # release input. Batches stay below Windows' command-line length limit.
    inventory = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=_REPO,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        check=True,
    )
    paths = [os.fsdecode(p) for p in inventory.stdout.split(b"\0") if p]
    paths = [p for p in paths if os.path.isfile(os.path.join(_REPO, p))]
    assert paths, "No shipped Python files found"
    for offset in range(0, len(paths), 100):
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "ruff",
                "check",
                "--select",
                "BLE001",
                *paths[offset : offset + 100],
            ],
            cwd=_REPO,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr

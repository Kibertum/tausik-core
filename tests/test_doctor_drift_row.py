"""Doctor's "Bootstrap drift" row, moved out of `project_cli_doctor` when that
file reached the filesize cap to the line (review #207, record #10).

The three answers are the ones doctor always printed; this pins them so the
move is a move and not a rewrite.
"""

from __future__ import annotations

import os
import sys
import builtins
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts"))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from service_doctor_drift import format_scripts_drift_line  # noqa: E402


@pytest.mark.parametrize("content", [b"# \xff\n", "# rules\n".encode("utf-16")])
def test_doctor_continues_after_unreadable_rules_encoding(tmp_path, monkeypatch, capsys, content):
    from project_backend import SQLiteBackend
    from project_service import ProjectService
    from project_cli_doctor import cmd_doctor
    from service_doctor_drift import claudemd_drift_report, check_claudemd_drift

    (tmp_path / "CLAUDE.md").write_bytes(content)
    assert claudemd_drift_report(str(tmp_path)) is None
    assert check_claudemd_drift(str(tmp_path)) is None
    backend = SQLiteBackend(str(tmp_path / ".tausik/tausik.db"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TAUSIK_DIR", str(tmp_path / ".tausik"))
    try:
        with pytest.raises(SystemExit) as result:
            cmd_doctor(ProjectService(backend), SimpleNamespace())
        assert result.value.code == 1  # Other missing deployment prerequisites still fail.
    finally:
        backend.close()
    output = capsys.readouterr().out
    row = next(line for line in output.splitlines() if "CLAUDE.md drift" in line)
    assert "could not compare" in row
    assert "Config knobs" in output  # Later diagnostics ran, rather than a partial report.


def test_doctor_reports_comparison_failure_without_crashing(tmp_path, monkeypatch, capsys):
    from project_backend import SQLiteBackend
    from project_service import ProjectService
    from project_cli_doctor import cmd_doctor

    for folder in ("scripts", ".claude/scripts"):
        target = tmp_path / folder / "a.py"
        target.parent.mkdir(parents=True)
        target.write_text("same\n", encoding="utf-8")
    backend = SQLiteBackend(str(tmp_path / ".tausik/tausik.db"))
    service = ProjectService(backend)
    target = tmp_path / ".claude/scripts/a.py"
    original_open = builtins.open

    def open_file(path, *args, **kwargs):
        if isinstance(path, (str, os.PathLike)) and Path(path) == target:
            raise PermissionError("deployed comparison unavailable")
        return original_open(path, *args, **kwargs)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TAUSIK_DIR", str(tmp_path / ".tausik"))
    monkeypatch.setattr(builtins, "open", open_file)
    try:
        try:
            cmd_doctor(service, SimpleNamespace())
        except SystemExit as exc:
            assert exc.code == 1
    finally:
        backend.close()
    rows = [line for line in capsys.readouterr().out.splitlines() if "Bootstrap drift" in line]
    assert rows and "could not compare" in rows[0]
    assert "match source" not in rows[0]


def test_cannot_compare_is_a_warning_that_says_so():
    is_warn, detail = format_scripts_drift_line(None)
    assert is_warn is True
    assert detail == "could not compare scripts/ vs deployed profiles"


def test_drift_names_the_files_and_the_redeploy_command():
    is_warn, detail = format_scripts_drift_line([".claude/scripts/a.py", ".cursor/scripts/a.py"])
    assert is_warn is True
    assert detail.startswith(
        "2 deployed file(s) differ: .claude/scripts/a.py, .cursor/scripts/a.py"
    )
    assert "python bootstrap/bootstrap.py --ide all" in detail
    assert "more" not in detail


def test_more_than_eight_files_are_counted_not_listed():
    names = [f".claude/scripts/f{i}.py" for i in range(11)]
    is_warn, detail = format_scripts_drift_line(names)
    assert is_warn is True
    assert "11 deployed file(s) differ" in detail
    assert "(+3 more)" in detail
    assert ".claude/scripts/f8.py" not in detail


def test_in_sync_is_the_ok_row():
    assert format_scripts_drift_line([]) == (False, "none — deployed scripts match source")


def test_the_doctor_uses_the_moved_row_and_has_headroom_again():
    path = os.path.join(SCRIPTS, "project_cli_doctor.py")
    with open(path, encoding="utf-8") as fh:
        body = fh.read()
    assert "_format_scripts_drift_line(" in body
    assert "deployed file(s) differ" not in body, "the row text must live in one place"
    assert body.count("\n") <= 490, "the file is back at the cap"

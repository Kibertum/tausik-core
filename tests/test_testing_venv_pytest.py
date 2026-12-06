"""TB-005: configured testing.roots require pytest in .tausik/venv."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from testing_venv_pytest import (
    doctor_venv_pytest_check,
    missing_venv_pytest_refusal,
    pytest_install_command,
    tausik_venv_python,
)

CROSSCUTTING_SCOPE = ["scripts/"]


def test_pytest_import_probe_does_not_consume_callers_stdin(tmp_path):
    (tmp_path / "pytest.py").write_text(
        "import sys\nif sys.stdin.read():\n    raise RuntimeError('inherited input')\n",
        encoding="utf-8",
    )
    scripts = str(Path(__file__).resolve().parents[1] / "scripts")
    driver = (
        "import json,sys;sys.path.insert(0," + repr(scripts) + ");"
        "from testing_venv_pytest import venv_can_import_pytest;"
        "print(json.dumps(venv_can_import_pytest(sys.executable)))"
    )
    run = subprocess.run(
        [sys.executable, "-c", driver],
        cwd=tmp_path,
        input="caller protocol input\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout) is True


@pytest.mark.parametrize("project", ["project with spaces", "O'Neil", "cash$work"])
def test_install_command_preserves_native_interpreter_argument(tmp_path, project):
    python = str(tmp_path / project / ("python.exe" if os.name == "nt" else "python"))
    command = pytest_install_command(python)
    if os.name == "nt":
        script = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseInput($env:TAUSIK_TEST_COMMAND, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'Invalid native command' }
$parts = $ast.EndBlock.Statements[0].PipelineElements[0].CommandElements
$values = @($parts | ForEach-Object {
    if ($_ -is [System.Management.Automation.Language.CommandParameterAst]) { '-' + $_.ParameterName }
    else { $_.SafeGetValue() }
})
ConvertTo-Json -Compress -InputObject $values
"""
        run = subprocess.run(
            [shutil.which("powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", script],
            env={**os.environ, "TAUSIK_TEST_COMMAND": command},
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        assert run.returncode == 0, run.stderr
        arguments = json.loads(run.stdout)
    else:
        arguments = shlex.split(command)
    assert arguments == [python, "-m", "pip", "install", "pytest"]


def _write_roots(tmp_path: Path, roots: list[str]) -> None:
    cfg = tmp_path / ".tausik"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "config.json").write_text(json.dumps({"testing": {"roots": roots}}), encoding="utf-8")


def _fake_venv_python(tmp_path: Path) -> Path:
    if os.name == "nt":
        py = tmp_path / ".tausik" / "venv" / "Scripts" / "python.exe"
    else:
        py = tmp_path / ".tausik" / "venv" / "bin" / "python"
    py.parent.mkdir(parents=True, exist_ok=True)
    py.write_text("", encoding="utf-8")
    return py


@pytest.mark.parametrize("config", [None, {}, {"testing": {}}])
def test_refusal_skips_when_roots_absent(tmp_path: Path, config):
    if config is not None:
        cfg = tmp_path / ".tausik"
        cfg.mkdir()
        (cfg / "config.json").write_text(json.dumps(config), encoding="utf-8")
    assert missing_venv_pytest_refusal(str(tmp_path)) is None
    assert doctor_venv_pytest_check(str(tmp_path)) is None


@pytest.mark.parametrize(
    "section,value",
    [
        (section, value)
        for section in ("root", "testing", "testing.roots")
        for value in (None, [], "invalid", 42, False, [42])
    ]
    + [("syntax", "{"), ("syntax", ""), ("directory", None)],
)
def test_invalid_testing_configuration_is_an_explicit_failure(tmp_path, value, section):
    payload = value
    if section == "testing":
        payload = {"testing": value}
    elif section == "testing.roots":
        if value == []:
            value = {"invalid": "roots"}
        payload = {"testing": {"roots": value}}
    cfg = tmp_path / ".tausik"
    cfg.mkdir()
    if section == "directory":
        (cfg / "config.json").mkdir()
    else:
        raw = value if section == "syntax" else json.dumps(payload)
        (cfg / "config.json").write_text(raw, encoding="utf-8")
    refusal = missing_venv_pytest_refusal(str(tmp_path))
    assert refusal and "config.json" in refusal
    row = doctor_venv_pytest_check(str(tmp_path))
    assert row and row[0] == "fail" and row[2] == refusal


def test_refusal_skips_when_roots_empty(tmp_path: Path):
    _write_roots(tmp_path, [])
    (tmp_path / "tests").mkdir()
    assert missing_venv_pytest_refusal(str(tmp_path)) is None


def test_refusal_when_configured_root_exists_but_venv_lacks_pytest(tmp_path: Path):
    local = tmp_path / "local-tests"
    local.mkdir()
    _write_roots(tmp_path, ["local-tests"])
    py = _fake_venv_python(tmp_path)

    def _runner(argv, **_kw):
        assert argv[0] == str(py)
        return SimpleNamespace(returncode=1)

    message = missing_venv_pytest_refusal(str(tmp_path), runner=_runner)
    assert message is not None
    assert "unrunnable" in message
    assert "pytest" in message
    assert str(py) in message
    assert "-m pip install pytest" in message
    assert "pytest-xdist" in message


def test_ok_when_venv_imports_pytest(tmp_path: Path):
    local = tmp_path / "local-tests"
    local.mkdir()
    _write_roots(tmp_path, ["local-tests"])
    py = _fake_venv_python(tmp_path)

    def _runner(argv, **_kw):
        assert "import pytest" in argv[-1]
        return SimpleNamespace(returncode=0)

    assert missing_venv_pytest_refusal(str(tmp_path), runner=_runner) is None
    row = doctor_venv_pytest_check(str(tmp_path), runner=_runner)
    assert row is not None
    assert row[0] == "ok"
    assert tausik_venv_python(str(tmp_path)) == str(py)


def test_doctor_fails_when_pytest_missing(tmp_path: Path):
    local = tmp_path / "local-tests"
    local.mkdir()
    _write_roots(tmp_path, ["local-tests"])
    _fake_venv_python(tmp_path)

    def _runner(_argv, **_kw):
        return SimpleNamespace(returncode=1)

    row = doctor_venv_pytest_check(str(tmp_path), runner=_runner)
    assert row is not None
    assert row[0] == "fail"
    assert "unrunnable" in row[2]


@pytest.mark.parametrize(
    "returncode,expect_refusal",
    [
        pytest.param(1, True, id="missing-module"),
        pytest.param(0, False, id="present"),
    ],
)
def test_refusal_matrix(tmp_path: Path, returncode: int, expect_refusal: bool):
    local = tmp_path / "local-tests"
    local.mkdir()
    _write_roots(tmp_path, ["local-tests"])
    _fake_venv_python(tmp_path)

    def _runner(_argv, **_kw):
        return SimpleNamespace(returncode=returncode)

    message = missing_venv_pytest_refusal(str(tmp_path), runner=_runner)
    assert (message is not None) is expect_refusal

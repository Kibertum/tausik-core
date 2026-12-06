"""Unit tests for mcp 1.x runtime smoke and remediation copy."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

from mcp_runtime_check import (  # noqa: E402
    MCP_VENV_REMEDIATION,
    classify_mcp_version,
    doctor_venv_mcp_status,
    parse_mcp_major,
    requirements_expect_mcp,
    verify_mcp_runtime,
)


def test_doctor_finds_consumer_venv_without_bootstrap(tmp_path, monkeypatch):
    """Consumer projects deploy scripts without a sibling bootstrap directory."""
    import os
    import mcp_runtime_check
    import skill_deps

    venv = tmp_path / ".tausik" / "venv"
    executable = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")
    executable.parent.mkdir(parents=True)
    executable.touch()
    monkeypatch.setattr(skill_deps, "__file__", str(tmp_path / "scripts/skill_deps.py"))
    monkeypatch.setattr("tausik_utils.library_source", lambda *_: None)

    def smoke(python_exe):
        assert Path(python_exe) == executable
        return True, "mcp 1.30.0"

    monkeypatch.setattr(mcp_runtime_check, "verify_mcp_runtime", smoke)
    severity, _, detail = doctor_venv_mcp_status(str(tmp_path))
    assert severity == "ok", detail


@pytest.mark.parametrize(
    "version,ok",
    [
        ("1.30.0", True),
        ("1.0.0", True),
        ("1.27.0", True),
        ("2.0.0", False),
        ("2.3.0", False),
        ("0.9.0", False),
        ("", False),
        ("not-a-version", False),
    ],
)
def test_classify_mcp_version_bounds(version, ok):
    """mcp major must stay in [1, 2) for Server.list_tools compatibility."""
    assert classify_mcp_version(version)[0] is ok
    if ok:
        assert parse_mcp_major(version) == 1
    elif version and version[0].isdigit():
        assert parse_mcp_major(version) in {0, 2}


def test_requirements_expect_mcp_reads_declared_line_only(tmp_path):
    """Comment text mentioning mcp must not trigger the post-install smoke."""
    declared = tmp_path / "with.txt"
    declared.write_text("httpx>=0.27\nmcp>=1.0.0,<2.0.0\n", encoding="utf-8")
    commented = tmp_path / "comment.txt"
    commented.write_text("# mcp is needed\nhttpx>=0.27\n", encoding="utf-8")
    assert requirements_expect_mcp(declared) is True
    assert requirements_expect_mcp(commented) is False
    assert requirements_expect_mcp(tmp_path / "missing.txt") is False


@pytest.mark.parametrize("content", [b"# \xff\n", "mcp>=1,<2\n".encode("utf-16")])
def test_requirements_inspection_handles_unreadable_encoding(tmp_path, content):
    requirements = tmp_path / "requirements.txt"
    requirements.write_bytes(content)
    assert requirements_expect_mcp(requirements) is True


def test_remediation_never_steers_to_host_credential_ui():
    """Cursor maps vague install hints to credential prompts — keep those words out."""
    lowered = MCP_VENV_REMEDIATION.lower()
    banned = ("authenticate", "oauth", "mcp_auth", "credential")
    present = [word for word in banned if word in lowered]
    assert present == [], f"remediation steers to host auth UI via {present}"
    assert "mcp>=1.0.0,<2.0.0" in MCP_VENV_REMEDIATION
    assert "bootstrap/bootstrap.py" in MCP_VENV_REMEDIATION
    assert "Reload Window" in MCP_VENV_REMEDIATION


def test_verify_mcp_runtime_against_missing_and_live_venv():
    """Missing interpreter fails closed; live project venv must be mcp 1.x."""
    missing_ok, missing_detail = verify_mcp_runtime(str(Path("/no/such/python-tausik-test")))
    assert missing_ok is False
    assert "not found" in missing_detail

    if sys.platform == "win32":
        py = _ROOT / ".tausik" / "venv" / "Scripts" / "python.exe"
    else:
        py = _ROOT / ".tausik" / "venv" / "bin" / "python"
    if not py.is_file():
        pytest.skip("project venv missing")
    ok, detail = verify_mcp_runtime(str(py))
    assert ok is True, detail
    assert detail.startswith("mcp 1.")
    assert "list_tools" not in detail


def _response_wrapper(path, response):
    """A real executable that ignores probe arguments and returns a chosen response."""
    import io
    import os
    import zipfile

    path.parent.mkdir(parents=True, exist_ok=True)
    code = f"import sys\nsys.stdout.write({response!r})\n"
    if os.name == "nt":
        from pip._vendor.distlib.scripts import ScriptMaker

        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("__main__.py", code)
        path.write_bytes(
            ScriptMaker(None, None)._get_launcher("t")
            + f'#!"{sys.executable}"\n'.encode()
            + stream.getvalue()
        )
    else:
        path.write_text(f"#!{sys.executable}\n" + code)
        path.chmod(0o755)


@pytest.mark.parametrize("response,expected", [("", False), (" \n\t", False), ("1.27.0\n", True)])
def test_real_probe_response_and_doctor_failure_boundary(tmp_path, response, expected):
    import os

    wrapper = (
        tmp_path / ".tausik/venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")
    )
    _response_wrapper(wrapper, response)
    ok, detail = verify_mcp_runtime(str(wrapper))
    assert ok is expected, detail
    severity, _, doctor_detail = doctor_venv_mcp_status(str(tmp_path))
    assert severity == ("ok" if expected else "fail"), doctor_detail
    if not expected:
        assert "bootstrap/bootstrap.py" in doctor_detail


def test_doctor_continues_diagnostics_after_empty_successful_probe(tmp_path, monkeypatch):
    import os
    from project_backend import SQLiteBackend
    from project_service import ProjectService
    from project_parser import build_parser
    import project_cli_doctor

    monkeypatch.chdir(tmp_path)
    wrapper = (
        tmp_path / ".tausik/venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")
    )
    _response_wrapper(wrapper, "")
    reached = []

    def later_diagnostics(*args):
        reached.append(True)
        return 0, 0

    monkeypatch.setattr(project_cli_doctor, "run_optional_checks", later_diagnostics)
    svc = ProjectService(SQLiteBackend(str(tmp_path / ".tausik/tausik.db")))
    try:
        with pytest.raises(SystemExit) as result:
            project_cli_doctor.cmd_doctor(svc, build_parser().parse_args(["doctor"]))
        assert result.value.code == 1
        assert reached == [True]
    finally:
        svc.be.close()


def test_bootstrap_hard_fail_wiring_and_smoke_gate(tmp_path, monkeypatch):
    """provision_venv_with_mcp must exit 1; install_requirements must not greenwash mcp2."""
    source = (_ROOT / "bootstrap" / "bootstrap.py").read_text(encoding="utf-8")
    assert "provision_venv_with_mcp" in source
    assert "WARNING: dependency installation failed" not in source

    monkeypatch.syspath_prepend(str(_ROOT / "bootstrap"))
    import bootstrap_venv

    lib_dir = tmp_path / "lib"
    scripts = lib_dir / "scripts"
    scripts.mkdir(parents=True)
    (lib_dir / "requirements.txt").write_text("mcp>=1.0.0,<2.0.0\n", encoding="utf-8")
    (scripts / "mcp_runtime_check.py").write_text(
        "MCP_VENV_REMEDIATION = 'fix-venv-no-auth-words'\n"
        "def requirements_expect_mcp(path): return True\n"
        "def verify_mcp_runtime(python_exe, timeout=30.0): return False, 'mcp major 2'\n"
        "def venv_scripts_look_broken(tausik_dir): return False\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(bootstrap_venv, "get_venv_python", lambda _t: str(tmp_path / "py.exe"))

    class _PipOk:
        returncode = 0
        stderr = ""

    monkeypatch.setattr(bootstrap_venv.subprocess, "run", lambda *_a, **_k: _PipOk())
    monkeypatch.delitem(sys.modules, "mcp_runtime_check", raising=False)
    assert bootstrap_venv.install_requirements(str(tmp_path), str(lib_dir)) is False

    monkeypatch.setattr(bootstrap_venv, "ensure_venv", lambda _t: str(tmp_path / "fake-python"))
    monkeypatch.setattr(bootstrap_venv, "install_requirements", lambda *_a, **_k: False)
    monkeypatch.delitem(sys.modules, "mcp_runtime_check", raising=False)
    with pytest.raises(SystemExit) as caught:
        bootstrap_venv.provision_venv_with_mcp(str(tmp_path / ".tausik"), str(lib_dir))
    assert caught.value.code == 1

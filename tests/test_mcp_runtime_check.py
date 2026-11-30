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
    parse_mcp_major,
    requirements_expect_mcp,
    verify_mcp_runtime,
)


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


def test_bootstrap_hard_fail_wiring_and_smoke_gate(tmp_path, monkeypatch):
    """provision_venv_with_mcp must exit 1; install_requirements must not greenwash mcp2."""
    source = (_ROOT / "bootstrap" / "bootstrap.py").read_text(encoding="utf-8")
    assert "provision_venv_with_mcp" in source
    assert "WARNING: dependency installation failed" not in source

    sys.path.insert(0, str(_ROOT / "bootstrap"))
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
    sys.modules.pop("mcp_runtime_check", None)
    assert bootstrap_venv.install_requirements(str(tmp_path), str(lib_dir)) is False

    monkeypatch.setattr(bootstrap_venv, "ensure_venv", lambda _t: str(tmp_path / "fake-python"))
    monkeypatch.setattr(bootstrap_venv, "install_requirements", lambda *_a, **_k: False)
    sys.modules.pop("mcp_runtime_check", None)
    with pytest.raises(SystemExit) as caught:
        bootstrap_venv.provision_venv_with_mcp(str(tmp_path / ".tausik"), str(lib_dir))
    assert caught.value.code == 1

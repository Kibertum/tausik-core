"""Local proof of a real run, without keys, nonces, or caller attestations."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

FORMAT = "tausik-local/v1"
CONTRACT_FIELDS = ("goal", "acceptance_criteria", "scope", "scope_exclude", "scope_paths")
JOURNALS = ("tausik/tasks/", "tausik/memory/", "tausik/decisions/", "tausik/sessions/")
GENERATED_DIRS = {
    ".git",
    ".tausik",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    "node_modules",
    ".mypy_cache",
    ".ruff_cache",
}
INPUT_SUFFIXES = frozenset(
    {
        ".py",
        ".pyi",
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".jsx",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".rs",
        ".go",
        ".java",
        ".kt",
        ".php",
        ".rb",
        ".sql",
        ".lua",
        ".luau",
        ".sh",
        ".ps1",
        ".cmd",
        ".bat",
        ".html",
        ".css",
        ".scss",
        ".vue",
        ".svelte",
        ".lock",
        ".cs",
        ".cpp",
        ".h",
    }
)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def contract_digest(conn: sqlite3.Connection, slug: str) -> str:
    row = conn.execute(
        f"SELECT {','.join(CONTRACT_FIELDS)} FROM tasks WHERE slug=?", (slug,)
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown task: {slug}")
    return _digest(list(row))


def state_digest(root: str, files: list[str]) -> str:
    """Include project sources and tests, including new untracked inputs.

    Bookkeeping exports and generated instructions are not executable inputs.
    Declared files are always included, including documentation changes.
    """
    base = Path(root).resolve()
    result = subprocess.run(
        ["git", "ls-files", "-c", "-o", "--exclude-standard", "-z"],
        cwd=base,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=30,
        check=False,
    )
    if result.returncode == 0:
        paths = {os.fsdecode(p).replace("\\", "/") for p in result.stdout.split(b"\0") if p}
    else:
        # A non-Git project still tracks all ordinary project inputs.
        paths = {
            str(p.relative_to(base)).replace("\\", "/")
            for p in base.rglob("*")
            if p.is_file() and not any(part in GENERATED_DIRS for part in p.relative_to(base).parts)
        }
    paths = {
        p
        for p in paths
        if not p.startswith(JOURNALS)
        and p not in {"AGENTS.md", "CLAUDE.md", "QWEN.md"}
        and (
            Path(p).suffix.lower() in INPUT_SUFFIXES
            or Path(p).name.startswith(".env")
            or Path(p).name in {"Dockerfile", "Makefile", "requirements.txt"}
            or (base / p).is_dir()
        )
    }
    paths.update(p for p in files if not p.startswith(JOURNALS))
    state = []
    for label in sorted(paths):
        path = (base / label).resolve()
        if not path.is_relative_to(base):
            raise ValueError(f"Verification input is outside project: {label}")
        if path.is_dir():
            if (path / ".git").exists():
                state.append((label, state_digest(str(path), [])))
                continue
            # An uninitialized gitlink has no executable child inputs. Keep its
            # index identity so initializing or updating it invalidates proof.
            index = subprocess.run(
                ["git", "ls-files", "--stage", "--", label],
                cwd=base,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
            if index.returncode or not index.stdout.startswith(b"160000 "):
                raise ValueError(f"Cannot identify verification directory: {label}")
            state.append((label, _digest(index.stdout.hex())))
            continue
        state.append(
            (label, hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "deleted")
        )
    return _digest(state)


def snapshot(conn: sqlite3.Connection, slug: str, root: str, files: list[str]) -> dict[str, str]:
    from verify_cache import resolve_gate_signature

    signature = resolve_gate_signature("verify")
    if signature in {"unavailable", "empty"}:
        raise ValueError("Configure a runnable verification check before verifying this task")
    return {
        "state": state_digest(root, files),
        "contract": contract_digest(conn, slug),
        "gates": signature,
    }


def store(
    conn: sqlite3.Connection,
    run_id: int,
    slug: str,
    files: list[str],
    before: dict[str, str],
    results: list[dict[str, Any]],
) -> None:
    payload = {
        "format": FORMAT,
        "task": slug,
        "files": sorted(files),
        "inputs": before,
        "results": [
            {k: r.get(k) for k in ("name", "passed", "skipped", "severity")} for r in results
        ],
    }
    conn.execute(
        "UPDATE verification_runs SET receipt_json=? WHERE id=? AND task_slug=?",
        (json.dumps(payload, sort_keys=True), run_id, slug),
    )
    conn.commit()


def check(
    conn: sqlite3.Connection, slug: str, root: str, files: list[str] | None
) -> tuple[bool, str]:
    row = conn.execute(
        "SELECT id,exit_code,receipt_json FROM verification_runs "
        "WHERE task_slug=? AND run_trigger='verify' ORDER BY id DESC LIMIT 1",
        (slug,),
    ).fetchone()
    action = f"Run `tausik verify --task {slug}`."
    if row is None or row[1] != 0:
        return False, f"No completed passing verification for this task. {action}"
    newer_failure = conn.execute(
        "SELECT 1 FROM verification_runs WHERE task_slug=? AND run_trigger='check' "
        "AND id>? AND exit_code!=0 LIMIT 1",
        (slug, row[0]),
    ).fetchone()
    if newer_failure:
        return False, f"A work check failed after final verification. Fix it, then {action}"
    try:
        payload = json.loads(row[2] or "null")
        if not isinstance(payload, dict) or payload.get("format") != FORMAT:
            return False, f"No local verification record for this task. {action}"
        declared = payload["files"]
        results = payload["results"]
        if payload["task"] != slug or not declared or (files and sorted(files) != declared):
            return False, f"Verification scope differs from this task. {action}"
        if not any(r.get("passed") is True and not r.get("skipped") for r in results):
            return False, f"No check executed. Configure checks, then {action}"
        if any(r.get("passed") is not True and r.get("severity") == "block" for r in results):
            return False, f"A required check failed. {action}"
        if payload["inputs"] != snapshot(conn, slug, root, declared):
            return (
                False,
                f"Code, tests, task contract, or checks changed since verification. {action}",
            )
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
        return False, f"Cannot validate local verification: {exc}. {action}"
    return True, f"Verification run #{row[0]} matches current task and inputs."

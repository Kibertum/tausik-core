"""Read-only initial code locations from the existing codebase RAG index."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from itertools import chain
from pathlib import Path, PurePosixPath
from subprocess import TimeoutExpired
from time import monotonic
from typing import Any

from git_exec import run
from project_config import load_project_config

# UTF-8 bytes bound byte-based tokenizer counts without a tokenizer dependency.
MAX_BYTES = 800
_SOURCE = frozenset(
    ".py .pyi .js .jsx .cjs .mjs .ts .tsx .go .rs .java .kt .cs .rb .php "
    ".c .h .cc .cpp .hpp .swift .lua .luau .sh .ps1 .sql .svelte .vue".split()
)
_WORD = re.compile(r"[^\W\d][\w]{2,}", re.UNICODE)
_COMMON = frozenset(
    "the and for with from that this use task change add fix test code implement "
    "should must function update ensure allow not returns return only".split()
)
_PATH = re.compile(r"[\w./-]+", re.UNICODE)
_HEADER = "Initial code context (verify the current file before editing):"


def _paths(task: dict[str, Any], key: str) -> list[str]:
    value = task.get(key)
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [p for p in value if isinstance(p, str)] if isinstance(value, list) else []


def _is_code(task: dict[str, Any]) -> bool:
    role = str(task.get("role") or "").lower()
    if role in {"docs", "documentation", "planner", "planning", "writer", "researcher"}:
        return False
    relevant = _paths(task, "relevant_files")
    scope = _paths(task, "scope_paths")
    declared = relevant + scope
    if declared and all(
        p.startswith(("docs/", "notes/")) or PurePosixPath(p).suffix in {".md", ".rst", ".adoc"}
        for p in declared
    ):
        return False
    return bool(task.get("defect_of")) or any(PurePosixPath(p).suffix in _SOURCE for p in declared)


def _query(task: dict[str, Any]) -> str:
    fields = ("title", "goal", "acceptance_criteria")
    words = chain.from_iterable(_WORD.findall(str(task.get(key) or "")[:512]) for key in fields)
    selected = list(dict.fromkeys(w.lower() for w in words if w.lower() not in _COMMON))[:12]
    return " OR ".join(f'"{w[:60]}"' for w in selected)


def _safe_code_path(path: str) -> bool:
    parts = path.split("/")
    return (
        len(path) <= 180
        and bool(_PATH.fullmatch(path))
        and all(part and not part.startswith(".") for part in parts)
        and PurePosixPath(path).suffix in _SOURCE
    )


def _excerpt(root: Path, path: str, start: int, end: int, content: str) -> str:
    if start < 1 or end < start:
        return ""
    source = root / path
    if source.resolve() != source or not source.is_file() or source.stat().st_size > 256_000:
        return ""
    lines = source.read_text(encoding="utf-8").splitlines()
    length = min(3, end - start + 1, len(lines) - start + 1)
    if length <= 0 or length >= len(lines):
        return ""
    excerpt = lines[start - 1 : start - 1 + length]
    if excerpt != content.splitlines()[:length]:
        return ""
    rendered = "\n".join(f"    {line}" for line in excerpt)
    if rendered.strip() and len(rendered.encode()) <= 200:
        return f"- {path}:{start}-{start + length - 1}\n{rendered}"
    return ""


def _search(
    root: Path,
    index: Path,
    query: str,
    scope: list[str],
    existing_context: str,
) -> str:
    head = run(["rev-parse", "--verify", "HEAD"], cwd=str(root), timeout=1)
    deadline = monotonic() + 0.25
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True, timeout=0.15)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.set_progress_handler(lambda: int(monotonic() > deadline), 1000)
        row = db.execute("SELECT value FROM rag_meta WHERE key = 'last_commit'").fetchone()
        if row is None:
            return "index is empty or has no revision"
        if head.returncode or row[0] != head.stdout.strip():
            return "index is stale"
        # Bounded candidate set, one FTS search. The ordinary interactive RAG
        # tool can still perform broader searches with full output on request.
        rows = db.execute(
            """SELECT r.file_path, r.start_line, r.end_line, substr(r.content, 1, 1200)
               FROM fts_code JOIN rag_chunks AS r ON r.id = fts_code.rowid
               WHERE fts_code MATCH ?
                 AND EXISTS (SELECT 1 FROM json_each(?) WHERE r.file_path GLOB value)
               ORDER BY rank LIMIT 12""",
            (query, json.dumps([pattern.replace("\\", "/") for pattern in scope[:64]])),
        ).fetchall()

    paths = list(
        dict.fromkeys(path for path, *_ in rows if isinstance(path, str) and _safe_code_path(path))
    )
    if not paths:
        return "no code matches"
    # Restrict automatic disclosure to ordinary source blobs already in HEAD.
    # A dirty or untracked file is still available through the normal tools.
    tracked = run(
        ["--literal-pathspecs", "ls-tree", "-z", "HEAD", "--", *paths], cwd=str(root), timeout=1
    )
    if tracked.returncode:
        return "could not validate indexed paths"
    clean = {
        record.partition("\t")[2]
        for record in tracked.stdout.split("\0")
        if record.startswith(("100644 blob ", "100755 blob "))
    }
    diff = run(
        [
            "--literal-pathspecs",
            "diff",
            "--name-only",
            "-z",
            "--no-ext-diff",
            "--no-textconv",
            "HEAD",
            "--",
            *paths,
        ],
        cwd=str(root),
        timeout=1,
    )
    if diff.returncode:
        return "could not validate indexed paths"
    clean.difference_update(diff.stdout.split("\0"))

    output = _HEADER
    selected: set[str] = set()
    seen: set[str] = set()
    for path, start, end, content in rows:
        if path not in clean or path in selected:
            continue
        if not isinstance(start, int) or not isinstance(end, int) or not isinstance(content, str):
            continue
        try:
            excerpt = _excerpt(root, path, start, end, content)
        except (OSError, UnicodeError, RuntimeError):
            continue
        body = excerpt.partition("\n")[2]
        if not body or body in seen or body in existing_context:
            continue
        if len((output + "\n" + excerpt).encode()) > MAX_BYTES:
            continue
        output += "\n" + excerpt
        selected.add(path)
        seen.add(body)
        if len(selected) == 3:
            break
    return output if selected else "no current indexed excerpts"


def initial_code_context(
    tausik_dir: str,
    task: dict[str, Any],
    existing_context: str,
) -> str:
    """Optional model-facing start advisory. Never creates or updates an index."""
    if not _is_code(task):
        return ""
    try:
        mcp = load_project_config(tausik_dir).get("mcp")
        if isinstance(mcp, dict) and mcp.get("auto_code_context") is False:
            return ""
        query = _query(task)
        if not query:
            return ""
        root = Path(tausik_dir).resolve().parent
        index = root / ".tausik" / "rag" / "rag.db"
        if index.resolve() != index or not index.is_file():
            return "Initial code context: index unavailable."
        # Scope is a disclosure floor for automatically attached code. Use
        # explicit relevant paths only when the task has no declared scope ACL.
        scope = (
            _paths(task, "scope_paths")
            if task.get("scope_paths") is not None
            else _paths(task, "relevant_files")
        )
        if not scope:
            return "Initial code context: no declared source paths."
        result = _search(root, index, query, scope, existing_context)
    except (OSError, RuntimeError, sqlite3.Error, TimeoutExpired, UnicodeError):
        return "Initial code context: index unavailable."
    return result if result.startswith(_HEADER) else f"Initial code context: {result}."

"""Exercise automatic retrieval with real Git files, FTS5 and task activation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from git_exec import run
from project_backend import SQLiteBackend
from project_service import ProjectService
from task_code_context import MAX_BYTES, initial_code_context
from task_start_result import start_with_context

RAG_DIR = Path(__file__).resolve().parents[1] / "harness" / "claude" / "mcp" / "codebase-rag"


def git(root, *args):
    return run(list(args), cwd=str(root), timeout=5, check=True).stdout.strip()


@pytest.fixture
def indexed_task(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(RAG_DIR))
    from rag_store import RAGStore

    state = tmp_path / ".tausik"
    index = state / "rag" / "rag.db"
    index.parent.mkdir(parents=True)
    (state / "config.json").write_text(
        '{"workflow_profile":"standard","updates":{"check":false}}', encoding="utf-8"
    )
    git(tmp_path, "init")
    files = [f"widget_{n}.py" for n in range(4)] + ["test_widget_0.py", "private.py"]
    texts = {
        file: f"def calculate_widget_{i}():\n    marker = {i}\n    return marker\n\nTAIL = 1\n"
        for i, file in enumerate(files)
    }
    for file, text in texts.items():
        (tmp_path / file).write_text(text, encoding="utf-8")
    git(tmp_path, "add", "--", *files)
    git(
        tmp_path,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "-c",
        "core.hooksPath=" + str(tmp_path / "empty-hooks"),
        "commit",
        "-m",
        "Sample files",
    )
    store = RAGStore(str(index))
    for file, text in texts.items():
        lines = text.splitlines()
        store.upsert_file(
            file,
            [
                dict(
                    content="\n".join(lines[:4]),
                    start_line=1,
                    end_line=4,
                    language="python",
                    chunk_index=0,
                    chunk_type="code",
                ),
                dict(
                    content="\n".join(lines[1:4]),
                    start_line=2,
                    end_line=4,
                    language="python",
                    chunk_index=1,
                    chunk_type="code",
                ),
            ],
        )
    store.set_meta("last_commit", git(tmp_path, "rev-parse", "HEAD"))
    store.close()
    with SQLiteBackend(str(state / "tausik.db")) as db:
        svc = ProjectService(db)
        svc.task_add(
            None, "widget", "Calculate widget marker", goal="Calculate widget marker reliably"
        )
        svc.task_update(
            "widget",
            scope_paths=files[:-1],
            relevant_files=json.dumps(files[:-1]),
            acceptance_criteria="Calculate widget returns its marker and rejects invalid input.",
        )
        yield svc, state, index


def test_activation_returns_bounded_current_excerpts_once(indexed_task):
    svc, state, index = indexed_task
    before = index.read_bytes()
    # Archived index still contains the original version of this tracked file.
    (state.parent / "widget_0.py").write_text("CHANGED = 1\n", encoding="utf-8")
    result = start_with_context(svc, "widget")
    section = result["start"].split("Initial code context", 1)[1]
    matches = [line for line in section.splitlines() if line.startswith("- ")]
    assert len(matches) == 3
    assert len({line.split(":")[0] for line in matches}) == 3
    assert len(("Initial code context" + section).encode()) <= MAX_BYTES
    assert "return marker" in section
    assert not any(word in section for word in ("TAIL", "private.py", "- widget_0.py", "CHANGED"))
    assert index.read_bytes() == before
    assert "Initial code context" not in svc.task_start("widget")


@pytest.mark.parametrize("index_state", ["missing", "stale", "empty", "damaged"])
def test_index_problem_is_a_short_start_advisory(indexed_task, index_state):
    svc, state, index = indexed_task
    if index_state == "missing":
        index.unlink()
    elif index_state == "damaged":
        index.write_text("invalid database", encoding="utf-8")
    else:
        from rag_store import RAGStore

        store = RAGStore(str(index))
        if index_state == "stale":
            store.set_meta("last_commit", "outdated")
        else:
            store.clear()
        store.close()
    result = svc.task_start("widget")
    advisory = result.splitlines()[-1]
    assert advisory.startswith("Initial code context: ")
    assert len(advisory) < 70
    assert "widget_" not in advisory
    assert svc.task_show("widget")["status"] == "active"


@pytest.mark.parametrize("kind", ["docs", "planner", "opt-out"])
def test_noncode_or_opt_out_opens_no_index(indexed_task, kind):
    svc, state, _index = indexed_task
    task = svc.task_show("widget")
    if kind == "docs":
        task.update(scope_paths=["docs/**/*.md"], relevant_files=["README.md"])
    elif kind == "planner":
        task["role"] = "planner"
    else:
        (state / "config.json").write_text(
            json.dumps({"mcp": {"auto_code_context": False}}), encoding="utf-8"
        )
    assert initial_code_context(str(state), task, "") == ""

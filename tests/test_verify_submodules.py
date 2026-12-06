"""Real Git regressions for concrete submodule scope and receipt freshness."""

from __future__ import annotations

import subprocess

import pytest

from relevant_files_input import check_declared_paths
from tausik_utils import ServiceError
from verify_files_hash import compute_files_hash
from verify_git_diff import changed_files_since
from verify_submodules import expand_changes


def git(root, *args):
    result = subprocess.run(
        ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return result.stdout.strip()


@pytest.fixture
def repo(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init")
    (source / "a.py").write_text("value = 1\n")
    (source / "b.py").write_text("value = 2\n")
    git(source, "add", ".")
    git(source, "commit", "-m", "fixture")
    parent = tmp_path / "parent"
    parent.mkdir()
    git(parent, "init")
    git(parent, "-c", "protocol.file.allow=always", "submodule", "add", str(source), "lib")
    git(parent, "commit", "-am", "fixture")
    return parent, parent / "lib"


@pytest.mark.parametrize(
    "kind", ["unstaged", "staged", "staged-restored", "untracked", "deleted", "renamed"]
)
def test_dirty_summary_becomes_concrete_files(repo, kind):
    root, child = repo
    expected = {"lib/a.py"}
    if kind == "deleted":
        (child / "a.py").unlink()
    elif kind == "renamed":
        git(child, "mv", "a.py", "new name.py")
        expected.add("lib/new name.py")
    elif kind == "untracked":
        (child / "new name.py").write_text("value = 3\n")
        expected = {"lib/new name.py"}
    else:
        (child / "a.py").write_text("value = 9\n")
        if kind in {"staged", "staged-restored"}:
            git(child, "add", "a.py")
        if kind == "staged-restored":
            (child / "a.py").write_text("value = 1\n")
    assert expand_changes(str(root), {"lib"}) == expected
    assert changed_files_since("2099-01-01", root=str(root)) == expected


def test_pointer_move_needs_gitlink_and_committed_child_delta(repo):
    root, child = repo
    (child / "a.py").write_text("value = 9\n")
    git(child, "commit", "-am", "fixture pointer")
    assert expand_changes(str(root), {"lib"}) == {"lib", "lib/a.py"}
    assert check_declared_paths(["lib", "lib/a.py"], str(root)) == []
    (root / "ordinary").mkdir()
    with pytest.raises(ServiceError, match="directory"):
        check_declared_paths(["ordinary"], str(root))


@pytest.mark.parametrize(
    "view", ["current", "staged-deleted", "staged-nested-restored", "unborn-root"]
)
def test_new_submodule_requires_initial_contents(repo, view):
    root, child = repo
    git(root, "-c", "protocol.file.allow=always", "submodule", "add", str(child), "second")
    second = root / "second"
    expected = {".gitmodules", "second", "second/a.py", "second/b.py"}
    if view == "unborn-root":
        git(root, "checkout", "--orphan", "fixture-new")
        expected.update({"lib", "lib/a.py", "lib/b.py"})
    elif view == "staged-deleted":
        git(second, "rm", "a.py")
    elif view == "staged-nested-restored":
        baseline = git(second, "rev-parse", "HEAD")
        git(
            second,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(root.parent / "source"),
            "nested",
        )
        git(second, "commit", "-am", "fixture nested")
        git(root, "add", "second")
        git(second, "checkout", "--detach", baseline)
        expected.update(
            {"second/.gitmodules", "second/nested", "second/nested/a.py", "second/nested/b.py"}
        )
    changed = changed_files_since("2099-01-01", root=str(root))
    assert changed == expected
    links = ["second"] + (["second/nested"] if view == "staged-nested-restored" else [])
    assert check_declared_paths(links, str(root)) == []


def test_unchanged_uninitialized_submodule_does_not_claim_unrelated_work(repo):
    root, _ = repo
    doc = root / "unrelated.md"
    doc.write_text("before\n")
    git(root, "add", "unrelated.md")
    git(root, "commit", "-m", "fixture doc")
    git(root, "submodule", "deinit", "-f", "lib")
    doc.write_text("after\n")
    assert changed_files_since("2099-01-01", root=str(root)) == {"unrelated.md"}
    assert compute_files_hash(["unrelated.md"], root=str(root))
    with pytest.raises(OSError, match="initialize"):
        compute_files_hash(["lib"], root=str(root))


def test_removed_gitlink_left_on_disk_still_binds_child_state(repo):
    from verify_git_diff import uncommitted_changes

    root, child = repo
    git(root, "rm", "--cached", "lib")
    assert check_declared_paths(["lib"], str(root)) == []
    first = compute_files_hash(["lib"], root=str(root))
    (child / "extra.py").write_text("extra = 1\n")
    assert compute_files_hash(["lib"], root=str(root)) != first
    assert changed_files_since("2099-01-01", root=str(root)) == {"lib", "lib/extra.py"}
    assert uncommitted_changes([":(icase)LIB/EXTRA.PY"], root=str(root)) == ["lib/extra.py"]


@pytest.mark.parametrize(
    "paths,expected",
    [
        (["docs/"], set()),
        (["lib/a.py"], {"lib/a.py"}),
        (["lib", ":(exclude)lib/b.py"], {"lib/a.py"}),
        (["lib/a.py", ":(exclude)lib"], set()),
        (["lib/a.py", ":!lib"], set()),
        (["lib/a.py", ":^lib"], set()),
        (["docs/", ":(exclude)*.md"], set()),
        (["lib/*.py"], {"lib/a.py", "lib/b.py"}),
        ([":(exclude)docs/"], {"lib/a.py", "lib/b.py"}),
        (["lib", ":(exclude)lib/*.py"], set()),
        ([":(icase)LIB/a.py"], {"lib/a.py"}),
        ([":(icase)LIB", ":(exclude,icase)LIB/B.PY"], {"lib/a.py"}),
        ([":(icase)LIB/a.py", ":(exclude,icase)LIB"], set()),
        ([":/lib/a.py"], {"lib/a.py"}),
        ([":/lib", ":!/lib/b.py"], {"lib/a.py"}),
        ([":/lib/a.py", ":!/lib"], set()),
    ],
)
def test_restricted_status_does_not_include_unrelated_submodule_edits(repo, paths, expected):
    from verify_git_diff import uncommitted_changes

    root, child = repo
    (child / "a.py").write_text("value = 8\n")
    (child / "b.py").write_text("value = 9\n")
    assert set(uncommitted_changes(paths, root=str(root))) == expected


@pytest.mark.parametrize(
    "paths,expected",
    [
        ([":(icase)LIB/A.PY"], {"lib/a.py"}),
        ([":(icase)UNTOUCHED.PY"], set()),
        ([":(icase)LIB", ":(exclude,icase)LIB/B.PY"], {"lib", "lib/a.py"}),
        ([":(icase)LIB/A.PY", ":(exclude,icase)LIB/A.PY"], set()),
        ([":(icase)LIB/A.PY", ":(exclude,icase)LIB"], set()),
        (["untouched.py", ":(exclude,icase)LIB/A.PY"], set()),
    ],
)
def test_unborn_staged_gitlink_preserves_case_insensitive_fileless_scope(repo, paths, expected):
    from types import SimpleNamespace

    from gate_fileless_close import enforce_no_file_changes
    from verify_git_diff import uncommitted_changes

    root, child = repo
    git(root, "checkout", "--orphan", "fixture-new")
    (child / "a.py").write_text("value = 9\n")
    dirty = uncommitted_changes(paths, root=str(root))
    assert dirty is not None and set(dirty) == expected
    notes = []
    svc = SimpleNamespace(
        tausik_dir=lambda: str(root / ".tausik"),
        be=SimpleNamespace(task_append_notes=lambda *args: notes.append(args)),
    )
    report = {"passed": True, "results": [], "blocking_failures": []}
    enforce_no_file_changes(svc, report, "fixture", paths)
    assert report["passed"] is (not expected)
    assert bool(report["blocking_failures"]) is bool(expected)
    assert bool(notes) is (not expected)


@pytest.mark.parametrize(
    "change",
    [
        "deleted",
        "renamed",
        "staged-restored",
        "parent-index-modified",
        "parent-index-added",
        "parent-index-deleted",
    ],
)
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("icase", [False, True])
def test_child_changes_remain_dirty_and_refuse_fileless(repo, change, nested, icase):
    from types import SimpleNamespace

    from gate_fileless_close import enforce_no_file_changes
    from verify_git_diff import uncommitted_changes

    root, child = repo
    prefix = "lib"
    if nested:
        git(
            child,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(root.parent / "source"),
            "nested",
        )
        git(child, "commit", "-am", "fixture nested")
        git(root, "commit", "-am", "fixture nested pointer")
        child = child / "nested"
        prefix += "/nested"
    baseline = git(child, "rev-parse", "HEAD")
    if change == "parent-index-modified":
        (child / "a.py").write_text("value = 9\n")
    elif change == "parent-index-added":
        (child / "added.py").write_text("value = 9\n")
        git(child, "add", "added.py")
    elif change in {"deleted", "parent-index-deleted"}:
        (child / "a.py").unlink()
    elif change == "renamed":
        git(child, "mv", "a.py", "renamed.py")
    else:
        (child / "a.py").write_text("value = 9\n")
        git(child, "add", "a.py")
        (child / "a.py").write_text("value = 1\n")
    if change != "staged-restored":
        git(child, "commit", "-am", "fixture committed child removal")
    if change.startswith("parent-index-"):
        git(child.parent, "add", child.name)
        git(child, "checkout", "--detach", baseline)
    target = prefix + ("/added.py" if change == "parent-index-added" else "/a.py")
    query = ":(icase)" + target.upper() if icase else target
    dirty = uncommitted_changes([query], root=str(root))
    notes = []
    svc = SimpleNamespace(
        tausik_dir=lambda: str(root / ".tausik"),
        be=SimpleNamespace(task_append_notes=lambda *args: notes.append(args)),
    )
    report = {"passed": True, "results": [], "blocking_failures": []}
    enforce_no_file_changes(svc, report, "fixture", [query])
    assert dirty == [target]
    assert report["passed"] is False and report["blocking_failures"]
    assert not notes
    assert target in uncommitted_changes(root=str(root))
    if change.startswith("parent-index-"):
        from verify_scope_honesty import describe_declared_scope

        inventory = changed_files_since("2099-01-01", root=str(root))
        complete = describe_declared_scope(sorted(inventory), "2099-01-01", root=str(root))
        assert complete["status"] == "complete", complete
        omitted = describe_declared_scope(
            sorted(inventory - {target}), "2099-01-01", root=str(root)
        )
        assert target in omitted["undeclared"], omitted
    assert uncommitted_changes([prefix + "/b.py"], root=str(root)) == []
    exclusion = ":(exclude,icase)" + target.upper() if icase else ":(exclude)" + target
    assert uncommitted_changes([query, exclusion], root=str(root)) == []
    assert uncommitted_changes([query, ":(exclude,icase)LIB"], root=str(root)) == []


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("inspection", ["checkout", "prefix", "glob", "wildcard"])
def test_unknown_child_scope_refuses_fileless(repo, nested, inspection):
    from types import SimpleNamespace

    from gate_fileless_close import enforce_no_file_changes
    from verify_git_diff import uncommitted_changes

    root, child = repo
    owner, link = root, "lib"
    prefix = "lib"
    if nested:
        git(
            child,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(root.parent / "source"),
            "nested",
        )
        git(child, "commit", "-am", "fixture nested")
        git(root, "commit", "-am", "fixture nested pointer")
        owner, link = child, "nested"
        child = child / "nested"
        prefix += "/nested"
    (child / "a.py").write_text("value = 9\n")
    git(child, "commit", "-am", "fixture moved child")
    git(owner, "add", link)
    if inspection == "checkout":
        git(owner, "submodule", "deinit", "-f", link)
    target = prefix + "/a.py"
    query = {
        "checkout": target,
        "prefix": ":(icase)LI*/" + target.split("/", 1)[1],
        "glob": ":(glob)**/*.py",
        "wildcard": "*.py",
    }[inspection]
    notes = []
    svc = SimpleNamespace(
        tausik_dir=lambda: str(root / ".tausik"),
        be=SimpleNamespace(task_append_notes=lambda *args: notes.append(args)),
    )
    report = {"passed": True, "results": [], "blocking_failures": []}
    enforce_no_file_changes(svc, report, "fixture", [query])
    assert uncommitted_changes([query], root=str(root)) is None
    assert report["passed"] is False and report["blocking_failures"]
    assert not notes
    assert uncommitted_changes(["docs/", ":(exclude)*.md"], root=str(root)) == []
    assert uncommitted_changes([target, ":(exclude)lib"], root=str(root)) == []
    if inspection != "checkout":
        assert uncommitted_changes([query, ":(exclude)lib"], root=str(root)) == []


@pytest.mark.parametrize(
    "kind",
    [
        "untracked",
        "other-file",
        "pointer",
        "staged-pointer",
        "index-only-nested",
        "head-only-nested",
    ],
)
def test_child_scope_hash_invalidates_when_submodule_state_changes(repo, kind):
    root, child = repo
    scope = ["lib/a.py"]
    if kind.endswith("-nested"):
        git(
            child,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(root.parent / "source"),
            "nested",
        )
        git(child, "commit", "-am", "fixture nested")
        if kind == "index-only-nested":
            git(root, "add", "lib")
        git(child, "rm", "--cached", "nested")
        if kind == "index-only-nested":
            git(child, "commit", "-m", "fixture removed nested")
        scope = ["lib/nested/a.py"]
    first = compute_files_hash(scope, root=str(root))
    assert first == compute_files_hash(scope, root=str(root))
    if kind == "untracked":
        (child / "extra.py").write_text("extra = 1\n")
    elif kind == "other-file":
        (child / "b.py").write_text("value = 9\n")
    elif kind.endswith("-nested"):
        git(child / "nested", "commit", "--allow-empty", "-m", "fixture nested pointer")
    else:
        # An empty commit moves the pointer without changing scoped bytes.
        git(child, "commit", "--allow-empty", "-m", "fixture pointer")
        if kind == "staged-pointer":
            git(root, "add", "lib")
    assert first != compute_files_hash(scope, root=str(root))


@pytest.mark.parametrize("baseline", ["missing-reference", "broken-HEAD"])
def test_unreadable_baseline_never_becomes_an_empty_hash(repo, baseline):
    from verify_submodules import restrict_changes, scope_fingerprint

    root, _ = repo
    tree = "missing-reference"
    if baseline == "broken-HEAD":
        head = git(root, "rev-parse", "HEAD")
        commit = root / ".git" / "objects" / head[:2] / head[2:]
        commit.chmod(0o600)
        commit.unlink()
        tree = "HEAD"
    with pytest.raises(OSError):
        scope_fingerprint(str(root), ["lib/a.py"], tree=tree)
    with pytest.raises(OSError):
        restrict_changes(str(root), {"lib/a.py"}, [":(icase)LIB/A.PY"], tree=tree)


def test_scope_honesty_detects_omitted_child_and_pointer(repo):
    from verify_scope_honesty import describe_declared_scope

    root, child = repo
    (child / "a.py").write_text("value = 9\n")
    complete = describe_declared_scope(["lib/a.py"], "2099-01-01", root=str(root))
    assert complete["status"] == "complete", complete
    (child / "b.py").write_text("value = 8\n")
    missing = describe_declared_scope(["lib/a.py"], "2099-01-01", root=str(root))
    assert missing["undeclared"] == ["lib/b.py"]
    git(child, "commit", "-am", "fixture pointer")
    moved = describe_declared_scope(["lib/a.py", "lib/b.py"], "2099-01-01", root=str(root))
    assert moved["undeclared"] == ["lib"]


@pytest.mark.parametrize("spelling", ["relative", "dot", "absolute", "backslash"])
def test_pointer_freshness_uses_canonical_declared_path(repo, spelling):
    root, child = repo
    path = {
        "relative": "lib/a.py",
        "dot": "./lib/a.py",
        "absolute": str(child / "a.py"),
        "backslash": "lib\\a.py",
    }[spelling]
    first = compute_files_hash([path], root=str(root))
    git(child, "commit", "--allow-empty", "-m", "fixture pointer")
    assert first != compute_files_hash([path], root=str(root))


@pytest.mark.parametrize("change", ["untracked", "pointer", "removed-pointer"])
def test_nested_changes_are_visible_even_when_parent_git_ignores_submodules(repo, change):
    root, child = repo
    git(
        child,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(root.parent / "source"),
        "nested",
    )
    git(child, "commit", "-am", "fixture nested")
    git(root, "commit", "-am", "fixture nested pointer")
    git(root, "config", "diff.ignoreSubmodules", "all")
    scope = ["lib/nested/a.py"]
    before = compute_files_hash(scope, root=str(root))
    nested = child / "nested"
    if change == "untracked":
        (nested / "extra.py").write_text("extra = 1\n")
        expected = {"lib/nested/extra.py"}
    elif change == "pointer":
        (nested / "a.py").write_text("value = 9\n")
        git(nested, "commit", "-am", "fixture moved nested pointer")
        expected = {"lib/nested", "lib/nested/a.py"}
    else:
        git(child, "rm", "--cached", "nested")
        git(child, "commit", "-m", "fixture removed nested pointer")
        expected = {"lib", "lib/nested"}
    assert changed_files_since("2099-01-01", root=str(root)) == expected
    assert check_declared_paths(sorted(expected), str(root)) == []
    (nested / "ordinary").mkdir()
    with pytest.raises(ServiceError, match="directory"):
        check_declared_paths(["lib/nested/ordinary"], str(root))
    assert compute_files_hash(scope, root=str(root)) != before


def test_unreadable_child_cannot_disappear_from_scope(repo, monkeypatch):
    import verify_submodules

    root, _ = repo
    real_git = verify_submodules._git

    def broken_child(where, *args):
        if str(where) == str(root / "lib"):
            raise OSError("fixture unreadable child")
        return real_git(where, *args)

    monkeypatch.setattr(verify_submodules, "_git", broken_child)
    assert expand_changes(str(root), set()) == {"lib"}
    with pytest.raises(OSError):
        compute_files_hash(["lib/a.py"], root=str(root))


@pytest.mark.parametrize(
    "change",
    [
        "pointer",
        "untracked",
        "nested-pointer",
        "removed-nested-pointer",
        "committed-removed-nested-pointer",
        "indexed-removed-nested-pointer",
    ],
)
def test_signed_handle_and_closure_cache_refuse_submodule_drift(repo, monkeypatch, change):
    import crypto_keys
    from project_backend import SQLiteBackend
    from verify_cache import _build_cache_command, has_fresh_verify_run, resolve_gate_signature
    from verify_handle_check import check_handle
    from verify_run_descriptor import VerificationRunDescriptor
    from verify_run_record import record_run

    root, child = repo
    if "nested" in change:
        git(
            child,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(root.parent / "source"),
            "nested",
        )
        git(child, "commit", "-am", "fixture nested")
        git(root, "commit", "-am", "fixture pointer")
        if "removed" in change:
            git(child, "rm", "--cached", "nested")
            if change != "removed-nested-pointer":
                git(child, "commit", "-m", "fixture committed nested removal")
            if change == "indexed-removed-nested-pointer":
                git(root, "add", "lib")
    monkeypatch.chdir(root)
    scope = ["lib/nested"] if "removed" in change else ["./lib/a.py"]
    if change in {"committed-removed-nested-pointer", "indexed-removed-nested-pointer"}:
        scope.insert(0, "lib")
    assert check_declared_paths(scope, str(root)) == []
    assert changed_files_since("2099-01-01", root=str(root)) <= {
        path.removeprefix("./") for path in scope
    }
    crypto_keys.init_keys(str(root))
    be = SQLiteBackend(str(root / ".tausik" / "tausik.db"))
    signature = resolve_gate_signature("verify")
    descriptor = VerificationRunDescriptor.create(
        trigger="verify",
        files=scope,
        gate_signature=signature,
        replayable=True,
        presentable_once=True,
    )
    handle_out = {}
    try:
        record_run(
            be._conn,
            task_slug="fixture",
            scope="standard",
            command=_build_cache_command("verify", scope),
            exit_code=0,
            summary="fixture behavior verified",
            files_hash=compute_files_hash(scope),
            gate_results=[
                {"name": "pytest", "passed": True, "skipped": False, "severity": "block"}
            ],
            project_dir=str(root),
            scope_description={"status": "complete"},
            trigger="verify",
            descriptor=descriptor,
            handle_out=handle_out,
        )
        handle = handle_out["handle"]
        valid = check_handle(be._conn, handle, task_slug="fixture", project_dir=str(root))
        assert valid.ok, valid.reason
        assert has_fresh_verify_run(be._conn, "fixture", scope)[0]
        if change == "pointer":
            git(child, "commit", "--allow-empty", "-m", "fixture pointer")
        elif "nested" in change:
            git(child / "nested", "commit", "--allow-empty", "-m", "fixture nested pointer")
        else:
            (child / "extra.py").write_text("extra = 1\n")
        refused = check_handle(be._conn, handle, task_slug="fixture", project_dir=str(root))
        assert not refused.ok
        assert "changed since" in refused.reason
        assert not has_fresh_verify_run(be._conn, "fixture", scope)[0]
    finally:
        be.close()

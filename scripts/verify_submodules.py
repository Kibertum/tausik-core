"""Concrete submodule coverage and pointer freshness for verification.

A dirty gitlink is a summary, not a file. Expand it into changed child files.
A changed commit remains an explicit gitlink declaration as well as its file
delta. Only mode-160000 entries in recorded Git views qualify for that exception.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import git_exec


def _git(root: str, *args: str, expected: int = 0) -> str:
    result = git_exec.run_git(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        timeout=15,
        check=False,
        stdin=subprocess.DEVNULL,
    )
    if result.returncode != expected:
        raise OSError(f"git {args[0]} returned {result.returncode}; expected {expected}")
    return result.stdout or ""


def _require_unborn_head(root: str) -> None:
    branch = _git(root, "symbolic-ref", "--quiet", "HEAD").strip()
    _git(root, "show-ref", "--verify", "--quiet", branch, expected=1)


def gitlinks(root: str, tree: str | None = None) -> dict[str, str]:
    """Return exact gitlink paths and commits, without consulting .gitmodules."""
    # Most callers run outside a repository too. Avoid invoking git there.
    if not os.path.exists(os.path.join(root, ".git")):
        return {}
    try:
        output = (
            _git(root, "ls-tree", "-r", "-z", tree)
            if tree
            else _git(root, "ls-files", "--stage", "-z")
        )
    except OSError:
        if tree != "HEAD":
            raise
        _require_unborn_head(root)
        output = ""
    links = {}
    for item in output.split("\0"):
        if not item:
            continue
        metadata, path = item.split("\t", 1)
        fields = metadata.split()
        if fields[0] == "160000":
            if not tree and fields[2] != "0":
                raise OSError("unmerged submodule index")
            links[path] = fields[2] if tree else fields[1]
    return links


def is_gitlink(root: str, path: str) -> bool:
    """A narrow exception for registered gitlinks, never arbitrary folders."""
    try:
        absolute = os.path.abspath(os.path.join(root, path))
        relative = os.path.normcase(os.path.relpath(absolute, root)).replace("\\", "/")
        return _registered_gitlink(root, relative, "HEAD")
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _registered_gitlink(root: str, relative: str, tree: str) -> bool:
    current = gitlinks(root)

    def normalize(path: str) -> str:
        return os.path.normcase(path).replace("\\", "/")

    if any(relative == normalize(path) for path in current):
        return True
    try:
        before = gitlinks(root, tree)
    except OSError:
        # A new repository may have no baseline yet; index registration still
        # proves new gitlinks. Unknown deleted links receive no exception.
        before = {}
    if any(relative == normalize(path) for path in before):
        return True
    for path in current.keys() | before.keys():
        prefix = normalize(path) + "/"
        child = os.path.join(root, path)
        if relative.startswith(prefix) and os.path.exists(os.path.join(child, ".git")):
            head = _git(child, "rev-parse", "HEAD").strip()
            return any(
                _registered_gitlink(child, relative[len(prefix) :], reference)
                for reference in {before.get(path), current.get(path), head}
                if reference
            )
    return False


def _child_changes(child: str, old: str) -> set[str]:
    # --ignore-submodules=none prevents a user's global git configuration from
    # hiding a nested dirty working tree. NUL output preserves spaces/quotes.
    changed = set(
        _git(
            child, "diff", "--name-only", "--no-renames", "-z", "--ignore-submodules=none", old
        ).split("\0")
    )
    # Worktree bytes can match the baseline while the index still differs.
    # Both sides must remain visible to scope checks and fileless closure.
    changed.update(
        _git(
            child,
            "diff",
            "--cached",
            "--name-only",
            "--no-renames",
            "-z",
            "--ignore-submodules=none",
            old,
        ).split("\0")
    )
    changed.update(_git(child, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    changed.discard("")
    return expand_changes(child, changed, tree=old)


def _initial_files(child: str, tree: str | None = None) -> set[str]:
    args = ("ls-tree", "-r", "--name-only", "-z", tree) if tree else ("ls-files", "-z")
    paths = set(_git(child, *args).split("\0"))
    paths.update(_git(child, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    paths.discard("")
    for path, pointer in gitlinks(child, tree).items():
        paths.discard(path + "/")
        nested = os.path.join(child, path)
        if os.path.exists(os.path.join(nested, ".git")):
            paths.update(f"{path}/{p}" for p in _initial_files(nested, pointer if tree else None))
    return paths


def expand_changes(root: str, changed: set[str], *, tree: str = "HEAD") -> set[str]:
    """Replace dirty summaries; retain moved/deleted/unreadable gitlinks.

    Unknown child state stays represented by the gitlink. It cannot be made
    complete by declaring one convenient child file.
    """
    before = gitlinks(root, tree)
    current = gitlinks(root)
    answer = set(changed)
    for path in before.keys() | current.keys():
        # Coalesce only registered gitlink aliases. Ordinary untracked
        # directory summaries retain Git's trailing slash for other gates.
        if path + "/" in answer:
            answer.remove(path + "/")
            answer.add(path)
        old = before.get(path)
        child = os.path.join(root, path)
        if not os.path.exists(os.path.join(child, ".git")):
            if old != current.get(path) or path in changed:
                answer.add(path)
            continue
        try:
            head = _git(child, "rev-parse", "HEAD").strip()
            references = sorted({ref for ref in (old, current.get(path), head) if ref})
            children = set() if old else _initial_files(child)
            nested_links = set(gitlinks(child))
            for reference in references:
                children.update(_child_changes(child, reference))
                if not old:
                    children.update(_initial_files(child, reference))
                nested_links.update(gitlinks(child, reference))
            for nested in nested_links:
                if nested + "/" in children:
                    children.remove(nested + "/")
                    children.add(nested)
        except (OSError, ValueError, subprocess.SubprocessError):
            answer.add(path)
            continue
        if current.get(path) == old == head:
            answer.discard(path)
        else:
            answer.add(path)
        answer.update(f"{path}/{p}" for p in children)
    return answer


def scope_fingerprint(root: str, files: list[str], *, tree: str = "HEAD") -> str:
    """Bind declared child files to pointer, index and complete dirty inventory.

    This is used on both cache write and redemption. A new undeclared child,
    pointer move, staged change or nested edit invalidates the same proof.
    """
    current = gitlinks(root)
    previous = gitlinks(root, tree)
    links = {**previous, **current}
    if not links:
        return ""
    canonical = []
    for file in files:
        try:
            relative = os.path.relpath(os.path.abspath(os.path.join(root, file)), root)
        except ValueError:
            # An absolute file on another Windows drive cannot be in a local
            # submodule. Its ordinary file bytes are still hashed by the caller.
            continue
        canonical.append(os.path.normcase(relative).replace("\\", "/"))
    selected = [
        p
        for p in links
        if any(
            f == os.path.normcase(p).replace("\\", "/")
            or f.startswith(os.path.normcase(p).replace("\\", "/") + "/")
            for f in canonical
        )
    ]
    if not selected:
        return ""
    digest = hashlib.sha256()
    for path in sorted(selected):
        child = os.path.join(root, path)
        if not os.path.exists(os.path.join(child, ".git")):
            raise OSError(
                f"Submodule {path!r} checkout is unavailable; initialize it before verification"
            )
        head = _git(child, "rev-parse", "HEAD").strip()
        baseline = previous.get(path) or current[path]
        digest.update(f"{path}\0{current.get(path, 'deleted')}\0{baseline}\0{head}\0".encode())
        # Index bytes include staged pointer/file changes even if the working
        # file was restored. Content is streamed in full, including untracked.
        digest.update(_git(child, "ls-files", "--stage", "-z").encode())
        # A nested link can survive only in the owning index commit or child
        # HEAD after removal from another view. Bind all owning references,
        # otherwise moving that retained checkout leaves the proof unchanged.
        references = sorted({ref for ref in (baseline, current.get(path), head) if ref})
        changes: set[str] = set()
        nested_paths = set(gitlinks(child))
        for reference in references:
            changes.update(_child_changes(child, reference))
            nested_paths.update(gitlinks(child, reference))
        for rel in sorted(changes):
            digest.update(rel.encode() + b"\0")
            child_file = Path(child, rel)
            if child_file.is_symlink():
                digest.update(os.readlink(child_file).encode())
            elif child_file.is_file():
                with child_file.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(65536), b""):
                        digest.update(chunk)
            elif not child_file.exists():
                digest.update(b"deleted")
        for reference in references:
            nested = scope_fingerprint(child, sorted(nested_paths), tree=reference)
            digest.update(reference.encode() + b"\0" + nested.encode() + b"\0")
    return digest.hexdigest()


def restrict_changes(
    root: str, changed: set[str], paths: list[str], *, tree: str = "HEAD"
) -> set[str]:
    """Keep the caller's Git pathspec when expanding a restricted status.

    Git does not descend into gitlinks for a descendant pathspec. Ask each
    selected child with its relative pathspec, using Git itself for matching.
    Retain the owning baseline: a deletion committed inside the child is
    still a parent change until that parent's recorded pointer is committed.
    Git resolves case-insensitive literal prefixes. Unresolved prefix magic
    raises an inspection error instead of proving a clean descendant scope.
    """
    selected = set(
        _git(
            root, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", *paths
        ).split("\0")
    )
    try:
        selected.update(
            _git(
                root,
                "diff",
                "--name-only",
                "--no-renames",
                "-z",
                "--ignore-submodules=none",
                tree,
                "--",
                *paths,
            ).split("\0")
        )
    except OSError:
        if tree != "HEAD":
            raise
        _require_unborn_head(root)
    current = gitlinks(root)
    before = gitlinks(root, tree)
    for link in current.keys() | before.keys():
        children = {p[len(link) + 1 :] for p in changed if p.startswith(link + "/")}
        if link not in changed and not children:
            continue
        child_paths = []
        included = link in selected
        excluded_link = False
        unresolved_positive = unresolved_exclusion = False
        if included:
            child_paths.append(".")
        for raw in paths:
            magic, body = "", raw.replace("\\", "/")
            if body.startswith(":(") and ")" in body:
                end = body.index(")") + 1
                magic, body = body[:end], body[end:]
            elif body.startswith(":"):
                end = 1
                short = set()
                while end < len(body) and body[end] in "/!^":
                    short.add("top" if body[end] == "/" else "exclude")
                    end += 1
                if short:
                    magic = ":(" + ",".join(sorted(short)) + ")"
                    body = body[end + int(body[end : end + 1] == ":") :]
            if os.path.isabs(body):
                body = os.path.relpath(body, root).replace("\\", "/")
            while body.startswith("./"):
                body = body[2:]
            excluded = magic and ("exclude" in magic or magic in {":!", ":^"})
            flags = magic[2:-1].split(",") if magic.startswith(":(") else []
            parts = body.rstrip("/").split("/")
            depth = len(link.split("/"))
            prefix = "/".join(parts[:depth])
            unresolved = (
                body.startswith(":")
                or bool(set(flags) - {"icase", "exclude", "top", "literal", "glob"})
                or ("literal" not in flags and any(char in prefix for char in "*?["))
            )
            if unresolved:
                unresolved_positive = unresolved_positive or not excluded
                unresolved_exclusion = unresolved_exclusion or bool(excluded)
                continue
            if "icase" in flags:
                positive = ":(" + ",".join(flag for flag in flags if flag != "exclude") + ")"
                args = ("ls-files", "--cached", "-z", "--", positive + prefix)
                try:
                    matches = _git(root, args[0], "--with-tree=" + tree, *args[1:])
                except OSError:
                    if tree != "HEAD":
                        raise
                    _require_unborn_head(root)
                    matches = _git(root, *args)
                if link not in matches.split("\0"):
                    continue
                if len(parts) <= depth:
                    child_paths.append(magic + ".")
                    excluded_link = excluded_link or bool(excluded)
                else:
                    child_paths.append(magic + "/".join(parts[depth:]))
                included = included or not excluded
                continue
            if excluded and (
                body.rstrip("/") in {"", ".", link} or link.startswith(body.rstrip("/") + "/")
            ):
                child_paths.append(magic + ".")
                excluded_link = True
            elif body.startswith(link + "/"):
                child_paths.append(magic + body[len(link) + 1 :])
                included = included or not excluded
            elif excluded and "/" not in body:
                child_paths.append(magic + body)
        # Exclusions cannot select a child outside all positive pathspecs.
        if excluded_link:
            continue
        if unresolved_positive or (included and unresolved_exclusion):
            raise OSError("Cannot resolve this gitlink pathspec prefix")
        if not included:
            continue
        if not os.path.exists(os.path.join(root, link, ".git")):
            if link in changed:
                raise OSError(f"Changed submodule {link!r} checkout is unavailable")
            continue
        references = {
            before.get(link),
            current.get(link),
            _git(os.path.join(root, link), "rev-parse", "HEAD").strip(),
        }
        for reference in sorted(ref for ref in references if ref):
            selected.update(
                f"{link}/{p}"
                for p in restrict_changes(
                    os.path.join(root, link),
                    children,
                    child_paths,
                    tree=reference,
                )
            )
    return changed & selected

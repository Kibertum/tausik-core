"""Scope deviations are advice except for explicitly protected inputs."""

from __future__ import annotations

from typing import Any, Mapping

from scope_acl import match_path
from workflow_policy import resolve_profile
from ide_utils import IDE_REGISTRY

PROTECTED = (
    ".git/",
    ".tausik/",
    ".github/workflows/",
    ".gitlab-ci.yml",
    ".env",
    ".env.*",
    "secrets/",
    "*.pem",
    "*.key",
    *(
        f"{entry['config_dir']}/{part}/"
        for entry in IDE_REGISTRY.values()
        for part in ("scripts", "mcp")
    ),
)


def decision(
    path: str, *, declared: list[str], config: Mapping[str, Any], explicit_empty: bool = False
) -> str:
    section = config.get("scope") or {}
    if not isinstance(section, dict):
        raise ValueError("scope must be an object")
    denied = section.get("denied_paths", [])
    protected = section.get("protected_paths", [])
    if not isinstance(denied, list) or not isinstance(protected, list):
        raise ValueError("scope denied_paths and protected_paths must be lists")
    if explicit_empty or match_path(path, denied):
        return "block"
    if match_path(path, declared):
        return "allow"
    if resolve_profile(config) == "strict" or match_path(path, [*PROTECTED, *protected]):
        return "block"
    return "warn"

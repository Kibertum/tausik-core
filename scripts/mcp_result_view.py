"""Bound model-facing MCP views without changing canonical task or gate evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from workflow_policy import config_for, review_routing_enabled

# UTF-8 bytes conservatively bound estimates from byte-based tokenizers, even
# for dense code and non-Latin text. No model-specific tokenizer or network.
COMPACT_BYTES = 4000
VERBOSE_BYTES = 10_000
PACKAGE_BYTES = 600
LIST_ROWS = 24
_TEXT_LISTS = frozenset(
    {
        "task_list",
        "session_list",
        "epic_list",
        "story_list",
        "memory_list",
        "decisions_list",
        "skill_list",
        "stack_list",
        "skill_repo_list",
    }
)
_JSON_LISTS = frozenset({"adapt_list", "actz_list", "at_list", "spec_list", "role_list"})
_LIST_KEYS = ("id", "slug", "name", "title", "status", "type")
_PROJECT_VIEWS = (
    _TEXT_LISTS | _JSON_LISTS | {"task_show", "task_start", "session_open", "gates_status"}
)
_VERBOSE = {"type": "boolean", "description": "Include the full result within the verbose budget."}
_NOTICE = "[truncated, use verbose=true or narrow filters for full output]"
_VERBOSE_NOTICE = "[truncated at the verbose limit, narrow filters or show an item for full output]"


def supports_view(name: str) -> bool:
    return name.startswith("tausik_") and name[7:] in _PROJECT_VIEWS


def add_verbose(schema: dict[str, Any]) -> dict[str, Any]:
    properties = schema.setdefault("properties", {})
    properties.setdefault("verbose", dict(_VERBOSE))
    return schema


def result_views_enabled(project_dir: str) -> bool:
    """The project opt-out and strict workflows keep legacy result contracts."""
    try:
        config = config_for(str(Path(project_dir) / ".tausik"))
        has_detailed_review_routing = review_routing_enabled(config)
    except (OSError, UnicodeError, ValueError):
        return False
    mcp = config.get("mcp")
    return not has_detailed_review_routing and not (
        isinstance(mcp, dict) and mcp.get("compact_tool_results") is False
    )


def validate_verbose(arguments: dict[str, Any]) -> None:
    if "verbose" in arguments and type(arguments["verbose"]) is not bool:
        raise ValueError("verbose must be a boolean")


def _json(body: Any) -> str:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def _bytes(text: str) -> int:
    return len(text.encode("utf-8"))


def _utf8_prefix(text: str, limit: int) -> str:
    return text.encode("utf-8")[:limit].decode("utf-8", errors="ignore")


def limit_text(body: str, maximum: int, *, notice: str = _NOTICE) -> str:
    """Retain a UTF-8 prefix, preferring a complete final line when possible."""
    if _bytes(body) <= maximum:
        return body
    prefix = _utf8_prefix(body, maximum - _bytes(notice) - 1).rstrip()
    line_prefix = prefix.rpartition("\n")[0]
    if _bytes(line_prefix) >= _bytes(prefix) * 0.8:
        prefix = line_prefix
    return prefix.rstrip() + "\n" + notice


def _rows(body: list[Any], compact: bool, maximum: int) -> tuple[str, str | None]:
    limit = min(len(body), LIST_ROWS) if compact else len(body)
    notice = _NOTICE if compact else _VERBOSE_NOTICE
    budget = maximum - _bytes(notice)
    result: list[str] = []
    used = 2
    for row in body[:limit]:
        if compact and isinstance(row, dict):
            fields = {k: row[k] for k in _LIST_KEYS if k in row}
            if fields:
                row = fields
        item = _json(row)
        cost = _bytes(item) + bool(result)
        if used + cost > budget:
            break
        result.append(item)
        used += cost
    return "[" + ",".join(result) + "]", notice if len(result) < len(body) else None


def _package_view(package: dict[str, Any]) -> dict[str, Any]:
    contract = package.get("required")
    if not isinstance(contract, dict) or package.get("overflow"):
        return package
    # Evidence and delivery have stronger contracts than this presentation.
    if package.get("evidence") or package.get("delivery") or contract.get("decisions"):
        return package
    route = contract.get("review_route") or {}
    if route.get("required"):
        return package
    required = {
        key: contract[key]
        for key in (
            "slug",
            "title",
            "status",
            "goal",
            "acceptance_criteria",
            "relevant_files",
            "scope",
            "scope_exclude",
            "scope_paths",
            "scope_tools",
        )
        if contract.get(key)
    }
    # Keep unique scope constraints. Relevant files already identify these paths.
    if required.get("scope_paths") == required.get("relevant_files"):
        required.pop("scope_paths", None)
    if match := next((step for step in (contract.get("plan") or []) if not step.get("done")), None):
        required["current_step"] = match
    brief: dict[str, Any] = {
        "projection": "brief",
        "required": required,
    }
    dead_ends = [
        item for item in package.get("relevant_memory", []) if item.get("type") == "dead_end"
    ]
    latest = max(dead_ends, key=lambda row: row.get("id") or 0, default=None)
    if latest:
        brief["dead_end"] = {"id": latest.get("id"), "title": latest.get("title")}
    return brief if _bytes(_json(brief)) <= PACKAGE_BYTES else package


def _gates_view(text: str) -> str:
    lines = text.splitlines()
    gates = [line.strip() for line in lines if line.strip().startswith(("[ON]", "[OFF]"))]
    if not gates:
        return text
    readiness = []
    for line in lines:
        trimmed = line.strip()
        if trimmed.startswith("QG-0 Readiness"):
            readiness.append(trimmed)
        elif trimmed.startswith("?"):
            heading, separator, slugs = trimmed.partition(":")
            if separator:
                examples = slugs.strip().split(", ")
                readiness.append(f"{heading}: {', '.join(examples[:3])}")
    return "\n".join(
        [
            "Quality gates",
            *gates,
            *readiness,
            "Use verbose=true for commands and readiness details.",
        ]
    )


def project_view(
    name: str,
    body: str,
    arguments: dict[str, Any],
    project_dir: str,
) -> tuple[str, str | None]:
    """Return display content and an optional separate truncation notice.

    Lifecycle and verification responses outside these explicit presentation
    routes must retain their exact reports, handles and failure semantics.
    """
    if not supports_view(name) or body.lstrip().startswith(("Error", "Refused")):
        return body, None
    kind = name[7:]
    if not result_views_enabled(project_dir):
        return body, None
    compact = arguments.get("verbose") is not True
    maximum = COMPACT_BYTES if compact else VERBOSE_BYTES
    if not compact and _bytes(body) <= maximum:
        return body, None
    if kind in _TEXT_LISTS:
        if compact and len(lines := body.splitlines()) > LIST_ROWS:
            body = "\n".join(lines[:LIST_ROWS]) + "\n" + _NOTICE
        return limit_text(body, maximum, notice=_NOTICE if compact else _VERBOSE_NOTICE), None
    if kind == "gates_status":
        return limit_text(
            _gates_view(body) if compact else body,
            maximum,
            notice=_NOTICE if compact else _VERBOSE_NOTICE,
        ), None
    if kind in _JSON_LISTS:
        try:
            rows = json.loads(body)
        except ValueError:
            return body, None
        if isinstance(rows, list):
            return _rows(rows, compact, maximum)
        return body, None
    if kind == "task_show" and arguments.get("mode") != "package":
        if arguments.get("packet") is not None:
            return body, None
        return limit_text(body, maximum, notice=_NOTICE if compact else _VERBOSE_NOTICE), None
    if not compact:
        return body, None
    try:
        value, end = json.JSONDecoder().raw_decode(body)
    except ValueError:
        return body, None
    suffix = body[end:]
    if not isinstance(value, dict):
        return body, None
    if kind == "session_open":
        handoff = value.get("handoff")
        if isinstance(handoff, dict) and "error" not in handoff:
            value["handoff"] = {
                k: handoff[k] for k in ("next_steps", "warnings", "_projection") if handoff.get(k)
            }
        tasks = value.get("tasks")
        if isinstance(tasks, dict):
            for key in ("active", "blocked"):
                if isinstance(rows := tasks.get(key), list) and len(rows) > LIST_ROWS:
                    tasks[key] = rows[:LIST_ROWS]
                    tasks[f"{key}_omitted"] = len(rows) - LIST_ROWS
        return _json(value) + suffix, None
    if kind == "task_show":
        return _json(_package_view(value)) + suffix, None
    context = value.get("context")
    if isinstance(context, dict):
        return _json({**value, "context": _package_view(context)}) + suffix, None
    return body, None

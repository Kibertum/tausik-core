"""Полные схемы — только у ядра; остальные выдаются по требованию.

ЗАМЕР, смена #275, по журналу .tausik/token_metrics.jsonl (единственный источник,
который пишет ИМЯ инструмента: в events `action='tool_use'` имени нет, `details`
пуст). 5782 вызова, из них с именем MCP — 75, то есть 1,3%; Bash — 4977, то есть
86%. Различных MCP-инструментов вызвано ШЕСТЬ из 147 объявленных.

СКОЛЬКО ЭТО СТОИТ — цифра уточнена и первая была завышена. Размер исходников
`tools*.py` даёт около 22 000 токенов, но там питоновский синтаксис и
комментарии; СЕРИАЛИЗОВАННЫЙ список, который уходит в запрос, — 14 317 токенов.
Меряется то, что посылается, а не то, что лежит на диске.

БАЗА ЗАМЕРА НАЗВАНА, а не умолчана: телеметрия ведётся с 07.09.2026, различных
смен в ней две. Вывод «шесть инструментов» опирается на два окна. Отношение
6 из 146 при 22 000 токенов статики не переворачивается ни при каком разумном
расширении базы, но список ядра ниже собран НЕ только по этим шести — иначе
первая же смена, позвавшая седьмой, заплатила бы лишним ходом.

ЧТО ИМЕННО УБИРАЕТСЯ. Не инструмент, а его СХЕМА. Имя и одна строка остаются в
списке, поэтому модель видит, что инструмент существует, и знает, где взять
описание. `call_tool` не тронут: скрытая схема не мешает вызову, а проверка
аргументов по-прежнему идёт по полному `TOOLS`. Это экономия контекста, а не
барьер, и путать их нельзя — ровно так же устроено `mcp_tool_scope`.

БЕЗ КОНФИГА ВЫКЛЮЧЕНО. Bootstrap включает флаг в порождённом проектном конфиге,
сохраняя явное `false`. Отсутствующий, повреждённый или нечитаемый конфиг не
может молча урезать поверхность: runtime возвращает полный список.

ЧЕГО ЗДЕСЬ НЕТ: просьбы к модели экономить. Меняется то, что посылает оснастка.
"""

from __future__ import annotations

import json
import logging
import os
from functools import lru_cache
from typing import Any

#: Ядро — полные схемы всегда. Собрано из трёх источников, и каждый назван:
#:
#:  * ЗАМЕРЕННЫЕ вызовы (шесть): task_log, memory_add, decide, session_handoff,
#:    session_end, session_start;
#:  * ПЕРВЫЙ ХОД — то, чем открывается смена и без чего агент не начнёт:
#:    session_open, status, task_list, task_next, task_show, update_claudemd;
#:  * ЖИЗНЕННЫЙ ЦИКЛ, на который опираются гейты: task_start, task_update,
#:    task_done, verify. Без них правило «нет кода без задачи» становится
#:    неисполнимым, и агент упирается в отказ, не имея чем его снять.
#:
#: Плюс поиск и знания — ими отвечают на вопрос «что тут уже известно», и
#: лишний ход за схемой здесь дороже самой схемы.
CORE_TOOLS: frozenset[str] = frozenset(
    {
        "tausik_session_open",
        "tausik_session_start",
        "tausik_session_end",
        "tausik_session_handoff",
        "tausik_status",
        "tausik_memory_brief",
        "tausik_task_list",
        "tausik_task_next",
        "tausik_task_show",
        "tausik_task_quick",
        "tausik_task_start",
        "tausik_task_step",
        "tausik_task_update",
        "tausik_task_done",
        "tausik_task_log",
        "tausik_verify",
        "tausik_search",
        "tausik_memory_add",
        "tausik_memory_search",
        "tausik_decide",
        "tausik_dead_end",
        "tausik_update_claudemd",
        "tausik_doctor",
        # Сам поиск схем — иначе выгруженное недостижимо.
        "tausik_tool_schema",
    }
)

#: Имя инструмента, которым добирают полную схему. Названо константой, потому
#: что оно попадает в текст указателя: строка «спроси где-нибудь» бесполезна.
SCHEMA_TOOL = "tausik_tool_schema"

#: Минимальная схема выгруженного инструмента. НЕ `properties: {}`: пустой
#: объект properties на Cursor читается как «аргументов нет» и гоняет агента
#: в --help-цикл. `additionalProperties` разрешает аргументы, чтобы прямой
#: вызов скрытого инструмента не отвергался валидатором хоста до нашего
#: `call_tool`. Полная схема — через `tausik_tool_schema(name=...)`.
_STUB_SCHEMA: dict[str, Any] = {"type": "object", "additionalProperties": True}


# Length is a guardrail for deferred tools. Lifecycle hints for core calls are
# curated so the short catalog still explains when and how to use them.
_KEEP_CHARS = 54
_COMPACT_DESCRIPTIONS = {
    "tausik_status": "Project status, active session time and epics.",
    "tausik_task_show": "Show a task or its context package.",
    "tausik_task_next": "Pick an unblocked task; with agent_id, claim and start it.",
    "tausik_task_done": "Complete a task (QG-2); report blockers and auto-close parents.",
    "tausik_task_log": "Append a timestamped progress note.",
    "tausik_task_quick": "Create a standalone task without a story.",
    "tausik_session_handoff": "Save a journal handoff with optional next steps and warnings.",
    "tausik_memory_search": "Search and rank project memories.",
    "tausik_search": "Search tasks, memory and decisions.",
    "tausik_dead_end": "Record a failed approach and its reason.",
    "tausik_update_claudemd": "Refresh the dynamic CLAUDE.md section.",
    "tausik_doctor": "Diagnose installation, services and config.",
    "tausik_memory_brief": "Budgeted memory-only playbook; does not start a session.",
    "tausik_verify": "Run gates, scoped with task_slug. Pass the single-use 1-hour verify_handle to task_done before changes.",
    "tausik_session_open": "Open a session with status, handoff, active tasks and self-check.",
    "tausik_tool_schema": "Get a deferred tool's full schema before calling it, or search tool names.",
}


def _short(description: str) -> str:
    """Keep the original discovery hint and avoid chopping its final word."""
    first = description.strip().partition("\n")[0]
    if len(first) <= _KEEP_CHARS:
        return first
    prefix, separator, _tail = first[: _KEEP_CHARS + 1].rpartition(" ")
    return prefix.rstrip(" ,;:-") if separator else first[:_KEEP_CHARS].rstrip()


def compact_tools(tools: list[dict]) -> list[dict]:
    """Shorten descriptions while retaining tool order and schema tiers."""
    out: list[dict] = []
    for tool in tools:
        name = tool.get("name", "")
        if name in CORE_TOOLS:
            short = _COMPACT_DESCRIPTIONS.get(name)
            out.append({**tool, "description": short} if short else tool)
            continue
        out.append(
            {
                "name": name,
                "description": _short(tool.get("description", "")),
                "inputSchema": dict(_STUB_SCHEMA),
            }
        )
    return out


@lru_cache(maxsize=32)
def _warn_full_catalog(config_path: str, reason: str) -> None:
    logging.getLogger(__name__).warning(
        "MCP compact tool list disabled (%s): %s. Serving the full catalog. "
        "Set mcp.compact_tool_list to a JSON boolean in the project config.",
        config_path,
        reason,
    )


def _feature_enabled(project_dir: str | None = None) -> bool:
    """Read an explicit JSON boolean. Legacy projects default to the full catalog."""
    from project_config import find_tausik_dir

    base = project_dir or find_tausik_dir()
    path = os.path.join(base, "config.json")
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except FileNotFoundError:
        _warn_full_catalog(path, "project config file is missing")
        return False
    except (OSError, ValueError):
        _warn_full_catalog(path, "project config could not be read as JSON")
        return False

    if not isinstance(cfg, dict):
        _warn_full_catalog(path, "project config must be a JSON object")
        return False
    node = cfg.get("mcp", {})
    if not isinstance(node, dict):
        _warn_full_catalog(path, "mcp must be a JSON object")
        return False
    value = node.get("compact_tool_list", False)
    if not isinstance(value, bool):
        _warn_full_catalog(path, "mcp.compact_tool_list must be a JSON boolean")
        return False
    return value


def apply_tiers(tools: list[dict]) -> list[dict]:
    """Точка входа сервера. Fail-open: при любой ошибке отдаёт список как есть."""
    try:
        return compact_tools(tools) if _feature_enabled() else tools
    except Exception:  # noqa: BLE001 — урезание не смеет уронить tools/list
        return tools


def schema_reply(tools: list[dict], name: str | None, query: str | None) -> str:
    """Ответ `tausik_tool_schema`: полные схемы по имени либо по подстроке.

    Отказ НАЗЫВАЕТ, чем его снять. Инструмент существует ровно затем, чтобы
    выгруженная схема была достижима; «не найдено» без подсказки вернуло бы
    агента к угадыванию аргументов, то есть к тому, от чего выгрузка и спасает.
    """
    if name:
        for tool in tools:
            if tool.get("name") == name:
                return json.dumps(tool, ensure_ascii=False, indent=2)
        near = [t["name"] for t in tools if name.strip("_") in t.get("name", "")][:8]
        hint = f" Похожие: {', '.join(near)}." if near else ""
        return f"Инструмента '{name}' нет.{hint} Перечень: {SCHEMA_TOOL}(query='')."
    needle = (query or "").lower()
    found = [t for t in tools if needle in t.get("name", "").lower()]
    if not needle:
        return json.dumps([t["name"] for t in tools], ensure_ascii=False)
    if not found:
        return f"По '{query}' ничего. Перечень имён: {SCHEMA_TOOL}(query='')."
    if len(found) > 6:
        return json.dumps([t["name"] for t in found], ensure_ascii=False)
    return json.dumps(found, ensure_ascii=False, indent=2)

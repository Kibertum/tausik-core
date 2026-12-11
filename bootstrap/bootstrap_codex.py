"""Codex scaffold with absolute hook commands and an explicit write adapter.

Hook configuration and binary symbols do not prove enforcement. Live host
checks must establish trust, dispatch, denial before mutation and allowed writes.
Codex patch payloads contain command text; Windows shell payloads can be named
Bash even for PowerShell. The adapter bridges the observed bounded forms to
shared task/scope gates and emits the native JSON permission decision.

Shared hooks come from build_hooks_dict; host-specific adaptation stays here.
Absolute paths avoid relying on another host's environment variables. Moving a
project requires bootstrap again. See the versioned live enforcement evidence.
"""

from __future__ import annotations

import json
import hashlib
import os
import shutil
from typing import Any

from bootstrap_codex_mcp import register_mcp_servers
from bootstrap_hooks import build_hooks_dict, deployed_hooks_dir
from hooks.codex_capability import (
    CAPABILITY_VERSION,
    CODEX_ADAPTERS_BY_ROLE,
    CODEX_SECURITY_ADAPTERS,
    serialize_hook_argv,
    split_hook_command,
)


class _HookCommand(str):
    """String command carrying build-time script identity for shared expansion."""

    def __new__(cls, value: str, script: str):
        instance = super().__new__(cls, value)
        instance.tausik_script = script
        return instance


#: Имя файла хуков у Codex — то, что ищет сам хост (строка `.codex/hooks` в бинаре).
HOOKS_FILE = "hooks.json"
CODEX_WRITE_ADAPTER = CODEX_ADAPTERS_BY_ROLE["write"]
CODEX_PREFLIGHT_POSTTOOL = CODEX_ADAPTERS_BY_ROLE["posttool"]
CODEX_WRITE_MATCHER = ""
CODEX_CAPABILITY_VERSION = CAPABILITY_VERSION
CODEX_CAPABILITY_FILE = "tausik-capability.json"

# The native adapter owns these guards in one process. Advisory subprocesses
# add launch/trust cost on every call without enforcing a product contract.
CODEX_REDUNDANT_HOOKS = frozenset(
    {
        "task_gate.py",
        "scope_write_gate.py",
        "bash_write_gate.py",
        "tool_choice_nudge.py",
        "windows_shell_hygiene.py",
        "tool_output_truncation_nudge.py",
        "can_stop_gate.py",
        "keyword_detector.py",
        "user_prompt_submit.py",
        "posttool_usage.py",
        "task_call_counter.py",
        "activity_event.py",
    }
)

#: Ключи, которые Codex мог положить в тот же файл сам и которые не наши. Всё,
#: кроме `hooks`, переживает перезапись побайтово: генератор владеет одним ключом.
_OWNED_KEY = "hooks"


def _fallback_python() -> str:
    """Абсолютный путь к интерпретатору, либо голое имя, если найти нечем.

    Голое `python` оставлено последним средством, а не первым выбором: Codex
    запускает хук сам, и хост, стартовавший из графической оболочки, не обязан
    передать ему PATH — тогда хук не запустится, а на диске всё выглядит верно.
    Ровно этот класс отказа модуль и чинит.
    """
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found:
            return os.path.abspath(found)
    return "python"


def _python_executable(venv_python: str | None) -> str:
    return os.path.abspath(venv_python).replace("\\", "/") if venv_python else _fallback_python()


def build_codex_hooks(
    target_dir: str,
    venv_python: str | None = None,
    governance_profile: str = "full",
) -> dict[str, Any]:
    """Блок `hooks` для Codex: тот же набор, что у Claude, но путями с диска.

    `target_dir` — каталог профиля (`<проект>/.codex`), куда bootstrap уже
    скопировал `scripts/hooks`. Путь берётся у `deployed_hooks_dir`, то есть у
    того же, кто эти файлы туда кладёт: собственное представление о том, где они
    лежат, — это второй источник правды, а модуль существует потому, что первый
    никто не проверял.
    """
    hooks_dir = os.path.abspath(deployed_hooks_dir(target_dir)).replace("\\", "/")
    python_exe = _python_executable(venv_python)

    def _serialized_hook(script: str, *args: str, tolerate_failure: bool = False) -> str:
        # -X utf8 по той же причине, что и у остальных хостов: хук запускается
        # напрямую, а не через обёртку CLI, и не наследует её PYTHONUTF8.
        argv = [python_exe, "-X", "utf8", f"{hooks_dir}/{script}", *args]
        command = serialize_hook_argv(argv)
        rendered = command + (" 2>&1 || true" if tolerate_failure else "")
        return _HookCommand(rendered, script)

    def _hook_cmd(script: str, suffix: str = "") -> str:
        if not suffix:
            return _serialized_hook(script)
        if suffix == " --auto --record 2>&1 || true":
            return _serialized_hook(script, "--auto", "--record", tolerate_failure=True)
        raise ValueError(f"unsupported Codex hook suffix: {suffix}")

    hooks = build_hooks_dict(_hook_cmd, governance_profile)
    for event, entries in hooks.items():
        for entry in entries:
            entry["hooks"] = [
                hook
                for hook in entry.get("hooks", [])
                if hook["command"].tausik_script not in CODEX_REDUNDANT_HOOKS
            ]
        hooks[event] = [entry for entry in entries if entry["hooks"]]
    for entry in hooks.get("SessionStart", []):
        for hook in entry.get("hooks", []):
            argv = split_hook_command(str(hook.get("command", "")))
            if os.path.basename(argv[3]) == "session_start.py":
                hook["command"] = _serialized_hook("session_start.py", "--trusted-host", "codex")
    for event, script in (
        ("UserPromptSubmit", "user_prompt_submit.py"),
        ("Stop", "can_stop_gate.py"),
    ):
        for entry in hooks.get(event, []):
            for hook in entry.get("hooks", []):
                argv = split_hook_command(str(hook.get("command", "")))
                if os.path.basename(argv[3]) == script:
                    hook["command"] = _serialized_hook(script, "--trusted-host", "codex")
    # Live 0.153.4 payloads differ from Claude's canonical Write/PowerShell shapes.
    # Keep shared registrations intact and add one narrowly scoped adapter.
    if governance_profile == "full":
        project = os.path.dirname(os.path.abspath(target_dir)).replace("\\", "/")
        hooks["PreToolUse"].append(
            {
                "matcher": CODEX_WRITE_MATCHER,
                "hooks": [
                    {
                        "type": "command",
                        "command": _serialized_hook(CODEX_WRITE_ADAPTER, "--project", project),
                        "timeout": 10,
                    }
                ],
            }
        )
        hooks["PostToolUse"].append(
            {
                "matcher": "",
                "hooks": [
                    {
                        "type": "command",
                        "command": _serialized_hook("codex_observer.py", "--project", project),
                        "timeout": 3,
                    }
                ],
            }
        )
        hooks["PostToolUse"].append(
            {
                "matcher": CODEX_WRITE_MATCHER,
                "hooks": [
                    {
                        "type": "command",
                        "command": _serialized_hook(CODEX_PREFLIGHT_POSTTOOL, "--project", project),
                        "timeout": 10,
                    }
                ],
            }
        )
    return hooks


def _load_existing(path: str) -> dict[str, Any]:
    """Прочитать существующий hooks.json. Испорченный файл ЗАМЕНЯЕТСЯ с оглаской.

    Молча заменить — значит унести чужие ключи без следа; уронить bootstrap —
    значит оставить хост без единого гейта из-за одной битой скобки. Оглашение
    выбрано третьим: так же поступает генератор OpenCode с `opencode.json`.
    """
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            loaded = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        print(f"  WARNING: {path} нечитаем ({e}) — файл заменяется. Ключи из него потеряны.")
        return {}
    if not isinstance(loaded, dict):
        print(f"  WARNING: {path} не JSON-объект — файл заменяется.")
        return {}
    return loaded


def generate_codex_hooks(
    project_dir: str,
    target_dir: str,
    venv_python: str | None = None,
    governance_profile: str = "full",
) -> str:
    """Записать `<проект>/.codex/hooks.json`. Возвращает путь.

    Наш ключ ровно один — `hooks`; всё остальное, что Codex или пользователь
    положили в файл, переносится без изменений. Идемпотентность здесь по
    ЗАМЕЩЕНИЮ ключа, а не по дописыванию: набор хуков — это снимок текущего
    объявления, и дописывание растило бы его с каждым прогоном.
    """
    os.makedirs(target_dir, exist_ok=True)
    path = os.path.join(target_dir, HOOKS_FILE)
    document = _load_existing(path)
    document[_OWNED_KEY] = build_codex_hooks(target_dir, venv_python, governance_profile)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(document, fh, indent=2, ensure_ascii=False)
    manifest_path = os.path.join(target_dir, CODEX_CAPABILITY_FILE)
    hooks_dir = deployed_hooks_dir(target_dir)
    adapters = {}
    for name in CODEX_SECURITY_ADAPTERS:
        adapter = os.path.join(hooks_dir, name)
        if os.path.isfile(adapter):
            with open(adapter, "rb") as fh:
                adapters[name] = hashlib.sha256(fh.read()).hexdigest()
    if set(adapters) == set(CODEX_SECURITY_ADAPTERS):
        with open(manifest_path, "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "capability_version": CODEX_CAPABILITY_VERSION,
                    "mcp_transport_modes": ["direct", "functions.exec"],
                    "python_executable": _python_executable(venv_python),
                    "adapters": adapters,
                },
                fh,
                indent=2,
                sort_keys=True,
            )
    elif os.path.exists(manifest_path):
        os.remove(manifest_path)
    return path


def scaffold_codex(
    project_dir: str,
    target_dir: str,
    venv_python: str | None = None,
    lib_dir: str | None = None,
    governance_profile: str = "full",
) -> None:
    """Точка входа ветки `--ide codex` в `bootstrap.run_for_ide`.

    AGENTS.md здесь НЕ генерируется: его пишет общий шаг `generate_agents_md`
    для каждого хоста, кроме OpenCode, и Codex читает именно его (строка
    `AGENTS.md` есть в бинаре). Дублировать значило бы иметь два места, где
    правила расходятся.
    """
    path = generate_codex_hooks(project_dir, target_dir, venv_python, governance_profile)
    count = sum(
        len(entries)
        for entries in build_codex_hooks(target_dir, venv_python, governance_profile).values()
    )
    print(f"  Codex hooks: {count} matcher(s) → {os.path.relpath(path, project_dir)}")
    print(
        "  Native Codex trust is separate: changed hook hashes need review in the host. "
        "Use scripts/codex_host_probe.py with the exact host executable to inspect readiness."
    )

    config_path, servers = register_mcp_servers(
        project_dir, target_dir, venv_python, lib_dir, governance_profile
    )
    where = os.path.relpath(config_path, project_dir)
    if servers:
        print(f"  Codex MCP: {servers} server(s) → {where}")
    else:
        # Ноль — не отказ: блок уже там от прошлого прогона. Сказать «0» без
        # объяснения значило бы отправить читателя искать поломку, которой нет.
        print(f"  Codex MCP: уже зарегистрированы в {where}")

"""Хуки Codex обязаны СРАБАТЫВАТЬ, а не выглядеть подключёнными.

ЧТО БЫЛО НАЙДЕНО (смена #241). В проекте лежал `.codex/hooks.json` — не наш,
bootstrap его не создавал, потому что `codex` отсутствовал в `SCAFFOLD_IDES`.
Двадцать четыре команды, и каждая вида
``python -X utf8 ${CLAUDE_PROJECT_DIR}/.claude/scripts/hooks/<имя>.py``.

Строки `CLAUDE_PROJECT_DIR` в бинаре Codex НЕТ — проверено там же, где найдено
наличие `hooks.json`, `PreToolUse` и `permissionDecision`. Переменная
раскрывается в пустоту, путь становится `/.claude/scripts/hooks/task_gate.py` и
не находится. Под Codex молча не работал ни один гейт: ни Rule 1, ни ACL области,
ни firewall, ни сканер секретов.

ПОЭТОМУ ГЛАВНЫЙ ТЕСТ ФАЙЛА — `TestНиОднойНераскрываемойПеременной`, и он
проверяет ОТСУТСТВИЕ, а не наличие. Проверка «файл сгенерирован» была зелёной и
на сломанном файле: он тоже существовал, тоже был валидным JSON и тоже
перечислял все тринадцать гейтов. Отличало его ровно одно — команды не
запускались.

ВТОРАЯ ПОЛОВИНА — ОДИН ИСТОЧНИК НАБОРА. Хосты расходятся не сразу: хук,
добавленный одному, отсутствует у другого несколько релизов, и обнаруживается
это на чужой машине. Поэтому набор берётся из `build_hooks_dict`, а тест
краснеет, если у claude появился хук, которого нет у codex.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[1]
for _sub in ("scripts", "bootstrap"):
    if str(_REPO / _sub) not in sys.path:
        sys.path.insert(0, str(_REPO / _sub))

import bootstrap_codex  # noqa: E402
import gate_doc_coverage  # noqa: E402
import release_qualification_v2  # noqa: E402
import hooks.codex_capability as codex_capability  # noqa: E402
from bootstrap_config import IDE_DIRS, SCAFFOLD_IDES  # noqa: E402
from hooks.codex_capability import (  # noqa: E402
    CAPABILITY_VERSION,
    CODEX_ADAPTERS_BY_ROLE,
    CODEX_HOOK_EVENTS_BY_ROLE,
    CODEX_SECURITY_ADAPTERS,
    exact_hook_command,
    serialize_hook_argv,
    split_hook_command,
)

CROSSCUTTING_SCOPE = ["bootstrap/"]

#: Живой развёрнутый профиль. Он и есть предмет: дефект был не в том, что
#: генератор пишет плохо, а в том, что на диске лежал файл, который никто не
#: генерировал и никто не проверял.
_LIVE = _REPO / ".codex" / "hooks.json"


def test_security_projection_has_one_capability_contract():
    expected = set(CODEX_SECURITY_ADAPTERS)
    assert set(CODEX_HOOK_EVENTS_BY_ROLE) == set(CODEX_ADAPTERS_BY_ROLE) - {"composite"}
    assert bootstrap_codex.CODEX_CAPABILITY_VERSION == CAPABILITY_VERSION
    assert gate_doc_coverage._CODEX_PROJECTION_ADAPTERS == expected
    assert {
        path.removeprefix("scripts/hooks/") for path in release_qualification_v2.PROJECTION_PATHS
    } == expected


def test_capability_manifest_follows_a_changed_adapter_contract(monkeypatch):
    base = {
        "capability_version": CAPABILITY_VERSION,
        "mcp_transport_modes": ["direct", "functions.exec"],
        "python_executable": sys.executable,
        "adapters": {name: "0" * 64 for name in CODEX_SECURITY_ADAPTERS},
    }
    assert codex_capability.manifest_error(base) is None

    extended = (*CODEX_SECURITY_ADAPTERS, "synthetic_security_gate.py")
    monkeypatch.setattr(codex_capability, "CODEX_SECURITY_ADAPTERS", extended)
    assert codex_capability.manifest_error(base) == "adapter manifest is invalid"
    base["adapters"]["synthetic_security_gate.py"] = "0" * 64
    assert codex_capability.manifest_error(base) is None

    del base["adapters"][CODEX_SECURITY_ADAPTERS[0]]
    assert codex_capability.manifest_error(base) == "adapter manifest is invalid"


def test_capability_writer_requires_every_adapter_in_a_changed_contract(tmp_path, monkeypatch):
    target = tmp_path / ".codex"
    hooks = target / "scripts" / "hooks"
    hooks.mkdir(parents=True)
    for name in CODEX_SECURITY_ADAPTERS:
        (hooks / name).write_text(name, encoding="utf-8")

    synthetic = "synthetic_security_gate.py"
    monkeypatch.setattr(
        bootstrap_codex, "CODEX_SECURITY_ADAPTERS", (*CODEX_SECURITY_ADAPTERS, synthetic)
    )
    bootstrap_codex.generate_codex_hooks(str(tmp_path), str(target), sys.executable)
    manifest = target / "tausik-capability.json"
    assert not manifest.exists()

    (hooks / synthetic).write_text(synthetic, encoding="utf-8")
    bootstrap_codex.generate_codex_hooks(str(tmp_path), str(target), sys.executable)
    assert set(json.loads(manifest.read_text(encoding="utf-8"))["adapters"]) == {
        *CODEX_SECURITY_ADAPTERS,
        synthetic,
    }


def _commands(document: dict) -> list[str]:
    return [
        hook["command"]
        for groups in document.get("hooks", {}).values()
        for entry in groups
        for hook in entry.get("hooks", [])
    ]


def test_codex_bootstrap_separates_chat_completion_from_security(tmp_path):
    hooks = bootstrap_codex.build_codex_hooks(str(tmp_path / ".codex"))
    stops = [_script_of(hook["command"]) for entry in hooks["Stop"] for hook in entry["hooks"]]
    assert not any(Path(path).name == "keyword_detector.py" for path in stops)
    assert not any(Path(path).name == "can_stop_gate.py" for path in stops)
    assert "can_stop_gate.py" not in CODEX_SECURITY_ADAPTERS
    assert "codex_write_gate.py" in CODEX_SECURITY_ADAPTERS
    assert "memory_preflight_posttool.py" in CODEX_SECURITY_ADAPTERS
    assert hooks["PreToolUse"] and hooks["PostToolUse"]


def _script_of(command: str) -> str:
    """Путь к скрипту из строки команды `<python> -X utf8 <script> [аргументы]`.

    Берётся токен ПОСЛЕ `utf8`, а не последний: у части хуков есть аргументы и
    оболочечный хвост (`--auto --record 2>&1 || true`), и «последний токен»
    указал бы на слово `true`.
    """
    clean = command.removesuffix(" 2>&1 || true")
    return split_hook_command(clean)[3]


@pytest.fixture(scope="module")
def live() -> dict:
    if not _LIVE.is_file():
        pytest.skip("профиль .codex не развёрнут в этом дереве")
    return json.loads(_LIVE.read_text(encoding="utf-8"))


class TestCodexЭтоЦельПервогоКласса:
    """AC-1. Членство в списке — обещание, и оно подкреплено генератором."""

    def test_у_него_есть_каталог_профиля(self):
        assert IDE_DIRS["codex"] == ".codex"

    def test_членство_подкреплено_генератором(self):
        """Ровно та ошибка, на которой обжёгся opencode: документация называла
        его поддержанным, пока генератора не было.

        Само членство в SCAFFOLD_IDES проверяет `test_ide_single_source`, один
        параметризованный тест на все такие хосты; здесь — вторая половина
        обещания, ради которой этот файл и написан.
        """
        assert "codex" in SCAFFOLD_IDES
        assert callable(bootstrap_codex.scaffold_codex)
        source = (_REPO / "bootstrap" / "bootstrap.py").read_text(encoding="utf-8")
        assert 'elif ide == "codex":' in source, "ветка не подключена к run_for_ide"
        assert "scaffold_codex(" in source


class TestНиОднойНераскрываемойПеременной:
    """ГЛАВНЫЙ ТЕСТ ФАЙЛА. Проверяется ОТСУТСТВИЕ: сломанный файл был валидным
    JSON, перечислял все гейты и не запускал ни одного."""

    def test_в_живом_профиле_нет_подстановок(self, live):
        offenders = [c for c in _commands(live) if "${" in c or "%" in c.split()[0]]
        assert not offenders, (
            "команда хука содержит подстановку, которую Codex не раскрывает — "
            "в его бинаре нет ни CLAUDE_PROJECT_DIR, ни CODEX_PROJECT_ROOT, ни "
            "workspaceFolder, и хук молча не запустится:\n  " + "\n  ".join(offenders[:3])
        )

    def test_в_свежесгенерированном_тоже_нет(self, tmp_path):
        built = bootstrap_codex.build_codex_hooks(str(tmp_path / ".codex"))
        assert not [c for c in _commands({"hooks": built}) if "${" in c]

    def test_paths_with_spaces_and_shell_metacharacters_launch_and_validate(self, tmp_path):
        project = tmp_path / "Codex %TAUSIK_EXPANSION% $() `x` & O'Brien (Project)"
        target = project / ".codex"
        runner = Path(sys.executable)
        deployed = target / "scripts" / "hooks"
        deployed.mkdir(parents=True)
        for script_name in (
            "session_start.py",
            "codex_observer.py",
            "codex_write_gate.py",
            "memory_preflight_posttool.py",
        ):
            (deployed / script_name).write_text(
                "import sys\nprint('launched ' + ' '.join(sys.argv[1:]))\n", encoding="utf-8"
            )

        hooks = bootstrap_codex.build_codex_hooks(str(target), str(runner))
        cases = [
            ("SessionStart", "session_start.py", False),
            ("PostToolUse", "codex_observer.py", True),
            ("PreToolUse", "codex_write_gate.py", True),
            ("PostToolUse", "memory_preflight_posttool.py", True),
        ]
        for event, script_name, expects_project in cases:
            command = next(
                hook["command"]
                for entry in hooks[event]
                for hook in entry["hooks"]
                if Path(split_hook_command(hook["command"])[3]).name == script_name
            )
            script = target / "scripts" / "hooks" / script_name
            assert exact_hook_command(command, str(script), str(project), str(runner))
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
                env={**os.environ, "TAUSIK_EXPANSION": "EXPANDED"},
            )
            assert result.returncode == 0
            assert "launched" in result.stdout
            assert "EXPANDED" not in result.stdout
            if expects_project:
                assert str(project).replace("\\", "/") in result.stdout.replace("\\", "/")

    @pytest.mark.parametrize("platform", ["nt", "posix"])
    def test_serializer_and_attestation_share_platform_grammar(self, platform, tmp_path):
        argv = [
            str(tmp_path / "Runtime With Spaces" / "python"),
            "-X",
            "utf8",
            str(tmp_path / "O'Brien & Hooks" / "gate.py"),
            "--project",
            str(tmp_path / "Project %NAME% $() `x` & O'Brien (One)"),
        ]
        command = serialize_hook_argv(argv, platform=platform)
        assert split_hook_command(command, platform=platform) == argv
        assert exact_hook_command(command, argv[3], argv[5], argv[0], platform=platform)

    def test_проверка_поймала_бы_сломанный_файл(self):
        """Отрицательная половина: та же проверка на ТОМ САМОМ содержимом,
        которое лежало на диске. Без неё зелёный тест ничего не значит."""
        broken = {
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "Write",
                        "hooks": [
                            {
                                "type": "command",
                                "command": "python -X utf8 ${CLAUDE_PROJECT_DIR}/.claude/scripts/hooks/task_gate.py",
                            }
                        ],
                    }
                ]
            }
        }
        assert [c for c in _commands(broken) if "${" in c]


class TestКаждыйПутьСуществует:
    """AC-2. Существование проверяется на ЖИВОМ дереве: во временном каталоге
    скриптов нет по построению, и там проверка была бы бессодержательной."""

    def test_интерпретатор_и_скрипт_на_месте(self, live):
        missing = [s for s in (_script_of(c) for c in _commands(live)) if not Path(s).is_file()]
        assert not missing, "хук указывает на несуществующий файл:\n  " + "\n  ".join(missing)

    def test_путей_действительно_много(self, live):
        """Предпосылка: пустой список прошёл бы проверку выше молча."""
        assert len(_commands(live)) >= 20


class TestНаборОдинНаДваХоста:
    """AC-5. Хосты расходятся не сразу, а через несколько релизов — и
    обнаруживается это на чужой машине."""

    def test_codex_повторяет_набор_claude_событие_в_событие(self, tmp_path):
        from bootstrap_hooks import build_hooks_dict

        reference = build_hooks_dict(lambda script, suffix="": f"X/{script}{suffix}")
        codex = bootstrap_codex.build_codex_hooks(str(tmp_path / ".codex"))
        assert set(codex) == set(reference), "у codex не тот набор СОБЫТИЙ, что у claude"
        for event in reference:
            shared = (
                codex[event][:-2]
                if event == "PostToolUse"
                else (codex[event][:-1] if event == "PreToolUse" else codex[event])
            )
            expected = [
                entry.get("matcher")
                for entry in reference[event]
                if any(
                    Path(hook["command"].split()[0]).name
                    not in bootstrap_codex.CODEX_REDUNDANT_HOOKS
                    for hook in entry["hooks"]
                )
            ]
            assert [e.get("matcher") for e in shared] == expected
        adapter = codex["PreToolUse"][-1]
        assert adapter["matcher"] == ""
        assert Path(split_hook_command(adapter["hooks"][0]["command"])[3]).name == (
            "codex_write_gate.py"
        )
        post_adapter = codex["PostToolUse"][-1]
        assert post_adapter["matcher"] == ""
        post_argv = split_hook_command(post_adapter["hooks"][0]["command"])
        assert Path(post_argv[3]).name == "memory_preflight_posttool.py"
        assert "--project" in post_argv

    def test_каждое_событие_поддержано_хостом(self, live):
        """Хук на событие, которого у хоста нет, — не ложь, но и не гейт.
        Список проверен по бинарю Codex в смене #241."""
        supported = {
            "PreToolUse",
            "PostToolUse",
            "SessionStart",
            "SessionEnd",
            "UserPromptSubmit",
            "Stop",
            "PreCompact",
            "Notification",
            "SubagentStop",
        }
        assert set(live["hooks"]) <= supported


class TestПовторныйПрогонИЧужиеКлючи:
    """AC-4. Идемпотентность по ЗАМЕЩЕНИЮ ключа: набор хуков — снимок текущего
    объявления, и дописывание растило бы его с каждым прогоном."""

    def test_два_прогона_дают_один_файл(self, tmp_path):
        target = tmp_path / ".codex"
        first = Path(bootstrap_codex.generate_codex_hooks(str(tmp_path), str(target)))
        content = first.read_text(encoding="utf-8")
        bootstrap_codex.generate_codex_hooks(str(tmp_path), str(target))
        assert first.read_text(encoding="utf-8") == content

    def test_чужие_ключи_переживают_перезапись(self, tmp_path):
        target = tmp_path / ".codex"
        target.mkdir()
        path = target / "hooks.json"
        path.write_text(
            json.dumps({"hooks": {}, "чужое": {"ключ": 1}, "second": "值"}, ensure_ascii=False),
            encoding="utf-8",
        )
        bootstrap_codex.generate_codex_hooks(str(tmp_path), str(target))
        after = json.loads(path.read_text(encoding="utf-8"))
        assert after["чужое"] == {"ключ": 1}
        assert after["second"] == "值"
        assert after["hooks"], "наш ключ не записан"

    def test_испорченный_файл_заменяется_а_не_роняет_bootstrap(self, tmp_path, capsys):
        """Уронить bootstrap значило бы оставить хост без единого гейта из-за
        одной битой скобки; заменить молча — унести чужие ключи без следа."""
        target = tmp_path / ".codex"
        target.mkdir()
        (target / "hooks.json").write_text("{не json", encoding="utf-8")
        bootstrap_codex.generate_codex_hooks(str(tmp_path), str(target))
        assert "WARNING" in capsys.readouterr().out
        assert json.loads((target / "hooks.json").read_text(encoding="utf-8"))["hooks"]

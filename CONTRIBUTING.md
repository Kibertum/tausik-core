# Contributing to TAUSIK

**English** | [Русский](#участие-в-разработке-tausik)

TAUSIK keeps task intent, real verification and project memory above the chosen
coding agent. In 1.18, standard is the default. Strict SENAR procedures and signed
audit evidence are explicit options; see [workflow](docs/en/workflow.md).

## Set up the repository

Use Python 3.11+ and Git. Bootstrap provisions isolated MCP dependencies; the core
CLI uses the standard library. Select the host you actually use:

```sh
git clone https://github.com/Kibertum/tausik-core
cd tausik-core
python bootstrap/bootstrap.py --ide codex --init
python -m pip install -c ci-constraints.txt pytest pytest-xdist ruff mypy PyYAML
```

Use `--ide claude`, `cursor`, `qwen`, `kilo`, `opencode` or `all` as appropriate.
Reload the host after bootstrap. Install development tools in your development
environment. For full CI parity, also follow the pinned dependency lists used by
[the test workflow](.github/workflows/tests.yml). Missing optional dependencies
can skip tests; a skip is not proof that the corresponding behavior passed.

## Make a change

1. Define a task with goal, acceptance criteria and constraints, then start it.
2. Edit source in `scripts/`, `bootstrap/` or `harness/`; preserve unrelated work.
3. Run focused behavioral checks while working. Record useful failures and decisions.
4. Run final verification and record AC evidence before closing the task.
5. Commit and publish within the owner's authorization; do not skip hooks.

A small task can use a two-line contract. Standard does not require a reviewer,
signing key, manual verification handle, estimation ceremony or a rollback field
for every change. Related scope expansion warns; protected paths remain guarded.

## Check the result

```sh
pytest tests/test_local_verification.py -q -n0
ruff check scripts/ bootstrap/
python scripts/audit_pytest_dedupe.py
.tausik/tausik verify --task my-change
```

On Windows use `.tausik/tausik.cmd`. The default pytest configuration excludes
slow tests and uses xdist. For the complete suite, including slow tests:

```sh
pytest tests/ -m '' -n auto
```

After runtime-source changes, rerun bootstrap before testing the deployed CLI or
MCP server. Existing server processes keep imported modules; use a fresh process.

Test changed behavior and meaningful failures. Reuse existing coverage and
parametrize input matrices. Avoid duplicate tests, trivial import/getter tests
and mock-only checks. Documentation changes need relevant link, consistency and
build checks rather than tests that repeat wording. Follow
[testing principles](docs/en/testing-principles.md).

## Documentation and website

- Maintain current English and Russian guides together in `docs/en` and `docs/ru`.
- Preserve historical release notes and dated measurements as historical records.
- Regenerate navigation with `python scripts/doc_map.py --write`.
- Regenerate documented constants with `python scripts/gen_doc_constants.py`.
- The website is a separate repository. Synchronize its public guides from an
  immutable core documentation revision.

## Source boundaries

The CLI calls the service; the backend owns database writes. Do not write project
state directly with SQL. Code and comments are in English. Use type hints at public
boundaries and follow the configured lint, formatting and gate settings.

See [architecture](docs/en/architecture.md), [agent onboarding](AGENTS.md) and
[known limitations](docs/en/known-limitations.md). Contributions use the
[Apache License 2.0](LICENSE).

---

# Участие в разработке TAUSIK

TAUSIK сохраняет цель задачи, реальные проверки и память проекта поверх выбранного
агента. В 1.18 по умолчанию действует standard. Подробные процедуры SENAR и
подписанный аудит включаются явно; см. [рабочий цикл](docs/ru/workflow.md).

## Настройка

Нужны Python 3.11+ и Git. Bootstrap создаёт изолированное окружение для MCP;
ядро CLI использует стандартную библиотеку. Выберите используемый хост:

```sh
git clone https://github.com/Kibertum/tausik-core
cd tausik-core
python bootstrap/bootstrap.py --ide codex --init
python -m pip install -c ci-constraints.txt pytest pytest-xdist ruff mypy PyYAML
```

Вместо codex можно выбрать claude, cursor, qwen, kilo, opencode или all.
После bootstrap перезагрузите хост. Dev-инструменты устанавливайте в окружение
разработки. Для совпадения с CI используйте также закреплённые списки зависимостей
из [test workflow](.github/workflows/tests.yml). Пропуск из-за отсутствующей
опциональной зависимости не означает прохождение соответствующей проверки.

## Изменение

1. Задайте цель, критерии готовности и ограничения, затем начните задачу.
2. Правьте исходники в `scripts/`, `bootstrap/` или `harness/`; сохраняйте чужую работу.
3. Во время реализации выполняйте сфокусированные проверки и фиксируйте полезные тупики.
4. Перед закрытием выполните финальную верификацию и запишите доказательства по AC.
5. Коммитьте и публикуйте в пределах разрешения владельца; не пропускайте хуки.

Маленькой задаче достаточно контракта в пару строк. Standard не требует ревьюера,
ключа, ручного handle, церемонии оценки или поля rollback для каждого изменения.
Связанный выход за scope вызывает предупреждение; защищённые пути остаются под контролем.

## Проверки

```sh
pytest tests/test_local_verification.py -q -n0
ruff check scripts/ bootstrap/
python scripts/audit_pytest_dedupe.py
.tausik/tausik verify --task my-change
```

В Windows используйте `.tausik/tausik.cmd`. По умолчанию pytest исключает slow-тесты
и использует xdist. Полный набор, включая slow: `pytest tests/ -m '' -n auto`.
После изменения runtime-исходников повторите bootstrap. Для CLI/MCP используйте
свежий процесс: работающий сервер хранит импортированные модули.

Проверяйте поведение и значимые ошибки. Используйте существующее покрытие и
параметризацию вместо дубликатов, тривиальных проверок импорта и mock-only тестов.
Для документации нужны проверки ссылок, согласованности и сборки, а не тесты,
повторяющие формулировки. См. [принципы тестирования](docs/ru/testing-principles.md).

## Документация и границы

Обновляйте `docs/en` и `docs/ru` вместе. Исторические release notes и замеры
сохраняйте как исторические записи. Навигация: `python scripts/doc_map.py --write`;
константы: `python scripts/gen_doc_constants.py`. Сайт живёт в отдельном репозитории
и синхронизирует публичные руководства из неизменяемой ревизии ядра.

CLI вызывает сервис; БД изменяет backend. Не пишите состояние проекта прямым SQL.
Код и комментарии — на английском. Соблюдайте настроенные lint, форматирование и
гейты. См. [архитектуру](docs/ru/architecture.md), [AGENTS.md](AGENTS.md) и
[ограничения](docs/ru/known-limitations.md). Вклад распространяется по
[Apache License 2.0](LICENSE).

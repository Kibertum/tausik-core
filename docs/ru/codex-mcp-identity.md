# Восстановление MCP identity Codex

[English](../en/codex-mcp-identity.md) | **Русский**

<!-- doc-map: reader=user; zone=quality -->

`IDENTITY_MISSING` означает, что MCP-вызов не получил действующую correlation
из доверенного PreToolUse. Установленные hooks, доверие проекту и зелёный doctor
не доказывают, что host исполняет hooks и применяет `updatedInput`.

## Проверка реального host

Проверьте журнал именно того проекта и host, где возникает отказ.
SessionStart должен реально выполнить `session_start.py --trusted-host codex`.
Вызовите literal `functions.exec` и сопоставьте его с реальным PreToolUse:
имя инструмента, форма входа, код завершения launcher и JSON-выход.

```javascript
const result = await tools.mcp__tausik_project__tausik_session_open({});
text(result);
```

Адаптер принимает внешние имена `exec`, `functions.exec`, `functions__exec`;
код передаётся строкой либо единственным текстовым полем `code`, `input`,
`source` или `command`. При прямой передаче вложенного MCP tool требуется
объект его аргументов. Проверьте применение `hookSpecificOutput.updatedInput`
к отправленному запросу. Не переносите correlation в модельный вызов или журнал.

[Протокол Codex](https://learn.chatgpt.com/docs/hooks) описывает JSON на stdin
и применение updatedInput, включая code-mode. Наличие контракта не доказывает
его поддержку конкретной сборкой расширения. Нет hook event — отказ до адаптера;
не запускается launcher — проверьте Python и путь; корректный rewrite отброшен —
host несовместим с этим transport. Одна ошибка missing correlation не различает этапы.

## Проверенные версии

После обновления воспроизведён общий механизм отказа: Codex 0.174.0 и бинарь
расширения VS Code 0.171.0-alpha.13 через нативный `hooks/list` показывали
25 untrusted hooks из 28 при исправной статической установке. Изменение
исполняемых файлов сбрасывает доверие к их hash. Новый чат это не исправляет.

В 1.18.1 профиль сокращён до 23 hook-команд. Диагностика использует точный
бинарь того host, в котором возникла ошибка:

```powershell
python .tausik-lib/scripts/codex_host_probe.py --codex 'C:/path/to/host/codex.exe' --project "$PWD"
# Явный review проверенных исходников через штатный API Codex:
python .tausik-lib/scripts/codex_host_probe.py --codex 'C:/path/to/host/codex.exe' --project "$PWD" --approve-project-hooks
```

Review разрешает только точные команды генератора с интерпретатором проекта
и deployed-скриптами, совпадающими с исходниками. Чужие команды, keys и
изменённые копии отклоняются. Команда не создаёт thread, lease или correlation.
При необходимости передайте `--cwd` с точным написанием cwd из host-потока.

После review оба проверенных бинаря показывали 23 trusted hooks из 23.
В новых реальных потоках прошли literal `functions.exec` session_open,
status и self_check; процессы MCP были свежими, без module drift.
Разрешения на MCP tools — отдельная настройка host. В headless-тестах были
разрешены только явно перечисленные операции при сохранённых lease и guards.

Бинарь 0.177.0-alpha.2.1 из исходного сообщения здесь недоступен. Его точный
отказ и прямой transport нельзя считать проверенными по этим результатам.
Прямой MCP проверяйте отдельно только в host, который его предоставляет.

Регрессионные тесты запускают реальный адаптер, передают его выход MCP handler
и отклоняют отсутствующие hooks или отброшенный rewrite. Windows-тест исполняет
сгенерированный PowerShell launcher из пути с пробелами. Это проверка протокола,
а не сертификация недоступной сборки VS Code. Минимальная совместимая версия
этими результатами не установлена.

## Сокращённый профиль hooks Codex

Bootstrap убирает отдельные task/scope/shell guard: `codex_write_gate` исполняет
их в одном процессе для native edit, patch и shell. Secret, firewall, push
и memory guards сохраняют свои регистрации. Убраны три advisory-процесса:
выбор инструментов, shell hygiene и сокращение вывода. Другие hosts сохраняют
свои объявления hooks.

Codex не устанавливает неиспользуемый `can_stop_gate` и advisory UserPromptSubmit.
Capability v6 аттестует SessionStart вместо prompt advisory. Политика Stop Cursor
сохраняется. Удаление лишней записи в БД устраняет IntegrityError на вводе человека.

SessionStart выдаёт authority и обязательный контракт без дополнительного CLI
статуса, пересборки skills или запуска RAG. Bootstrap отвечает за развёртывание,
`tausik_session_open` загружает состояние по запросу.

Usage, activity и task counters записываются одной транзакцией `codex_observer`:
бюджет работы одна секунда при timeout host три секунды. Повторные invocation ID
дедуплицируются в ограниченном окне. Блокировка БД или ошибка counter откатывает
всю запись и не блокирует результат инструмента. Задача определяется lease
вызывающего потока; неоднозначная активность не начисляется всем активным задачам.
Строгий аудит memory-preflight остаётся отдельным защищённым hook.

## CLI и обновление consumer

Если hooks не исполняются или host отбрасывает `updatedInput`, MCP mutations
недоступны. Используйте штатный CLI из доверенного рабочего host или терминала
владельца. CLI сохраняет QG-0, scope и Verify-First; его успех не является
восстановлением MCP identity. Не пишите в БД напрямую и не подставляйте correlation.
Используйте реальный slug и объявленный scope своего проекта:

```powershell
.tausik\tausik.cmd task show fix-codex-live-mcp-identity --package
.tausik\tausik.cmd task start fix-codex-live-mcp-identity
.tausik\tausik.cmd task log fix-codex-live-mcp-identity 'Investigating the host identity path'
.tausik\tausik.cmd verify --task fix-codex-live-mcp-identity
# Только после успешного verify и записи доказательств всех AC:
.tausik\tausik.cmd task done fix-codex-live-mcp-identity --ac-verified
```

После получения исправленного `.tausik-lib`:

```powershell
.tausik\venv\Scripts\python.exe .tausik-lib\bootstrap\bootstrap.py --ide codex
.tausik\tausik.cmd doctor
```

Затем проверьте нативное доверие, перезапустите MCP и повторите реальный вызов.
Повтор bootstrap и новые чаты без наблюдения нового результата не являются ремонтом.

## Среда гейтов проверяется отдельно

Bootstrap устанавливает MCP runtime. При заданных `testing.roots` pytest должен
импортироваться именно из `.tausik/venv`; плагины и linters устанавливаются
по зависимостям consumer-проекта. Системный pytest не заменяет этот runner.
Проверьте `.tausik\venv\Scripts\python.exe -m pytest --version` и
`.tausik\venv\Scripts\python.exe -m ruff --version`, если эти гейты настроены.
Успешная проверка Python/MCP не заменяет verify.

Полный протокол и разбор этапов: [English](../en/codex-mcp-identity.md).

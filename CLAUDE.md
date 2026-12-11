# CLAUDE.md

TAUSIK: цель, критерии, ограничения → `task start` → реализация → реальные проверки → `task done --ac-verified`.

- `standard` по умолчанию; L2/L3 и подписи включаются явно. Связанный scope предупреждает; CI, секреты и служебные пути защищены.
- MCP-first; при недоступном или устаревшем MCP используй CLI. Меняй исходники; deployed-копии обновляет bootstrap. Service проверяет, backend пишет DB.
- Проверяй поведение без дублей и mock-only тестов. Быстрые проверки не заменяют финальные. Пиши код и комментарии на английском (решение #404).
- Решения и тупики сохраняй в памяти проекта. Commit/push/publication выполняй в рамках уже данного разрешения.
- Время сессии — сигнал, не ворота: сохрани контекст при приближении лимита.

What belongs here: только краткие правила и указатели; обновление — `docs/ru/claude-md-guide.md`.
Контракт и необязательная estimation в tool calls: `docs/ru/agent-contract.md`. Процесс: `docs/ru/workflow.md`.
Ограничения: `docs/ru/known-limitations.md`. Тесты: `docs/ru/testing-principles.md`.
Стек расширяется через `custom_stacks`; filesize — рекомендация (500 строк), детали в конфигурации.
Историческая декларация strict: TAUSIK conforms to SENAR v1.5 Core, self-declared, as of 2026-09-23. Она не распространяется автоматически на standard.

## Компакция

Сохрани активную задачу и slug, scope и квитанцию verify (локальную запись в standard), замеры сессии с числами, отменённые правила, запреты владельца и открытые развилки.

## Answer shape

- Use user's language.
- SHAPE, omit empty: done → verified by → left → your call.
- PROSE (no ASD-STE100 claim): name actor/action; active voice if natural; one action/sentence; one term/concept; short paragraphs.
- BYTE-EXACT: code, shell commands, tool output, file paths, error messages; FULL: acceptance-criteria evidence, decisions, SPEC/ADAPT, task logs, handoffs.
- EXCEPTIONS: explanation asked; destructive action; 3 failed debug turns → assumption + question; ambiguity → one question; rule deletes answer itself.
- Steps: numbered, one action each, last ≤2 min; ≤5/group unless more needed; tangent last; estimate if useful.
- PRE-SEND: delete announcements, recaps, side branches, empty hedges; first line = next action; last = current state.

## Test discipline

File changes alone do not require tests. Reuse behavioral coverage; remove redundant existence, wording/count, import-only and mock-only checks. Preserve security and public contracts. Details: `docs/en/testing-principles.md`.


<!-- DYNAMIC:START -->
<!-- DYNAMIC:END -->

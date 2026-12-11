<p align="center"><img src="assets/tausik-logo.png" width="120" alt="TAUSIK"></p>

# TAUSIK Documentation / Документация TAUSIK

TAUSIK is an engineering governance framework for AI coding agents. In 1.18 standard is the default: a short task contract, real final checks and project memory across sessions. Read more in the [main README](../README.md).

**Start here:** [Quick Start](en/quickstart.md) -> [Workflow](en/workflow.md) -> [Verification](en/verification.md) -> [Skills](en/skills.md) -> then explore topics you need.

## English

### Getting started

**Three entry pages, one per reader** — start with the one that describes you: [you use TAUSIK](en/start-here-user.md) · [you are an agent working through it](en/start-here-agent.md) · [you are changing TAUSIK itself](en/start-here-maintainer.md). The full register of pages, with the reader and the zone each one declares, is the [documentation map](_generated/doc-map.md).

| Document | Audience |
|----------|----------|
| **[Quick Start](en/quickstart.md)** | First setup — 10-15 minutes |
| **[Agent quickstart](en/agent-quickstart.md)** | For the AI agent: connect on its host, check, the cycle as exact calls with the refusals it will see |
| **[What is SENAR?](en/senar.md)** | The methodology behind TAUSIK |
| **[Workflow](en/workflow.md)** | A typical day with TAUSIK |
| **[Upgrade](en/upgrade.md)** | Migrating between TAUSIK versions |

### Core surface

| Document | Audience |
|----------|----------|
| **[Skills](en/skills.md)** | What the agent can do |
| **[Hooks](en/hooks.md)** | Real-time enforcement: blockers, firewall, drift guards |
| **[Known limitations](en/known-limitations.md)** | What is NOT guaranteed: deliberate gaps with their reason, open defects, out of scope |
| **[Agent contract](en/agent-contract.md)** | The extended agent reference: QG-2 mechanics, estimation, Rule 4/7, stacks |
| **[CLI Commands](en/cli.md)** | Full terminal command reference |
| **[MCP Tools](en/mcp.md)** | 152 tools for the AI agent |
| **[Artifact graph](en/graph.md)** | What changes with what, and on what evidence |
| **[Symbol index](en/symbol-index.md)** | A definition, its file:line and callers, in one call |
| **[Architecture](en/architecture.md)** | How the framework works inside |
| **[2.0 package layout](en/package-layout-2.0.md)** | Why `scripts/` is flat today and how it will become packages |
| **[Roles](en/roles.md)** | Free-text roles (developer, qa, architect…) |
| **[Stacks](en/stacks.md)** | Tech stacks and stack-scoped gates |

### Quality & verification

| Document | Audience |
|----------|----------|
| **[Verification](en/verification.md)** | Default local records, work checks and final Done Gate |
| **[Verification records](en/receipts.md)** | Local evidence and optional signed audit |
| **[Verify glossary](en/verify-glossary.md)** | Opt-out vs bypass vs test shim — single terminology |
| **[Testing principles](en/testing-principles.md)** | When to add tests, scoped pytest, anti-patterns |
| **[Doctor](en/doctor.md)** | Health-check command — venv + DB + drift + gates |
| **[Dev doc checks](en/dev-doc-checks.md)** | Doc-constants drift + audit scripts how-to |

### Configuration

| Document | Audience |
|----------|----------|
| **[Configuration](en/configuration.md)** | `.tausik/config.json` keys, defaults, validation |
| **[Customization](en/customization.md)** | Custom stacks, gates, skill repos |
| **[Environment](en/environment.md)** | Environment variables and CI integration |
| **[Permissions](en/permissions.md)** | Permission allowlists and tool gates |
| **[Model providers](en/model-providers.md)** | Multi-model routing (Haiku/Sonnet/Opus, GigaCode/Qwen) |

### IDE integration & skills

| Document | Audience |
|----------|----------|
| **[Adding New IDE](en/adding-new-ide.md)** | How to add IDE support |
| **[Vendor Skills](en/vendor-skills.md)** | External skill packages |
| **[Skill Adaptation](en/skill-adaptation.md)** | Adapt any skill repo for TAUSIK |
| **[Skill ecosystem](en/skill-ecosystem.md)** | Repo skills: install/activate flow + risks |
| **[Skill profiles](en/skill-profiles.md)** | Multi-model variants (frontmatter + variants/) |
| **[CLAUDE.md guide](en/claude-md-guide.md)** | Anatomy of CLAUDE.md (static + dynamic blocks) |

### Memory & shared store

| Document | Audience |
|----------|----------|
| **[Memory merge guidelines](en/memory-merge-guidelines.md)** | When to merge entries vs add new |

### Sessions & lifecycle

| Document | Audience |
|----------|----------|
| **[Session active time](en/session-active-time.md)** | Gap-based tracking, idle threshold, retro recompute |
| **[Task archive spec](en/task-archive-spec.md)** | Read-only archive of old done tasks (design) |

### Security

| Document | Audience |
|----------|----------|
| **[Security](en/security.md)** | Threat model and protection rules |
| **[Security checklist](en/security-checklist.md)** | OWASP-aligned review checklist |

### Reference

| Document | Audience |
|----------|----------|
| **[Troubleshooting](en/troubleshooting.md)** | Common issues and resolutions |
| **[SENAR compliance matrix](en/senar-compliance-matrix.md)** | Rule-by-rule SENAR coverage |
| **[RENAR 1.1 changes](en/renar-11-deltas.md)** | What TAUSIK did with each of the 20 changes of RENAR 1.1 |
| **[Severity scale](en/severity-scale.md)** | CRITICAL/HIGH/MEDIUM/LOW of review findings, who assigns them (SENAR 1.5 §10.15(f)) |
| **[i18n strategy](en/i18n-strategy.md)** | Bilingual EN/RU localization approach |

### Internal agent specs *(EN only)*

These are agent-facing specifications consumed by AI assistants — not user-facing documentation. RU mirrors are not produced.

| Document | Audience |
|----------|----------|
| **[Skill spec](en/skill-spec.md)** | Formal skill contract (frontmatter, output shape) |
| **[Skill patterns](en/skill-patterns.md)** | Cross-skill helper patterns |
| **[Plan review](en/plan-review.md)** | `/plan` review heuristics |
| **[Plan stacks](en/plan-stacks.md)** | Stack-detection logic for `/plan` |
| **[AT generation procedure](en/at-generation-procedure.md)** | RENAR §8A: how an acceptance test is produced |

## Русский

**Начните здесь:** [Быстрый старт](ru/quickstart.md) -> [Что такое SENAR?](ru/senar.md) -> [Рабочий процесс](ru/workflow.md) -> [Навыки](ru/skills.md) -> далее по необходимости.

### Начало работы

**Три страницы входа, по одной на читателя** — начните с той, что описывает вас: [вы пользуетесь TAUSIK](ru/start-here-user.md) · [вы агент, работающий через него](ru/start-here-agent.md) · [вы меняете сам TAUSIK](ru/start-here-maintainer.md). Полный реестр страниц с читателем и зоной у каждой — [карта документации](_generated/doc-map.md).

| Документ | Для кого |
|----------|----------|
| **[Быстрый старт](ru/quickstart.md)** | Первое знакомство — 10-15 минут |
| **[Быстрый старт для агента](ru/agent-quickstart.md)** | Для ИИ-агента: подключение на своём хосте, проверка, цикл точными вызовами с отказами, которые он увидит |
| **[Что такое SENAR?](ru/senar.md)** | Методология за TAUSIK |
| **[Рабочий процесс](ru/workflow.md)** | Типичный день с TAUSIK |
| **[Обновление](ru/upgrade.md)** | Миграция между версиями TAUSIK |

### Основная поверхность

| Документ | Для кого |
|----------|----------|
| **[Навыки (Skills)](ru/skills.md)** | Что умеет AI-агент |
| **[Хуки (Hooks)](ru/hooks.md)** | Real-time контроль: блокировки, firewall, drift guards |
| **[Намеренные пробелы](ru/known-limitations.md)** | Что НЕ гарантировано: пробелы с названной причиной, открытые дефекты, вне области |
| **[Контракт агента](ru/agent-contract.md)** | Расширенная справка агента: механика QG-2, оценка, Rule 4/7, стеки |
| **[CLI-команды](ru/cli.md)** | Справочник команд терминала |
| **[MCP-инструменты](ru/mcp.md)** | 147 project-инструментов для AI-агента |
| **[Архитектура](ru/architecture.md)** | Как устроен фреймворк внутри |
| **[Пакетная архитектура 2.0](ru/package-layout-2.0.md)** | Почему `scripts/` плоский и как он станет пакетами |
| **[Роли](ru/roles.md)** | Free-text роли (developer, qa, architect…) |
| **[Стэки](ru/stacks.md)** | Технологические стэки и stack-scoped gates |

### Качество и верификация

| Документ | Для кого |
|----------|----------|
| **[Верификация](ru/verification.md)** | Локальные записи, рабочие проверки и финальный Done Gate |
| **[Записи проверок](ru/receipts.md)** | Локальные доказательства и опциональный подписанный аудит |
| **[Глоссарий verify](ru/verify-glossary.md)** | Opt-out, bypass и тестовый shim — единая терминология |
| **[Принципы тестирования](ru/testing-principles.md)** | Когда писать тесты, scoped pytest, анти-паттерны |
| **[Doctor](ru/doctor.md)** | Health-check: venv + DB + drift + gates |
| **[Dev doc checks](ru/dev-doc-checks.md)** | Doc-constants drift + audit скрипты |

### Конфигурация

| Документ | Для кого |
|----------|----------|
| **[Конфигурация](ru/configuration.md)** | `.tausik/config.json` ключи, defaults, валидация |
| **[Кастомизация](ru/customization.md)** | Custom stacks, gates, skill репозитории |
| **[Окружение](ru/environment.md)** | Переменные окружения и CI-интеграция |
| **[Разрешения](ru/permissions.md)** | Allowlist разрешений и tool gates |
| **[Поставщики моделей](ru/model-providers.md)** | Multi-model маршрутизация (Haiku/Sonnet/Opus, GigaCode/Qwen) |

### IDE-интеграция и скиллы

| Документ | Для кого |
|----------|----------|
| **[Добавление IDE](ru/adding-new-ide.md)** | Поддержка нового IDE |
| **[Внешние скиллы](ru/vendor-skills.md)** | Vendor-скиллы |
| **[Адаптация скиллов](ru/skill-adaptation.md)** | Как адаптировать скиллы под TAUSIK |
| **[Экосистема скиллов](ru/skill-ecosystem.md)** | Репо-скиллы: поток установки, риски |
| **[Профили скиллов](ru/skill-profiles.md)** | Multi-model варианты (frontmatter + variants/) |
| **[Гайд по CLAUDE.md](ru/claude-md-guide.md)** | Анатомия CLAUDE.md (static + dynamic блоки) |

### Память и общее хранилище

| Документ | Для кого |
|----------|----------|
| **[Память: merge vs новая запись](ru/memory-merge-guidelines.md)** | Редакция записей; граница публикации |

### Сессии и lifecycle

| Документ | Для кого |
|----------|----------|
| **[Active time сессии](ru/session-active-time.md)** | Gap-based tracking, idle threshold, retro recompute |
| **[Спека архива done-задач](ru/task-archive-spec.md)** | Read-only архив старых done (дизайн) |

### Безопасность

| Документ | Для кого |
|----------|----------|
| **[Безопасность](ru/security.md)** | Модель угроз и правила защиты |
| **[Чеклист безопасности](ru/security-checklist.md)** | OWASP-чеклист для ревью |

### Справочник

| Документ | Для кого |
|----------|----------|
| **[Troubleshooting](ru/troubleshooting.md)** | Типичные проблемы и решения |
| **[SENAR матрица](ru/senar-compliance-matrix.md)** | Rule-by-rule SENAR покрытие |
| **[Правки RENAR 1.1](ru/renar-11-deltas.md)** | Что TAUSIK сделал с каждой из 20 правок RENAR 1.1 |
| **[Шкала серьёзности](ru/severity-scale.md)** | CRITICAL/HIGH/MEDIUM/LOW находок ревью и кто их присваивает (SENAR 1.5 §10.15(f)) |
| **[Стратегия i18n](ru/i18n-strategy.md)** | Bilingual EN/RU локализация |

## Other

| Document | Description |
|----------|-------------|
| **[CHANGELOG](../CHANGELOG.md)** | Version history (EN) |
| **[CHANGELOG.ru](../CHANGELOG.ru.md)** | История версий (RU) |

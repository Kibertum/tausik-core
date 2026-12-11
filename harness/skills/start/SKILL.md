---
name: start
description: "Open the session and recover the selected task context."
context: inline
effort: medium
---

# /start — Recover project work

1. Call `tausik_session_open` once to load session, current tasks, handoff and runtime freshness.
2. Load the selected task with `tausik_task_show(mode=package)`.
3. Resume through `tausik_task_start` when work is authorized. Report only relevant remaining work or a concrete blocker.

Read additional history only when needed. Preserve the project's decisions and dead ends across harnesses.
For `workflow_profile=strict`, read `strict.md` for additional setup.

## Gotchas

- Do not restart an operation that is still running; observe or resume it.
- A stale MCP process needs refresh or the documented CLI fallback, not repeated calls to stale code.

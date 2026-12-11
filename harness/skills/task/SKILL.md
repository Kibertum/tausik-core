---
name: task
description: "Implement a task and prove its result with real checks."
context: inline
effort: medium
---

# /task — Deliver a verified change

1. Load `tausik_task_show` with `mode=package`, then call `tausik_task_start`.
2. Implement the goal. Run focused tests during work; use `verify --task <slug> --quick` for work checks.
3. When related files are needed, extend scope with `tausik_task_update(add_scope_paths=[...], scope_reason="...")`.
4. Record useful decisions, substantial progress and dead ends. Do not log every tool call.
5. Run `tausik_verify`, record AC evidence and close with `tausik_task_done(ac_verified=true)`.

Standard needs no L2/L3 record, signing key or manually copied verify handle.
Review critical changes when useful or requested. Use `/ship` when delivery includes a commit.
For `workflow_profile=strict`, read `strict.md` for the additional contract.

## Gotchas

- Quick checks cannot certify done. Run final verification before closure.
- A changed code/test/contract/check input invalidates the final result.
- CI, secrets, installed runtime paths and explicit exclusions remain protected.

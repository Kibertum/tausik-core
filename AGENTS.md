# AGENTS.md — AI Agent Onboarding

TAUSIK keeps task intent, real verification and project memory above the chosen harness.

## Work cycle

1. Use MCP first. Open with `tausik_session_open`; load `tausik_task_show(mode="package")`.
2. No code without a task: define goal, acceptance criteria and constraints, then `tausik_task_start`.
3. Implement and run focused checks. Record material decisions, progress and failed approaches.
4. Run `tausik_verify`; record AC evidence; close with `tausik_task_done(ac_verified=true)`.
5. Commit, push and publish within the owner's authorization. An earlier authorization remains valid.

`workflow_profile=standard` is the default. Related scope deviations warn; extend scope with
`add_scope_paths` and a short `scope_reason`. CI, secrets, installed runtime paths and explicit
exclusions stay protected. L2/L3 and signed receipts are optional. `strict` enables the additional
contract explicitly. Quick checks do not replace final verification.

## Core development

- Change source in `scripts/`, `harness/` and `bootstrap/`; use bootstrap to update deployed copies.
- After redeployment, use a fresh MCP process or the documented CLI fallback.
- The CLI calls the service; the backend owns DB writes. Do not write the DB directly.
- Test changed behavior, including meaningful failure cases. Parametrize input matrices; avoid
  duplicate, trivial and mock-only tests. Run `python scripts/audit_pytest_dedupe.py`.
- Code and comments are in English. Project knowledge goes to `tausik_memory_*`.
- Preserve unrelated edits and running operation identities. Save a handoff when context changes.

Use the owner's language. Lead with the outcome, evidence and remaining work.

On demand: [workflow](docs/en/workflow.md), [testing](docs/en/testing-principles.md),
[architecture](docs/en/architecture.md), [CLI](docs/en/cli.md),
[Windows shell](docs/en/windows-shell.md). Hosts without slash commands read
`harness/skills/<name>/SKILL.md`.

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


References: [limitations](docs/en/known-limitations.md), [MCP inventory](docs/en/mcp.md).

<!-- DYNAMIC:START -->
<!-- DYNAMIC:END -->

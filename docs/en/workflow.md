**English** | [Русский](../ru/workflow.md)

# Workflow

<!-- doc-map: reader=user; zone=getting-started -->

## Default workflow

The default `workflow_profile` is `standard`: define goal, acceptance criteria
and constraints; start the task; implement; run real checks; record acceptance
evidence; close. Plans, estimates, intermediate step evidence and external review
are optional. A large diff or absent impact metadata never silently enables strict.

Use `tausik verify --task <slug> --quick` during work. This skips preparation and
ceremony gates, retains focused configured checks and cannot certify completion.
Run `tausik verify --task <slug>` before done. The complete configured task check
set must pass; release qualification remains a separate whole-product check.
`task done --ac-verified` finds the local run automatically. It does not rerun
the heavy checks. Failed, missing, incomplete, foreign or stale evidence refuses
closure. Source, tests, contract and check configuration changes invalidate proof.

Related scope deviations warn. Extend the contract with MCP `add_scope_paths`
and `scope_reason`, or CLI `task update <slug> --add-scope-paths <paths>`.
CI, secrets, installed TAUSIK runtime paths and explicit deny lists still block.
Review security, DB migration, billing and infrastructure changes when warranted;
standard does not require L2/L3 or an L1 review record.

### Profiles and migration

| Setting | Meaning |
|---|---|
| `workflow_profile: light` | Minimal accompaniment; real completion checks remain mandatory |
| `workflow_profile: standard` | Default short contract, scope advice and local verification record |
| `workflow_profile: strict` | Explicit legacy enforcement and configured review routes |
| `audit.signed_receipts: true` | Optional signed verification for external audit |

An explicitly stored legacy `governance_profile: full` retains strict behavior
until the owner selects `workflow_profile: standard`. An absent legacy selector
uses standard. `memory-only` remains a separate backlog/memory footprint without
Done Gate; it is not the new light profile. Old tasks and signed receipts remain
readable. Profile changes do not erase or relabel historical failures.

Re-run bootstrap after changing the profile to refresh generated instructions.
Custom owner-authored instructions are preserved. Normal CLI and MCP share the
same policy; host adapters retain task binding and protected-action authorization.

## Strict profile reference

<details>
<summary>Show the explicit strict workflow</summary>


The detailed ceremony below describes the explicit strict workflow. Use the
default cycle above for light and standard.

TAUSIK is designed for pair work: the engineer writes in free form, the AI agent
interprets and executes. No special commands to memorize —
just describe what you want to do.

## Typical Work Day

### Morning: Starting Work

Write to the agent:

```
start working
```

The agent will open a session, show what was done last time, which tasks are in progress,
and suggest what to work on. If there are unfinished tasks — it will offer to continue.

### Working on a Task

For simple tasks — just say what needs to be done:

```
add dark theme to user settings
```

The agent will create a task, formulate acceptance criteria, and start working.

For complex tasks it's better to plan first:

```
let's plan the migration from REST to GraphQL
```

The agent will create a task with a detailed plan, break it into steps,
estimate complexity, and offer to begin.

### Review and Completion

When the work is done:

```
done, review and commit
```

The agent will check the code against a 28-point checklist, run tests and gates,
verify that all acceptance criteria are met, and offer to commit.

### End of Day

```
that's all for today
```

The agent will show the summary: what was done, how many tasks were closed, metrics.
It will save context for the next session — tomorrow you can continue from where you left off.

## Two Work Modes

### Quick (for small tasks)

```
Engineer: "start working"                → /start (opens session)
Engineer: "fix the JWT bug"              → /plan (creates task, plans)
Engineer: "done"                         → /ship (verifies, commits)
```

### Full (for complex tasks)

```
Engineer: "start"                        → /start (context, metrics)
Engineer: "plan the API refactoring"     → /plan (task + plan + AC)
Engineer: "go ahead"                     → /task (QG-0, begins work)
  ... work, progress, dead ends ...
Engineer: "review the code"              → /review (28-item checklist)
Engineer: "run tests"                    → /test
Engineer: "close and commit"             → /ship (QG-2, gates, commit)
Engineer: "that's all for today"         → /end (metrics, handoff)
```

## Quality Gates

TAUSIK automatically checks quality at two points:

**At task start (QG-0):**
- Task goal is formulated
- Acceptance criteria are recorded — and say something: templates (`<...>`, `[UPPER]`, `{{...}}`), an unexpanded `$(...)`, TODO/TBD, an empty table and "works as expected" are removed first; under 3 words of goal or 5 of criteria is refused
- **Blocks** if criteria don't include a negative scenario (error, failure, invalid input)
- Warns for security tasks (auth, payments, PII) without security criteria
- Warns if scope is not defined (what to change / what not to touch)
- In the full profile, atomically builds the self-contained bounded task package
  and binds its fingerprint only to the selecting thread's execution lease
  before activation; task start is also the bounded stale-package recovery route

**At task completion (QG-2):**
- Each acceptance criterion is verified with evidence
- All plan steps are completed
- Tests pass (pytest, ruff, and other gates per stack)
- Warns if knowledge is not documented

**During strict complex-task execution:**

- A plan step completes only with an immutable task-bound evidence reference:
  `reason:<seq>`, green `verify:<id>`, `decision:<id>`, or a content-addressed
  `artifact:sha256:<digest>`. The step transition and evidence row commit in
  one transaction; a task-log claim is not evidence.
- At the checkpoint-call threshold, normal mutation authority becomes a
  single-use recovery lease. It permits checkpoint persistence, structured
  blocking, decomposition, and exact action-bound reasoning only.
- Exhausting `call_budget` uses the same recovery state but cannot be reset by
  checkpoint or extended by an agent override. A recovery `task plan`
  atomically creates runnable child tasks, orders the parent after them, and
  parks the parent for owner resolution; otherwise wait for a trusted owner
  planning change.
- Successful recovery revokes the lease and invalidates the old package. A
  fresh thread resumes with `task start <slug> --package`.
- Generated handoff state includes the package fingerprint, first incomplete
  step, last verified evidence, pending requirement, and copy-ready resume
  action.

These gates cannot be bypassed — the agent cannot start work without a goal
and cannot close a task without verification.

Task closure also performs a non-blocking comment-history check. It compares
added lines with the persisted task-start snapshot, including intermediate
commits, staged and unstaged edits, untracked files, and renames. A missing or
unreadable snapshot is printed as **not checked**, never treated as clean.
Future `deadline`/`expiry` dates are not history only when the same comment has
machine-readable `owner=<id>` and `action=<verb>` markers; past dates remain
reportable. The check is item-level, so deleting an old reference cannot create
an allowance for a new one.

### Automatic versus forced review

`/ship` reads `review_route` from the task package. The canonical residual-
assurance dispatcher chooses depth from impact, profile requirements, and the
capabilities proved by passed non-skipped gates. It never chooses by stack name
or file extension. L1 uses profile checklists plus deterministic gates and zero
reviewers; L2 uses one focused fresh-context reviewer. Normal L3 opens one
bounded cohort: round 1 reviews the full task packet once and round 2 reviews
only prior-red or affected tasks. Unchanged green tasks carry forward. There is
no automatic round 3; a second red result requires an owner decision. Security,
governance, privileged,
destructive, and irreversible changes retain a hard L3 floor. The external
reviewer runs on the SAME model family as the author — one model family per
environment (1.11.6): pulling another family for review is prohibited, a
cross-family record is refused, and the route is never downgraded to dodge
that rule.

The issued packet is immutable and digest-bound. Record round 1 before repair;
after repair and fresh deterministic verification, `cohort-status` issues the
round-2 packet. The external reviewer has Read/Grep-only capabilities. A result
with `dependency_map_complete=false` is red even when it reports no critical or
high findings; incomplete validation cannot create a close receipt.

`/review` is a forced L3-deep audit outside that automatic budget. Its
multi-agent fan-out is used only when
the user explicitly requests the audit or configuration declares an extreme
hard floor. A measured-high closure can raise an earlier L1/L2 route to L3, so
`/ship` reloads the package before close. Lint and schema checks do not prove
behavior, idempotence, rollback, or postconditions.

### When Gates Block You

**QG-0 blocks task start:**
- Missing goal → add with `task update <slug> --goal "..."`
- Missing acceptance criteria → add with `task update <slug> --acceptance-criteria "..."`
- Goal or AC is a placeholder ("the acceptance criteria have 0 word(s) of substance") → write what is checked and how
- No negative scenario in AC → add a criterion like "Returns error on invalid input"
- A session above the advisory threshold is advice, not a refusal: save state with `/checkpoint` or hand off with `/end`
- Host-thread usage is separate from session time. Thresholds recommend a checkpoint by default and allow same-chat work. Only explicit `host_context_budget.enforcement="hard"` can refuse further work at the hard threshold. Missing native usage is unavailable, not a work blocker.

**QG-2 blocks task completion:**
- AC not verified → log evidence: `task log <slug> "AC verified: 1. ... ✓ 2. ... ✓"`
- Tests failing → fix the code, tests run automatically on next `task done`
- Plan steps incomplete → mark done with `task step <slug> <N>` or update the plan

The agent handles most of this automatically. If a gate blocks, it will tell you exactly what's missing and how to fix it.

## Hooks — Automatic Control

In addition to Quality Gates, TAUSIK uses Claude Code hooks for real-time control:

- **No code without a task** — attempting to edit a file without an active task is blocked
- **Dangerous command firewall** — `rm -rf`, `DROP TABLE`, `git reset --hard` are blocked
- **Git push only via /ship** — direct `git push` is blocked
- **Auto-format** — code is automatically formatted after each change (ruff, prettier, gofmt)

Details: **[Hooks](hooks.md)**

## Project Memory

TAUSIK saves knowledge between sessions. The agent automatically:

- **Records decisions** — why bcrypt was chosen over argon2
- **Documents dead ends** — what was tried and why it didn't work
- **Captures patterns** — API error format, naming conventions
- **Passes context** — handoff for the next session

This knowledge is loaded at every `/start` and `/task` — the agent doesn't repeat
mistakes from previous sessions.

## Metrics

TAUSIK automatically tracks:

| Metric | What It Shows |
|--------|---------------|
| Throughput | Tasks per session |
| FPSR | Percentage of tasks solved on the first attempt |
| DER | Percentage of tasks where a defect was later found |
| Dead End Rate | Share of dead ends relative to total tasks |
| Lead Time | Average time from creation to task closure |
| Cost per Task | Average time by complexity (simple/medium/complex) |

Metrics help understand: is the agent working efficiently, or spending time on retries?

## Multi-Agent Work

TAUSIK supports multiple AI agents working on the same project simultaneously:

- **Task claiming** — `task claim <slug>` locks a task to a specific agent. Other agents see it as taken and pick a different one. `task unclaim <slug>` releases the lock.
- **No conflicts** — each agent works on its own claimed task. `task next --agent <id>` atomically claims and starts the best available task.
- **Concurrent writes** — the SQLite database runs in WAL (Write-Ahead Logging) mode, so multiple agents can read and write without blocking each other.
- **Shared knowledge** — all agents share the same project memory, decisions, and dead ends. What one agent learns, others see immediately.

No special setup is needed. Just run multiple agent sessions in the same project directory.

## What's Next

- **[Hooks](hooks.md)** — automatic control: blocking, firewall, auto-format
- **[Skills](skills.md)** — full list of what the agent can do
- **[CLI Commands](cli.md)** — if you want to manage TAUSIK from the terminal
- **[Architecture](architecture.md)** — how the framework works internally
## Codex chat completion and authorization

Codex Stop does not force another model turn, require closure of an active task,
or infer permission to execute its plan from the wording of a question. The
compatibility `can_stop_gate.py --trusted-host codex` adapter returns no block;
bootstrap omits the phrase-based `keyword_detector.py` Stop hook. Stop is not a
required security capability. Open tasks and verification evidence remain in
the database when an answer ends.

PreToolUse execution leases, task/scope checks, protected-action memory preflight,
PostToolUse audit, QG-0 and QG-2 continue to enforce mutations and task closure.
An answer ending does not certify completion of an unfinished task.

Host context thresholds are advisory by default. Save a checkpoint when useful,
then continue the requested work. Only explicit project configuration
`host_context_budget.enforcement="hard"` makes the hard threshold refuse further
tool work and require a fresh thread. Missing native telemetry is reported as
unavailable and does not block work. Explicit task call budgets are unchanged.

</details>

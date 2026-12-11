# Context economy in 1.11

**English** | [Русский](../ru/context-economy.md)

<!-- doc-map: reader=maintainer; zone=reference -->

**Measurement boundary:** the dated 1.11 measurements below are historical, not a new 1.18 benchmark. Strict retains the detailed package declarations. In 1.18 light/standard need goal/AC/constraints; optional memory is trimmed to fit, and remaining package overflow is advisory. Explicit delivery budgets still apply.

TAUSIK now separates a small invariant contract from task-specific context.
New projects use `context_tier: minimal`; existing rules files remain untouched
until their owner regenerates or edits them.

Measured in this repository on 2026-10-01:

| Repeated source | Before | After | Change |
|---|---:|---:|---:|
| Root `AGENTS.md` static instructions | 17,078 B | 4,602 B | -73.1% |
| Claude SessionStart context | 8,670 B | 1,059 B | -87.8% |
| Generated rules (`standard` to measured `minimal`) | 15,533 B | about 6,000 B | about -61% |

The task package is loaded once when work starts rather than repeated as a
global rule. It contains the goal, every acceptance criterion, numbered plan
steps, stack, path and tool scope, rollback, call budget, assurance route, active decisions,
unresolved risk, and selected memory. Each selected memory carries bounded
inline content, revision, source hash, and provenance; it is never replaced by
an identifier alone. The exact canonical UTF-8 size includes metadata and uses
an inclusive ceiling.

Every full-profile start and resume builds and validates this package, including
plain CLI and MCP calls. `--package` selects the structured result; it is not an
enforcement switch:

```bash
.tausik/tausik task start <slug> --package
```

MCP uses `tausik_task_start(slug=..., package=true)`. The previous workflow was
`task_start` followed by `task_show(package)`: two model responses and two tool
calls on a successful start. The compound route is one response and one call.
QG-0, snapshot construction, revision compare-and-swap, byte validation,
activation, package persistence, and lease binding share one transaction. A
durable contract or selected-memory winner between snapshot and commit returns
`REVISION_CONFLICT`; one retry rebuilds from that winner. An oversized
package returns `PACKAGE_TOO_LARGE` with measured size, limit, and decomposition
guidance. Neither refusal activates the task or renews its lease.

For targeted recovery or a later refresh, use MCP `tausik_task_show` with
`mode=package`, or:

```bash
.tausik/tausik task show <slug> --package --max-bytes 16384
```

The package fingerprint changes when task intent, stack, path/tool scope, risk,
plan, active decisions, or selected-memory revisions change. It is attached
only to the execution lease of the thread that selected the task; co-active
threads keep independent bindings. A stale fingerprint blocks ordinary
mutations. MCP `tausik_task_start` and CLI `task start` are the recovery routes
that atomically rebuild the package and rebind exactly one still-live lease;
failure to bind that lease rolls the task transition back. Task-associated MCP
and CLI mutations must name the task bound to their thread. Renewal refuses an
unbound lease while work is active and preserves a current binding when
replacing an expired lease.
Project-level pooled verification (`--tasks`, `--story`, `--epic`, and the MCP
cohort/hierarchy routes) is not authorized by a task-bound lease; it requires a
project-level lease so one task cannot silently authorize writes attributed to
other tasks. CLI classification covers direct and Python entrypoints, ordinary
shell prefixes (including valued `env` options), and both `--flag value` and
`--flag=value` forms. Long-option abbreviations are rejected by the CLI, so the
hook and argparse share one exact grammar. Review-cohort mutations follow the
same project-level lease rule through CLI and MCP.
Persisted inline content remains readable if relevance retrieval is unavailable.
Stored metadata, byte count and fingerprint are revalidated on load.
Superseded decisions are excluded. Only complex rows marked by migration as
legacy receive compatibility defaults on their next governed start or resume;
new strict complex tasks must declare scope, rollback, assurance and call budget.

Codex native `turn_context` records observed in this environment expose no
tool-schema field or explicit `tools_deferred` signal. Tool-schema deferral is
therefore **unknown**. TAUSIK does not claim savings from schema deferral.

The project does control the surface its own MCP server advertises. On
2026-10-02, a fresh stdio process was measured before and after enabling the
existing `mcp.compact_tool_list` project flag. Both measurements used the same
147-tool `tools/list` response and minified UTF-8 JSON; source-file size and a
stale already-running MCP process were excluded.

| Eager project-controlled source | Before | After | Change |
|---|---:|---:|---:|
| `AGENTS.md` | 7,518 B | 7,518 B | 0 B |
| Canonical skill catalog (15 names + descriptions) | 1,249 B | 1,249 B | 0 B |
| MCP names | 3,974 B | 3,974 B | 0 B |
| MCP descriptions | 17,722 B | 11,897 B | -5,825 B |
| MCP schemas | 32,134 B | 17,145 B | -14,989 B |
| MCP JSON structure | 736 B | 736 B | 0 B |
| **Eager total** | **63,333 B** | **42,519 B** | **-32.9%** |

The rows are an exact non-overlapping partition: MCP field fragments plus JSON
structure add to the serialized list, while `AGENTS.md` and the skill catalog
are counted once. The 89,315 B of skill bodies are reachable on demand and are
reported separately, so they are not added to the eager total. Non-core tool
names and short descriptions remain visible; their complete descriptions and
schemas are retrieved by exact name through
`tausik_tool_schema(name=...)`. Core session, task, verification, memory,
search, doctor and recovery operations keep their complete eager definitions.
This deterministic server-side reduction does not change the earlier statement
about unknown native Codex schema accounting.

**Empty `properties: {}` is a defect when the tool needs arguments.** On Cursor
and similar hosts it reads as “no parameters”, which drives `--help` / arg-guess
loops. Non-core tools must not be “fixed” by eager-shipping every full schema:
that inflates the per-turn surface (~17× names-only vs full). The fix is a
non-empty stub (`additionalProperties: true`) plus on-demand
`tausik_tool_schema(name=...)`, with the `mcp_surface` ratchet capping growth.

The one-call count is deterministic on the shared Codex, Claude and GLM skill.
Live GLM quota and retry savings remain unmeasured until the release acceptance
run; TAUSIK does not translate the saved call into a token or subscription
quota claim. Retry cases and measurement boundaries are recorded in the
[1.11 compound workflow note](../ru/research/compound-workflow-111.md).

## Cursor: extra MCP servers tax the same plan

On Cursor, every enabled MCP server (project `.cursor/mcp.json`, user MCP, or
plugins) contributes tools to the per-turn advertise list. That cost sits on
the **same** Cursor subscription budget as TAUSIK. For focused memory-only
work, disable unused MCP in Cursor Settings → MCP or trim the project file —
not only `~/.cursor/mcp.json`. `tausik doctor` warns when non-TAUSIK servers
are present. TAUSIK cannot meter third-party MCP token use.

Rounds method and honesty rules for the memory-only playbook:
[Cursor economy baseline](cursor-economy-baseline.md).

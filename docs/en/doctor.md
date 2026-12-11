**English** | [Русский](../ru/doctor.md)

# Doctor — Health Check

<!-- doc-map: reader=user; zone=quality -->

`doctor` is a single command that checks the moving parts of a TAUSIK install — venv, DB, MCP servers, skills, deployment drift, config, gates, session, and backlog hygiene. It does **not** auto-fix: it tells you what is wrong and how to fix it.

Some checks only run when the thing they check is installed (the Kilo and OpenCode config checks), so the number of lines you see depends on your setup. The table below lists every check that can appear.

## Run It

```bash
.tausik/tausik doctor
```

Or via MCP: `tausik_doctor` (no parameters). The MCP variant returns the same data as a structured object.

Codex static attestation is installation evidence only. A current-thread warning
means MCP mutations remain unavailable until the host proves live identity.
See [Codex MCP identity recovery](codex-mcp-identity.md) for the event trace,
unsupported-host procedure and CLI fallback. Exit 0 does not certify that route.

## What It Checks

| Group | Check | Pass criteria |
|-------|-------|---------------|
| **venv** | Python virtualenv | `.tausik/venv/` exists and `python -V` runs |
| **venv** | Venv pytest | When `testing.roots` names existing directories, pytest must be importable from `.tausik/venv`. Missing runner is FAIL — configured roots stay unrunnable rather than silently executed via a system pytest. Install: `.tausik/venv/.../python -m pip install pytest`. Absent when roots are not configured. |
| **venv** | stdlib only | No third-party packages leaked into venv |
| **DB** | SQLite file | `.tausik/tausik.db` exists, openable |
| **DB** | Schema migration | Latest migration applied (matches `backend_migrations.py`) |
| **DB** | FTS5 indexes | All FTS tables present and queryable |
| **MCP** | Project server | `.claude/mcp/project/server.py` exists |
| **MCP** | Server can start | `python server.py --probe` returns success |
| **MCP** | Codex MCP authorization | Capability v6 declares `direct` and `functions.exec`; startup, write, protected PostToolUse and composite-parser digests plus the exact Python interpreter match the manifest. Missing or stale installation is FAIL with `python bootstrap/bootstrap.py --ide codex`. Native host approval is separate: use [identity recovery](codex-mcp-identity.md) after an update. |
| **Skills** | Deployment | Skills present in `.claude/skills/` (count) |
| **Skills** | Critical skills | core skills `start`, `end`, `task`, `plan`, `checkpoint`, `commit`, `explore`, `review`, `test`, `ship`, `debug` all present |
| **Drift** | Bootstrap freshness | Files in `.claude/` match generators in `harness/`/`bootstrap/`. Drift = stale generated copy. |
| **Config** | Knobs | `session_max_minutes`, `session_warn_threshold_minutes`, `session_idle_threshold_minutes`, `session_capacity_calls`, `verify_cache_ttl_seconds` |
| **Gates** | Registered gates | Stack-detected + universal gates count |
| **Session** | Active vs wall | If session is open: `Xm active / Ym wall` (gap-based) |
| **Backlog** | Epic reachability | Every open task (planning/active/blocked/review) is reachable from an epic. A task with no story shows up in neither `tausik roadmap` nor `task list --epic` — so it drops out of the release scope count silently. WARN, not FAIL: a standalone task is legitimate. Closed tasks do not count. |
| **Backlog** | Deferred AC | No closed task inside a **still-open** epic left an acceptance criterion marked `DEFERRED`. Such a criterion has no owner and no due date, and the epic can close over it. Clear it by finishing the criterion, or by handing it to a task that owns it and recording that: `tausik task log <slug> "AC-N CARRIED BY <owning-slug>"`. Scoped to open epics on purpose — a criterion parked in an epic that shipped long ago is history, not work. |
| **Hooks** | Commit hooks | Tells THREE states of `core.hooksPath` apart, not two. The path resolves a `pre-commit` — OK, and the value is printed. The path is UNSET — also OK, deliberately: [hooks.md](hooks.md) prescribes exactly that for CI runners without mypy, and reddening there would teach the reader to skip the line on every CI box. The path is SET but no `pre-commit` resolves under it — WARN: git treats a hook it cannot find as one that is not there, runs nothing and SAYS nothing, so `memory_route` (block), mypy and the RAG reindex skip every commit while `gates status` still prints the gates `[ON]`. The check PROBES for the hook file and never runs it: a diagnostic that executes what it diagnoses is a side effect. |
| **Hooks** | Enforcement coverage | Per host, the real-time mechanism bootstrap ACTUALLY deployed: Claude/Qwen hook commands, native `.cursor/hooks.json`, Codex hooks and OpenCode plugins. The count comes from disk, never a static support table. WARN means a contradiction between the generated rules claim and the installed mechanism; Cursor is no longer reported as mechanism-free when its native hooks are present. |
| **Hooks** | Live enforcement report | Separates installed configuration from a recent, version-bound local live-host report. Patch, shell and nested write routes are reported independently as `local_report_passed`, `local_report_failed`, or `unknown`; a reported forbidden mutation is WARN. Missing, stale, untrusted, incomplete or malformed data stays unknown and never becomes a protection claim. The fingerprint includes profile configuration and deployed hook/plugin code. The record is self-reported historical evidence, not a signed host attestation or proof of current trust. |
| **Session** | Session model | Which model is running the open session, and WHICH SOURCE said so. Resolved as a chain: `TAUSIK_AGENT_MODEL` → host variables (`CLAUDE_MODEL`, `ANTHROPIC_MODEL`, `OPENAI_MODEL`, `CURSOR_MODEL`) → the host's provider (`get_active_model`, which reads the transcript on Claude Code) → absence. Measured in session #231, this had never once succeeded: 0 of 231 sessions carried a model id and 0 of 1560 tasks carried a pin, because the environment was the ONLY source consulted and Claude Code exports none of those variables — so model pinning (RENAR 10.13), per-model cost and per-model metrics were all empty. WARN when the open session has no model, naming `TAUSIK_AGENT_MODEL` as the way to declare one; a second wording covers the session that opened before a source existed. The model is NEVER inferred from the host's name: Claude Code pointed at another endpoint is running that endpoint's model. |
| **Session** | Agent route | How the framework was reached this session: calls through the MCP tools versus calls through the shell, with the MCP share as a percentage. Measured before this line existed (session #233, 4,011 shell commands): 1,216 of 1,530 CLI invocations HAD an MCP twin and used the shell anyway — 79.5% — while `MCP-first` is stated as a hard constraint and nothing counted it. NO THRESHOLD is applied, deliberately: 20.5% of CLI invocations have no MCP twin, chaining (`verify && task done`) cannot be expressed on the MCP surface, and a long multi-line argument is genuinely easier through `"$(cat file)"`. A warning that fired on those would be one the reader learns to skip, and a skipped warning costs the attention the next real one needs. The line reports; the reader judges. |
| **Standards** | RENAR corpus | The corpus the RENAR drift detector reads (`renar_standard_corpus`): not configured (OK, dormant — a consumer project needs none), path missing (WARN), a path without `standard/` chapters (WARN — not the standard's repository; the site repository was configured here until 1.10), or the path with its version banner and chapter count (OK). |
| **Standards** | SENAR corpus | The SENAR corpus (`senar_standard_corpus`, e.g. `standards/senar/standard-src`): not configured (OK, dormant), path missing (WARN), no `core/en/senar-core.md` (WARN — not the standard's source), or the path with the latest released version from the corpus CHANGELOG (OK). Findings: `tausik drift --detector senar`. |
| **Standards** | Update check | `updates.check`: off (OK), on and never checked yet (WARN), last check FAILED with the reason and the last good answer kept (WARN), or on with the last check time and the latest release (OK). Refresh: `tausik update-check --now`. |
| **Hygiene** | DB backups | DB backups in .tausik: the count, the total size and how many are UNMANAGED. A managed one (.bak.v<N>) is written and pruned by the migration path; a hand-made one belongs to no mechanism and its lifetime is the operation it was taken for. WARN when an unmanaged one exists or managed ones exceed the keep. Tidy: tausik db prune --keep N (--dry-run first). |
| **Hygiene** | Telemetry | Append-only sidecars in .tausik: how many, their total size, and which are past their declared window. The window follows the READER: token_metrics and routing_adherence are read over a window and are trimmed at the tail, while observed_coverage is not trimmed by age at all — the whole file is the measurement and is regenerated by a run. Trim: tausik db telemetry --apply. |
| **Hygiene** | Answer shape | The median and p90 word count of the agent's final answers on THIS machine, against the baseline in `tausik/gates.json`. Local by nature: host transcripts never travel, so a fresh clone reports absence rather than zero, and the row never fails a build for want of data. Growth is the signal — the shape is in the rules file, so a rising median says it is not being followed. The baseline may only shrink. |
| **Drift** | CLAUDE.md drift | Sections your `CLAUDE.md` carries under the template's **own** heading still match the template. A heading the file does not carry is customisation, not drift — translating, renaming or dropping a section is a deliberate choice. A missing section still counts as drift when the file otherwise *is* the template's document (more than half its sections present), so a project whose config asks for a directive its `CLAUDE.md` lacks is still caught. The remediation names the diverging sections; it never tells you to re-run bootstrap, which would overwrite hand-written content. |
| **Config** | Trust tier | Distinguishes THREE states, not two. Nothing weakens enforcement — OK. A project-scope key TRIED to weaken it and was dropped on read — WARN, naming the key and the value applied instead. A key a TRUSTED tier (`~/.tausik/config.json`, `$TAUSIK_MANAGED_CONFIG`) holds weaker than the framework default — WARN, naming the tier, the file and the reason recorded beside it. The third state used to print as the first: the resolver measures a candidate against the trusted tiers, so a tier is never weaker than itself, and the OK line read as "nothing is weakened" while the user tier bypassed the signed QG-2 receipt in every project on the machine. WARN and never FAIL — a trusted tier is the operator's word, and doctor owes visibility here, not a verdict. See [config-trust-tiers.md](config-trust-tiers.md). |
| **Config** | User tier | Printed only when something is off: the user tier is read from the legacy `~/.tausik/config.json` (move it to `~/.config/tausik/config.json` and delete `~/.tausik`), or both files exist and the legacy one is ignored. |
| **Config** | Verify-First profile | `auto_verify` is not silently enabling itself on an interactive machine. Kept on purpose, it is acknowledged by a reason next to it — `"task_done": {"auto_verify": true, "_auto_verify_reason": "..."}` — and the WARN becomes an OK line that prints the reason. |
| **IDE** | Kilo / OpenCode config | Present only when that IDE profile is installed: the config parses and its `tausik-project` MCP stanza parses with real paths. Kilo additionally runs the **Kilo MCP live probe** — an initialize handshake against the configured command — because Kilo 7.8.3 expands no `${workspaceFolder}` in MCP commands (measured: zero literals in its `kilo.exe`), so a stanza that merely parsed could never spawn. A config the host cannot load is a WARN naming the remediation, not a checkmark. |
| **IDE** | Cursor MCP surface | Present when `.cursor/mcp.json` exists: validates that managed entries are stdio objects with a command, argument list and `--project ${workspaceFolder}` binding. `{}` or a wrong transport is WARN, not a false green. Extra servers also warn because they share Cursor's plan budget; TAUSIK does not claim to meter third-party tokens. |
| **IDE** | Cursor MCP live probe | Same profile: an initialize handshake against the configured `tausik-project` command plus an `mcp` 1.x smoke on that interpreter. Structural path checks alone never claim OK — a dead stdio spawn or `mcp` major ≥ 2 is FAIL with venv-repair remediation (never a credential prompt). |
| **Audit** | Harness audit (`--harness-audit`) | A separate mode, not a row in the health check: `tausik doctor --harness-audit` re-reads the INSTALLED state — deployed IDE profiles, MCP configs (`.mcp.json`, per-profile), memory rows — for invisible Unicode, secret-pattern hits, hook drift and agent-directed directives in memory. It closes a named asymmetry: signatures and the install-guard protect the INCOMING tree, while an injection only needs to reach the installed state, which nothing re-read after install. Deterministic, offline, read-only; reuses the install-guard's Unicode detector, the secret-scan hook's patterns and the bootstrap-drift comparators — no second pattern set. Verdict is always WARN and the exit code always 0: legitimate memory records carry legitimate imperatives, so false positives are inevitable and a gate that halted work on its own memory would be switched off wholesale. The imperative list is deliberately narrow (deception-shaped: hide from the owner, ignore previous instructions, act without the owner knowing); precision is enforced by a live-tree test (≤5 findings on a clean project, else the check retires). |
| **Audit** | Agent friction (`--friction`) | Friction against the framework becomes one idempotent local planning task per redacted correlation key. Signals include repeated non-zero CLI exits, help after failure, argument guessing, supervision degradation and recent framework dead ends. CLI identity comes from the parser-recognized command path, at least through the subcommand; fail-to-green recovery is suppressed. Invocation rows record their origin: pytest subprocesses are excluded, legacy rows without origin are ignored with a notice, and malformed retained rows refuse CLI filing instead of looking clean. The detector reads the full retained window and names any older rows it omitted; an unreadable event or memory source is also reported as incomplete, never clean. Explicit `doctor --friction` creates or updates QG-0-ready tasks through `ProjectService`; complete values pass both the publication scrubber and the canonical credential patterns before display truncation, and any incomplete scrub refuses filing. An identical rerun is a no-op; changed evidence updates one task and never starts, claims or changes an already-started task. Filing is local and transactionally defers projection until commit: no network, remote issue, push or publication. Plain `doctor` only reads and reports pending friction tasks. |

## Sample Output

```
TAUSIK doctor — health check
========================================
  OK    Python venv               .tausik/venv
  OK    Project DB                .tausik/tausik.db (3136 KB)
  OK    MCP server (project)      .claude/mcp/project/server.py
  OK    Core skills               13 deployed (all critical present)
  WARN  Bootstrap drift           1 script(s) differ — restart MCP server or re-bootstrap
  OK    Config knobs              max=180m warn=150m idle=10m capacity=200 cache_ttl=600s
  OK    Quality gates             6 registered
  OK    Session                   10m active / 10m wall
========================================
WARN OK with 1 warning(s).
```

## Status Levels

| Level | Meaning |
|-------|---------|
| `OK` | Check passed |
| `WARN` | Non-blocking — work continues, but fix recommended |
| `FAIL` | Blocking — TAUSIK won't operate correctly until fixed |

The exit code reflects the worst level: `0` for OK/WARN, `1` for FAIL.

## Common Fixes

| Symptom | Fix |
|---------|-----|
| `FAIL Python venv` | `python -m venv .tausik/venv` (or re-run bootstrap) |
| `FAIL Project DB` | Run `.tausik/tausik init` to create the DB |
| `WARN Bootstrap drift` | `python .tausik-lib/bootstrap/bootstrap.py --refresh` and restart the MCP server |
| `FAIL MCP server` | Re-run bootstrap; ensure `.claude/mcp/` was generated |
| `WARN Core skills` | `tausik skill list`; `tausik skill activate <name>` for missing core skills |
| `WARN Backlog hygiene` | `tausik task move <slug> <story>` for each named task — or create a story for them if they form a coherent group |
| `WARN Commit hooks` | `git config core.hooksPath scripts/hooks` (dev checkout) or `.tausik-lib/scripts/hooks` (consumer project); or `git config --unset core.hooksPath` if the hooks are being switched off on purpose |
| `WARN Enforcement coverage` | The named rules file contradicts its host's profile. Delete that file and re-run `python .tausik-lib/bootstrap/bootstrap.py --ide all` — rules files are preserved when present, so the stale sentence survives a plain re-run |
| `WARN Session model` | Set `TAUSIK_AGENT_MODEL` to the model id actually serving this session, or — if the line says one is available now — close the session and open a new one, since the model is recorded once, at session open |

## Negative — What Doctor Does NOT Do

- It does **not** auto-fix. Each line shows what's wrong; the fix command is yours to run.
- It does **not** validate vendor skill correctness — only presence.
- It does **not** run quality gates (use `tausik gates status` / `tausik verify`).

## What's Next

- **[CLI Commands](cli.md)** — full command reference
- **[Configuration](configuration.md)** — config knobs the doctor checks
- **[Troubleshooting](troubleshooting.md)** — deeper recovery steps

### Identifier style

Identifiers in a project's product code are ASCII. A name is an interface: traces,
`grep`, pytest node ids, coverage reports and people without a Cyrillic keyboard
all read it, and a non-ASCII one breaks quietly — on console encoding, on a regex
over `\w`, on a backslash in `sh`. Prose is not the subject at all: a docstring or
comment in any language passes, because the check reads the AST, not the text.

Level `warn`, not `fail`: this is a style debt, not a breakage, and failing a
health check over it is how a health check stops being read. The message names the
file, the line and the name itself — a warning with no place to fix is
indistinguishable from silence.

Tests are excluded: they carry their own declared baseline under
`ascii_identifiers` in `tausik/gates.json`, with the reason recorded next to the
number.

## Large named Python environments in 1.18

The identifier-style diagnostic can traverse named environments such as
`.venv-audio` and parse their dependency sources. On large ML workspaces this
can make doctor take minutes even after MCP and environment checks passed.
Keep the timeout and diagnostic output; a timeout is not a successful doctor
result. A separate bounded retry may complete. This is a scanner performance
limitation, not proof that bootstrap or the MCP server failed. Do not remove
project environments or disable completion checks to make the diagnostic green.


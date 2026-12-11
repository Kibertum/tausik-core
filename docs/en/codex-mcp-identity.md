# Codex MCP identity recovery

**English** | [Русский](../ru/codex-mcp-identity.md)

<!-- doc-map: reader=user; zone=quality -->

`IDENTITY_MISSING` means **MCP mutations unavailable** for the rejected call.
Read-only MCP success, project trust, a fresh chat, and a passing static capability
manifest do not establish live authorization. `doctor` exit 0 means no installation
FAIL was found; its current-thread WARN still requires a host check.

## Trace the actual host

1. Inspect the host's hook review UI and logs for this exact project path. Confirm
   that `SessionStart` executed `session_start.py --trusted-host codex`. The installed
   file alone proves nothing. Do not feed a fabricated event to issue a real lease.
2. Call a literal `functions.exec` operation in that host:

   ```javascript
   const result = await tools.mcp__tausik_project__tausik_session_open({});
   text(result);
   ```

3. Inspect the corresponding real `PreToolUse` event: `tool_name`, `tool_input`,
   launcher exit status and JSON output. Supported outer names are `exec`,
   `functions.exec` and `functions__exec`; code can be text or the unique text field
   `code`, `input`, `source` or `command`. Hosts may instead dispatch the nested MCP
   tool directly. That path requires the MCP tool's argument object.
4. Confirm that the host applied `hookSpecificOutput.updatedInput` to the actual
   request. Never paste the correlation into a model-authored call or logs.
   A hook that ran without its rewrite reaching MCP cannot authorize the call.
5. Test direct MCP separately only if the host exposes it. Record the host surface,
   exact version and results for each route. Do not infer direct PASS from nested PASS.

The [Codex hook protocol](https://learn.chatgpt.com/docs/hooks) specifies JSON on
stdin and `updatedInput` handling, including nested code-mode calls. This contract
does not prove that every extension build implements it. If no hook event appears,
the failure precedes the adapter. If the event exists but launch fails, repair its
Python path or launcher. If valid output exists but its rewrite is discarded, the
host transport is incompatible. Missing correlation alone cannot distinguish these.

## Compatibility evidence

The framework-wide post-upgrade failure was reproduced through native
`hooks/list` on Codex 0.174.0 and the VS Code extension binary
0.171.0-alpha.13: static attestation passed while 25 of 28 project hooks were
untrusted. Updating executable hashes invalidates native approval; project trust
does not renew it. The corrected 1.18.1 profile contains 23 hook commands.

Use the exact executable belonging to the affected host:

```powershell
python .tausik-lib/scripts/codex_host_probe.py --codex 'C:/path/to/host/codex.exe' --project "$PWD"
# Explicit review: only exact generated commands with deployed scripts matching source.
python .tausik-lib/scripts/codex_host_probe.py --codex 'C:/path/to/host/codex.exe' --project "$PWD" --approve-project-hooks
```

The default probe only reads configuration. The opt-in command uses Codex's
native approval API and refuses foreign commands, keys, interpreters or modified
deployed scripts. It does not create a model thread, lease or correlation.
Pass `--cwd` with the exact spelling from the host thread when needed.
Native review made all 23 hooks trusted in both tested binaries. Fresh host
threads then executed literal `functions.exec` session_open, status and self_check
successfully, with fresh MCP processes and no module drift. Native MCP tool
approval is a separate host permission; noninteractive acceptance tests allowed
only their named operations through the documented per-tool policy.

The reported `codex_vscode` / `vscode` build `0.177.0-alpha.2.1` failed the nested
route in an upgraded consumer after bootstrap on 2026-12-11. No event trace from that machine is
available in the core repair workspace. Its exact failing stage and direct-route
support remain unverified; no compatible minimum version is established by this
report. Repeating bootstrap or opening chats without a new observation is not a fix.

Core regression tests execute the real adapter subprocess, consume its output in
the MCP handler, and reject absent hooks or discarded rewrites. The Windows test
executes the generated encoded PowerShell launcher from a path containing spaces.
These are protocol tests, not certification of the affected VS Code build.

## Reduced Codex hook surface

Bootstrap removes separate task/scope/shell guard registrations from Codex because
`codex_write_gate` runs these checks in-process for native edits, patch and shell
routes. Secret, firewall, push and memory protections keep their own registrations.
Three advisory subprocesses (tool choice, shell hygiene and output truncation) are
also omitted. Other hosts retain their existing hook declarations.

Codex does not install its no-op `can_stop_gate` or advisory `UserPromptSubmit`.
Capability v6 attests SessionStart instead of a prompt advisory. Cursor's Stop
policy remains active. Removing this unused
database write also removes its misleading IntegrityError warning on human prompts.

Codex SessionStart emits authority and the required contract without spawning a
status CLI, rebuilding skills or starting a RAG indexer. Bootstrap owns deployment;
`tausik_session_open` loads current state on demand. Startup no longer waits for
these optional maintenance paths before the host receives its lease notice.

Usage, activity and task counters share one transaction and connection in
`codex_observer`, with a one-second work budget under a three-second host deadline.
Recent repeated host invocation IDs are deduplicated in a bounded window. A locked
database or failed counter leaves all three observations unchanged and never blocks
the tool result. Task attribution follows the native thread's existing lease;
ambiguous activity is not charged to every active task. Strict memory-preflight
audit remains a separate protected hook with its existing failure policy.

## CLI fallback and consumer update

Use an owner-operated terminal or a host whose project hooks are approved and
actually execute. An agent in a host without working hooks must not fabricate
authority for the CLI. Keep QG-0, scope and Verify-First enabled. On Windows:

```powershell
.tausik\tausik.cmd task show fix-codex-live-mcp-identity --package
.tausik\tausik.cmd task start fix-codex-live-mcp-identity
.tausik\tausik.cmd task log fix-codex-live-mcp-identity 'Investigating the host identity path'
.tausik\tausik.cmd verify --task fix-codex-live-mcp-identity
# Only after recording all acceptance evidence and a successful verify:
.tausik\tausik.cmd task done fix-codex-live-mcp-identity --ac-verified
```

CLI success does not restore MCP identity. It calls the same service; never write
the database directly. Use the actual task slug and declared scope in that project.

Once the corrected source is available in the consumer's `.tausik-lib`, run:

```powershell
.tausik\venv\Scripts\python.exe .tausik-lib\bootstrap\bootstrap.py --ide codex
.tausik\tausik.cmd doctor
```

Restart the MCP process after deployment, approve the changed project hooks and
repeat the live route checks. This repair does not itself publish a new release.

## Gate runtime is separate

Bootstrap installs `requirements.txt` (MCP), not every consumer's test tools.
With existing `testing.roots`, `doctor` and verify require pytest importable in
`.tausik/venv`; system pytest is not a replacement. Provision the consumer's pinned
pytest, plugins and lint tools in the interpreter used by its gates. Check, for
example, `.tausik\venv\Scripts\python.exe -m pytest --version` and
`.tausik\venv\Scripts\python.exe -m ruff --version` when those gates are configured.
Do not treat a Python/MCP smoke check as a successful verify.

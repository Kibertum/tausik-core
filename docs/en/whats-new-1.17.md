[English](../en/whats-new-1.17.md) | [Русский](../ru/whats-new-1.17.md)

# TAUSIK 1.17: consumer startup and verification

<!-- doc-map: reader=user; zone=release-notes -->

Empty successful MCP probe output now fails with recovery instructions while
doctor continues its other diagnostics. Durable delivery budgets preserve
attempts, findings and operation ownership across sessions; see
[bounded delivery](bounded-delivery.md).

## 1.17.0 — 2026-12-04

Consumer `doctor` now resolves venv Python through the shared resolver even
when deployed scripts have no sibling bootstrap directory. Cursor adapter
attestation accepts equivalent Windows short and long paths while still
checking adapter bytes and hook arguments.

Verification expands dirty submodules into concrete changed files, including
untracked files and nested submodules. Declare those files in `relevant_files`.
When a submodule commit changes, also declare its registered gitlink path.
Ordinary directories remain invalid. Cache and verification receipts bind the
submodule pointer and dirty state, so later child changes invalidate evidence.

Verification artifacts stay in the state directory named by the service, including
custom directories. They do not create an ancestor `.tausik` project. The HTTP
endpoint reads bounded POST bodies before returning 404 for unknown routes;
an incomplete body with no new data for five seconds receives 408.
Automatic native context observation on a detached database is explicitly
unavailable and does not create an ancestor project cache.

Status and clean-scope closure also work before the first Git commit, including
case-insensitive scopes with staged submodules. Git must confirm an unborn branch;
unreadable existing baselines remain errors.

Generated host rules now carry concrete MCP calls and CLI fallbacks for task
creation, package inspection, start and logging, including the minimal tier.
Agents can execute this basic workflow directly. Targeted help is reserved for
an operation not covered by the rules or a reported parameter error.

Codex doctor reports static adapter attestation separately from live thread
authorization. A missing hook correlation gives recovery steps without issuing
a lease or disabling enforcement. After bootstrap, approve the actual host hooks
and check a fresh thread; a green static check alone does not prove live hooks.
Invalid MCP configuration tables produce a controlled failure naming the section,
instead of crashing or silently treating an invalid server as absent.
Pytest readiness reports invalid testing configuration; Cursor attestation
refuses malformed hook containers and entries.
Unreadable source/deployment comparisons produce a warning and block the drift
gate; they do not count as matching scripts.
Profile provenance requires a valid absolute recorded root and reports
path-resolution errors instead of claiming agreement or raising an exception.
The pytest import probe keeps the caller's stdin isolated.

The Bash wrapper rejects WSL paths mixed with Windows Python and points to the
native Windows entrypoint or a Linux venv. Pytest remediation uses the native
shell and names required suite plugins explicitly. Ordinary bootstrap defers
optional vendor-skill downloads; explicitly enabled or installed skills still
synchronize, and required MCP runtime dependencies are still provisioned.

## Upgrade

Update the framework checkout to `v1.17.0`, preserve any local reviewed patches,
and rerun bootstrap for the project's configured hosts. For Codex on Windows:

```powershell
py .tausik-lib/bootstrap/bootstrap.py --project-dir . --ide codex --no-detect
.\.tausik\tausik.cmd doctor
```

Reload the host to load the updated MCP modules and hooks. If the current Codex
thread still reports `IDENTITY_MISSING`, follow the hook approval and fresh-thread
checks in [enforcement coverage](enforcement-coverage.md). Do not manufacture a
correlation or change trust hashes to clear the error.

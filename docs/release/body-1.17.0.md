# TAUSIK 1.17.0

Consumer startup and verification fixes:

- HTTP verification delivers complete error responses; local evidence stays in its owning state directory.
- Empty MCP probe responses produce a diagnostic and recovery instructions.
- Work budgets and operation recovery retain attempts and findings across sessions.
- Doctor works with deployed scripts that have no sibling bootstrap directory.
- Verification tracks concrete submodule changes and invalidates stale cache
  and receipts when child content or the gitlink changes.
- Codex diagnostics separate static attestation from live hook authorization.
- Windows/WSL entrypoints and pytest remediation give native commands.
- Cursor attestation accepts equivalent Windows short and long paths.
- Default bootstrap defers optional vendor-skill downloads.
- Basic task workflows are included in minimal host rules, with concrete MCP
  calls and CLI fallbacks; status also works before the first Git commit.

Update to `v1.17.0`, rerun bootstrap for configured hosts, then reload the host.
Live Codex authorization must be checked in a fresh thread after approving hooks.

Full notes:
[English](https://github.com/Kibertum/tausik-core/blob/v1.17.0/docs/en/whats-new-1.17.md) ·
[Русский](https://github.com/Kibertum/tausik-core/blob/v1.17.0/docs/ru/whats-new-1.17.md).

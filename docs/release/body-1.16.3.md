# TAUSIK 1.16.3

Cursor MCP venv harden after upgrade — broken `.tausik/venv` / wrong `mcp` major
must not look like a host credential prompt.

- Bootstrap fails closed when `mcp` 1.x with `Server.list_tools` is missing.
- Hollow console-script wrappers are recreated; pip/smoke failure exits non-zero.
- `tausik doctor` runs a Cursor live stdio initialize probe (parity with Kilo).
- MCP ImportError steers to venv repair, not an unpinned `pip install mcp`.
- Runbook: doctor → bootstrap/pip pin → Reload Window (never `mcp_auth`).

Update the framework checkout to `v1.16.3`, rerun bootstrap for configured hosts,
then reload the IDE once.

Full notes:
[English](https://github.com/Kibertum/tausik-core/blob/v1.16.3/docs/en/whats-new-1.16.md) ·
[Русский](https://github.com/Kibertum/tausik-core/blob/v1.16.3/docs/ru/whats-new-1.16.md).

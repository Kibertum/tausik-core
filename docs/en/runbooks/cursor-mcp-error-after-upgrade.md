# Cursor MCP Error after upgrade

<!-- doc-map: reader=user; zone=reference -->

Three steps when `tausik-project` shows MCP Error / a credential prompt after
bootstrap or a tag upgrade. This is a broken `.tausik/venv` or wrong `mcp`
major — not OAuth.

1. **Doctor:** `tausik doctor` — FAIL on **Python venv** or **Cursor MCP live
   probe** when `mcp` is missing or major ≥ 2. A green “Cursor MCP surface”
   alone is not enough.
2. **Repair:** delete `.tausik/venv`, then
   `python bootstrap/bootstrap.py --ide cursor`, or pin with
   `.tausik/venv/Scripts/python.exe -m pip install 'mcp>=1.0.0,<2.0.0'`
   (Unix: `.tausik/venv/bin/python -m pip install 'mcp>=1.0.0,<2.0.0'`).
3. **Refresh UI:** toggle the MCP server off/on or **Reload Window**.

Do not call `mcp_auth` for local `tausik-project`.

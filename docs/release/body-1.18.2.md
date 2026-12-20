# TAUSIK 1.18.2

- MCP clients receive error results for undeclared arguments and handler
  exceptions. Ordinary Done Gate refusals retain their structured task result.
- Compact tool catalogs accept JSON booleans and fall back to the full catalog
  with a bounded stderr diagnostic when the setting is invalid.
- Tool access policy and verification receipts are unchanged.

- Use SHA-256 to fingerprint running MCP source files.
- Compact MCP descriptions are shorter. Full descriptions remain available on demand.
- The first activation of a code task can include up to three verified excerpts from the existing code index. Set `mcp.auto_code_context` to `false` to opt out.

Release notes: [English](https://github.com/Kibertum/tausik-core/blob/v1.18.2/docs/en/whats-new-1.18.md) · [Русский](https://github.com/Kibertum/tausik-core/blob/v1.18.2/docs/ru/whats-new-1.18.md).

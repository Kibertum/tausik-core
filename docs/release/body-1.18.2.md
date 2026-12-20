# TAUSIK 1.18.2

TAUSIK core CI/CD runs in GitHub Actions. The release tag follows exact-snapshot qualification.

- Return MCP tool errors for invalid arguments and handler exceptions. Ordinary Done Gate refusals retain their structured result.
- Validate the Compact catalog flag as a JSON boolean and use SHA-256 for running-source fingerprints.
- Shorten Compact tool descriptions and bound ordinary MCP list, task and code-search results. Affected calls accept `verbose: true`. Set `mcp.compact_tool_results` to JSON `false` for legacy output.
- Attach up to three verified code excerpts at first task activation when the existing index is current. Set `mcp.auto_code_context` to JSON `false` to opt out.
- Preserve LF for Windows checkouts of byte-checked verifier files and fixtures.
- Remove independent review as a closure prerequisite. The owner authorizes delivery and verification requirements still apply.

The matched Codex pilot measured about 10% less aggregate input. It did not establish savings in billed tokens.

Release notes: [English](https://github.com/Kibertum/tausik-core/blob/v1.18.2/docs/en/whats-new-1.18.md) · [Русский](https://github.com/Kibertum/tausik-core/blob/v1.18.2/docs/ru/whats-new-1.18.md).

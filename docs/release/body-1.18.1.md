# TAUSIK 1.18.1 — Codex upgrade stability and lower verification overhead

- Native Codex trust diagnostics explain why an updated, statically valid profile
  can still fail with `IDENTITY_MISSING`. Explicit review accepts only generated,
  source-identical project hooks through the host's own API.
- Codex hook commands decrease from 41 to 23. Optional startup maintenance and
  prompt/Stop advisories are removed; task/scope checks and strict audit remain.
- One bounded atomic observer replaces competing activity/usage/counter writers.
  Session context and task attribution use the calling thread's verified identity.
- Scoped verification uses one pytest process by default for the same selected
  tests, preserving the former aggregate timeout and failure semantics.

The 14-test startup benchmark measured 37.46 seconds for four pytest invocations
versus 2.99 seconds for one. It isolates startup overhead, not whole-suite speed.
Native trust and fresh code-mode MCP were exercised on installed Codex 0.174.0
and the VS Code 0.171.0-alpha.13 binary. The separately reported 0.177 build was
not available locally; its exact behavior is not claimed as tested.
The real 0.174.0 MCP lifecycle also completed session open, task start, logging,
scoped verification (19 passing tests) and task closure without synthetic authority.

After updating `.tausik-lib`, run bootstrap and the native trust diagnostic with
the exact host executable. Review changed hooks, restart MCP and verify the live
route. Project trust and static doctor checks alone do not renew hook approval.

Release notes: [English](https://github.com/Kibertum/tausik-core/blob/v1.18.1/docs/en/whats-new-1.18.md) · [Русский](https://github.com/Kibertum/tausik-core/blob/v1.18.1/docs/ru/whats-new-1.18.md).

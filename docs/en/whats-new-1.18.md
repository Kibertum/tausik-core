<!-- doc-map: reader=user; zone=release-notes -->

# TAUSIK 1.18 — A lighter verified workflow

## 1.18.2

- Return MCP tool errors for undeclared arguments and exceptions in handlers.
  The SDK still validates input types, and an ordinary Done Gate refusal stays
  a structured result with an unsuccessful task outcome.
- Read compact catalog settings as JSON booleans. A malformed config or invalid
  value falls back to the full catalog and emits a bounded stderr diagnostic.
  Explicit false still selects the full catalog.
- Tool names, access checks and the ability to call tools are independent of
  compact catalog presentation.

- Use SHA-256 for the in-memory fingerprint of running MCP source files.
- Compact MCP catalogs shorten descriptions while preserving tool names and input schemas. Full descriptions are available on demand.
- First activation of a code task can include up to three verified ranges from the existing code index. Set `mcp.auto_code_context` to JSON `false` in `.tausik/config.json` to opt out.

## 1.18.1

- Codex upgrades now have native hook-trust diagnostics and an explicit,
  source-checked review command. Static installation is not advertised as live
  MCP readiness. See [identity recovery](codex-mcp-identity.md).
- Codex hook commands drop from 41 to 23. Startup skips optional maintenance;
  prompt/Stop advisories and duplicate guards are removed. A bounded atomic
  observer replaces three competing telemetry writers; strict audit stays intact.
- Session context uses the actual hook-authorized host identity.
- Scoped verify starts pytest once for its affected selection, preserving the
  selected tests and former aggregate timeout. A fixed 14-test startup benchmark
  measured 37.46 seconds with four invocations versus 2.99 seconds with one;
  this is not a promised whole-suite speed multiplier.

## 1.18.0

The default workflow keeps a short task contract, real completion checks and
project memory. External L2/L3 review, signed receipts and intermediate evidence
ceremonies move out of the ordinary path. `strict` remains an explicit choice.

- Start with goal, acceptance criteria and constraints. A complex task no longer
  requires budgets, impact forms, a rollback template or negative-case wording.
- Run focused work checks with `tausik verify --task <slug> --quick`; run final
  verification before closing. Quick checks cannot certify completion.
- `task done --ac-verified` finds the local verification run itself. No signing
  key or copied handle is needed. Changed code, tests, contract or check settings
  invalidate the result. Failed or missing checks keep the task open.
- Related files outside scope warn. Extend scope with a short reason. Explicit
  deny lists, CI, secrets and installed framework runtime paths remain protected.
- Planning metadata does not require selecting the planned task for implementation.
- Default agent instructions and common skills are short; strict details load on demand.
- Verification output keeps focused failures and full local logs.
- Standard does not require two-call memory-preflight tokens. Large context packages
  trim optional memory; an output budget does not prevent task start.
- Related files alone do not attach an ordinary task to an old delivery package.

Explicit legacy `governance_profile: full` keeps strict behavior. Select
`workflow_profile: standard` to migrate, then run bootstrap. `light` also retains
real completion checks. `memory-only` remains the separate memory/backlog mode.
Enable `audit.signed_receipts` when external audit needs signatures.

This release also includes faster affected-test selection and a resumable
publication check that reports the next missing release step.

See [workflow](workflow.md), [configuration](configuration.md), and
[Russian release notes](../ru/whats-new-1.18.md).

<!-- doc-map: reader=user; zone=release-notes -->

# TAUSIK 1.18 — A lighter verified workflow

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

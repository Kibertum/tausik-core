**English** | [Русский](../ru/verification.md)

# Verify the result before Done

<!-- doc-map: reader=user; zone=quality -->

TAUSIK 1.18 defaults to `workflow_profile: standard`. Define the task goal,
acceptance criteria and constraints, implement the change, then run real checks.
Task closure requires recorded AC evidence and a matching successful final run.
It does not require L2/L3 reviewers, a signing key or a copied verification handle.

## Work checks and final verification

```sh
tausik verify --task my-feature --quick
tausik verify --task my-feature
tausik task log my-feature "AC verified: describe the actual check and result"
tausik task done my-feature --ac-verified
```

Use the quick run for configured fast checks while working. It cannot replace
final verification. Final verification runs the applicable configured gates for
the declared task files; a scoped run is not proof of a repository-wide suite.
Declare relevant tests and inputs in the task contract before verification.

The MCP equivalents are `tausik_verify` (use `trigger: check` for work checks),
`tausik_task_log` and `tausik_task_done`. CLI and MCP share the same service policy.

## Local record and freshness

The unsigned `tausik-local/v1` record is stored with `verification_runs` in the
project database. It binds the task, contract, checked state, gate configuration
and actual outcomes. It survives a fresh CLI process or agent session.
Done rejects missing, failed, incomplete, stale and cross-task evidence.
Changing source, relevant tests, declared inputs, AC or check settings requires a
new final run. A later failed quick check also blocks closure; a successful quick
check does not discard an unchanged final result.

A skipped gate proves nothing about its subject. Read the execution counts,
scope and retained log rather than treating an all-skipped run as a green suite.
An operational or documentation task still needs applicable real checks; declare
why an unavailable test lane is not applicable instead of inventing test results.

## Scope and next actions

Related scope deviations warn in light/standard. Extend the task with
`task update my-feature --add-scope-paths path/to/file` or MCP `add_scope_paths`
and a short `scope_reason`. CI/CD, secrets, installed runtime paths and explicit
exclusions remain protected. Changing scope can invalidate old verification.

On failure, read the focused error and run the suggested command. Fix the
underlying problem and repeat the affected check, then final verification.
Never relabel a failed run or a timeout as a successful check.

## Explicit strict and audit workflows

`workflow_profile: strict` retains the additional contract and historical
verification-handle/signature route. Existing explicit `governance_profile: full`
maps to strict until the owner selects another profile. `light` also retains Done.
The separate legacy `memory-only` footprint does not provide a Done Gate.

Use `audit.signed_receipts: true` when external audit needs a signature. Review is
optional in the normal flow; explicitly configured critical-zone review remains
available. See [profiles](configuration.md), [optional signed receipts](receipts.md)
and [assurance](assurance.md). Local state hashes detect stale work; they do not
claim resistance to a malicious user who controls the database and runtime.

The [historical adherence baseline](adherence-verification.md) documents the
frozen 1.11.8 qualification contract separately from this everyday workflow.

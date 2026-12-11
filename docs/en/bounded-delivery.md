[English](../en/bounded-delivery.md) | [Русский](../ru/bounded-delivery.md)

# Bounded sequential delivery

<!-- doc-map: reader=agent; zone=sessions -->

**1.18 selection:** explicit delivery packages retain their cumulative budgets in every profile. Standard does not infer a package from equal scope or overlapping files: only explicit/inherited task membership binds it. The overlap-inference behavior described in the legacy reference below is strict-only. A budget is not verification evidence or review approval.

One delivery package owns one stable candidate UUID, its original goal, scope,
AC, plan, call budget, deadline and immutable review/verify/failure limits.
It is an additional stop condition, never a lease, review approval or proof.
Existing identity, verification freshness and closure gates still apply; L3 applies only on the explicit strict review route.

Create a fully specified task and start it through the ordinary workflow first:

```text
.tausik/tausik delivery create TASK --review-limit 2 --verify-limit 2 --failure-limit 2 --max-minutes 150
.tausik/tausik delivery observe TASK
.tausik/tausik delivery status TASK
```

On Windows use `.tausik/tausik.cmd`. During source development before deployment,
the same CLI is `.tausik/venv/Scripts/python.exe scripts/project.py`.
`observe` computes actual HEAD and task/file fingerprints, not a supplied hash.
It must run in each session and after relevant content changes. It grants no
authority: each host still opens its own session and obtains its own normal
execution lease where the host contract requires one.
Mutating delivery CLI routes consume the existing task-bound execution
authorization on protected hosts. An open session alone does not authorize them.

Rename keeps the numeric task binding. Defect children inherit it. Bind other
decomposition tasks explicitly, before dispatch:

```text
.tausik/tausik delivery bind CHILD --source TASK
```

Equal scope or overlapping declared files conservatively inherit an existing
package even without a defect link. Ambiguous overlap refuses work. Reservation
persists that membership. The system cannot infer semantic identity after an
agent removes all declared links and changes both scope and files. Explicit
binding remains the canonical decomposition route. A future independent change
to the same files needs an explicit lifecycle design; this version offers no
automatic budget renewal or package unbinding.

Review packet issuance reserves one candidate attempt per cohort/round. Repeated
packet reads reuse it. New selectors, generations and sessions share the same
limits. A bounded packet requires the complete confirmed findings inventory and
distinct references for every HIGH/CRITICAL. Review results and the ledger
outcome commit together. Related fixes follow the complete inventory.

Heavy verification reserves before its existing cache/gate pipeline. Its invocation
counts even if the existing rules allow a cache hit; the ledger grants no new
reuse rights. Cheap mandatory task-done gates remain enabled and consume no
additional verify allowance. Pooled verification reserves every distinct affected
candidate atomically, including non-leading members. A running operation
prevents another invocation of that kind for the candidate. Poll it instead:

```text
.tausik/tausik delivery resume TASK OPERATION_UUID
```

The row retains its original session owner, dispatch PID and poll command while
running, and later its result/evidence references. A new observer does not take
over the worker or launch another. If a worker dies before recording a result,
the reservation remains running and blocks duplicates; automatic worker restart
and abandoned-operation reconciliation are not implemented. Review infrastructure
refusals preserve the existing cohort round and the reserved operation for retry.
Deterministically invalidated review packets are retired with an audited
non-product outcome; their consumed attempts remain charged. A fresh generation
can use only the remaining allowance. Historical RED results remain untouched.

PostToolUse's existing mutating-tool accounting records one call per candidate
and invocation ID, deduplicating calls attributed to several member tasks.
Task counter resets and session end do not erase it. Without those host hooks,
coverage is unknown, not a measured total of zero; deadline and attempt limits
still apply. Deadline includes time between sessions, rather than resetting at
each start. Repeated failures, deadline expiry or the observed call ceiling
require strategy diagnosis and handoff. `delivery diagnose TASK --cause ... --changed-strategy ... --rejected ... --next-action ...`
records an explicit strategy disposition in the existing journal. It permits only
the remaining allowance; a further failure requires another diagnosis. It never
extends limits, restarts workers or substitutes for an L3 owner disposition.

Task packages expose the live ledger separately from the authorization
fingerprint. Canonical handoff includes it beside the existing first incomplete
step, receipt freshness, journal and dead ends, including review/blocked tasks.
Package evidence explicitly reports current/stale/unknown/red verification state
using declared inputs, gate signature and freshness window. This display does
not replace single-use presentation, cache policy or review gates.
An operation's historical PASS
is not READY/DONE or a fresh verification receipt. Budget exhaustion never
closes a task; the ordinary gates remain mandatory.

## Explicit owner additions and compact continuity

An owner may authorize a bounded continuation of the SAME candidate. Retain the
instruction in a project file, then append it through the protected CLI:

```text
.tausik/tausik delivery amend TASK --authorization-id OWNER_REQUEST_ID --authorization-ref .tausik/verification/owner-request.txt --reason "Complete one repair batch" --add-verify 2 --max-minutes 120
.tausik/tausik delivery history CANDIDATE_UUID
```

The original limits, contract, operations, failure count and stop history remain
unchanged. The addition permits two extra verify attempts; it does not add review
rounds by default. An explicit owner-authorized `--add-review N` appends N review
attempts while retaining historical rounds and findings. An explicit `--add-calls N` appends N calls to the original finite call
budget; recorded usage and the original contract remain unchanged. Omitting it
preserves the call limit. Use `--add-verify 0` for a time-only extension that preserves all attempt
limits and spending. The deadline is anchored to the authorizing session's original start,
so applying or replaying the instruction cannot restart the clock. Replaying the
same instruction ID and content is idempotent; conflicting reuse is refused.
Amendments cannot be updated or deleted. A strategy stop still requires an
explicit diagnosis. This recorded owner instruction is not a cryptographic
owner attestation and grants no host lease, review approval or receipt.

The live package and handoff contain a compact ledger with the immutable
candidate ID, counters, stop reasons, active operation IDs and a stable `history`
command. That read-only command retrieves the full original contract, operations
and results, amendments, strategy events, and member task logs with their evidence
and finding references. Historical findings and receipts stay at those retained
references. Renaming a task does not change the candidate-addressed command.
Growing completed-operation history is not copied into the package.

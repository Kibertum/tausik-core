---
name: ship
description: "Ship verified work within owner authorization."
context: inline
effort: medium
---

# /ship — Verify and deliver

1. Load the task package and inspect the actual diff against the goal and acceptance criteria.
2. Repair concrete defects. Recommend focused review for security, DB migration, billing or infrastructure.
3. Run the task's complete configured checks through `tausik_verify`. Reuse a current final result; do not rerun it just for closure.
4. Record concise AC evidence and call `tausik_task_done(ac_verified=true)`. The service finds the matching run.
5. Commit, push or publish only within the owner's authorization. Verify publication and CI when delivery includes a release.

Publishing and closure require owner authorization where applicable and current verification. Review routes and records are advisory.
Do not silently enable strict for a large diff or absent impact metadata.
For `workflow_profile=strict`, read `strict.md` for the signed verification workflow.

## Gotchas

- A green quick check is not final verification.
- Failed, incomplete or stale checks leave the task open.
- User authorization already given in the session remains valid; do not ask for it again.

Continue with `/task` or save the session with `/end`.

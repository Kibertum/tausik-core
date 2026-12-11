---
name: end
description: "Save a recoverable handoff and close the session."
context: inline
effort: medium
---

# /end — Save recoverable state

1. Save a concise `tausik_session_handoff`: completed work, first incomplete action, active operations and material caveats.
2. Record useful decisions or dead ends that are not already in project memory.
3. Call `tausik_session_end` with a short summary. Report the actual result and remaining work.

Do not rerun checks or manufacture task closure to end a conversation.
For `workflow_profile=strict`, read `strict.md` for additional reporting.

## Gotchas

- Ending a session does not prove that an unfinished task is done.
- Preserve existing operation identities and verification failures in the handoff.

Use the handoff generated from the journal; do not reconstruct completed work by hand.

# TAUSIK 1.18.0 — A lighter verified workflow

TAUSIK now defaults to `standard`: a short task contract, real checks before Done,
and recoverable project memory. Mandatory L2/L3 review, signed receipts and
two-call memory preflights belong to explicit strict workflows.

- Related scope changes warn; protected paths and explicit exclusions remain guarded.
- Local verification records survive a new session and reject missing, failed or stale checks.
- Quick work checks stay separate from final verification. Errors show focused output and a next action.
- Existing explicit legacy `full` projects retain strict behavior until they choose a new profile.

The new cycle was piloted on TauX: a pinned Node 26 TypeScript build and 20 real
workflow tests passed; stale verification refused closure; a fresh CLI process
closed the task without keys or manual handles.

Release notes: [English](https://github.com/Kibertum/tausik-core/blob/v1.18.0/docs/en/whats-new-1.18.md) · [Русский](https://github.com/Kibertum/tausik-core/blob/v1.18.0/docs/ru/whats-new-1.18.md).

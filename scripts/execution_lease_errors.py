"""Stable execution-identity refusals and actionable transport diagnostics."""

from tausik_utils import ServiceError

MISSING_CORRELATION = (
    "MCP mutations unavailable: call has no hook-issued correlation. Check this host's "
    "SessionStart/PreToolUse logs for the exact project path, tool_name/tool_input, "
    "and application of hookSpecificOutput.updatedInput. A fresh host thread only "
    "helps after hooks are approved and supported. Static attestation is not live "
    "identity. If the host cannot execute hooks or apply updatedInput, use the "
    "documented CLI fallback from an approved hook-capable host or owner terminal "
    "(docs/en/codex-mcp-identity.md); never forge correlation or disable leases."
)
UNMATCHED_CORRELATION = (
    "MCP mutations unavailable: correlation has no matching live PreToolUse "
    "authorization. It may be expired, already consumed, or bound to other arguments. "
    "Check dispatch and updatedInput for this exact path; retry through the trusted "
    "hook, never reuse or supply correlation manually. See docs/en/codex-mcp-identity.md."
)


class ExecutionLeaseError(ServiceError):
    """Typed refusal whose code is stable across hook and MCP transports."""

    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(f"{code}: {detail}")

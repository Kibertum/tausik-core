#!/usr/bin/env python3
"""UserPromptSubmit hook: nudge the agent on a coding-intent prompt with no task.

Fires before Claude processes the user's message and injects a reminder via
hookSpecificOutput.additionalContext when the prompt looks like a coding
request ("fix", "add", "напиши") and no TAUSIK task is active (SENAR Rule 1).

A second, rag-first nudge (from "where is X" to search_code) lived here until
1.10 and was removed by decision #390: a paired replay (docs/ru/research/
rag-nudge-replay-protocol.md §7) measured 0 search_code calls in 62 with the
nudges delivered and 0 in 76 without. Text injected every turn and never acted
on is cost without effect. Machine-generated prompts (hook feedback,
slash-command expansions) still never arm a nudge.
See task ``keyword-detector-self-trigger-loop``.

Always exits 0 (non-blocking). Skipped via TAUSIK_SKIP_HOOKS=1.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _common import has_active_task as _has_active_task


CODING_INTENT_KEYWORDS = (
    # English
    r"\b(fix|add|create|build|implement|refactor|write|modify|update|change|remove|delete|rename|migrate|port)\b",
    r"\b(code|function|method|class|module|endpoint|api|component|feature|bug)\b",
    # Russian
    r"\b(напиши|добавь|сделай|создай|реализуй|поправ|почини|исправ|перепиши|удали|переименуй)\b",
    r"\b(функци[яюие]|метод|класс|модул[ьяе]|эндпойнт|компонент|фича|баг)\b",
)

QUESTION_PATTERNS = (
    r"^\s*(что\s+такое|как\s+работает|как\s+устроен|explain|what\s+is|how\s+does|how\s+do|why\s+does)",
    r"^\s*(покажи|show\s+me|расскажи|tell\s+me|describe)",
    r"^\s*(объясни|поясни|summarize|give\s+me\s+a\s+summary)",
)


# A prompt carrying this marker is machine-generated: either a hook's own
# additionalContext echoed back, or a slash-command body expanded by the
# harness. Both quote the trigger phrases above and must never re-arm a nudge.
_MACHINE_PROMPT_MARKERS = ("[TAUSIK ", "<command-name>", "<command-message>")


def _is_machine_prompt(prompt: str) -> bool:
    """True for harness-generated text: hook feedback, slash-command expansions."""
    if not prompt:
        return True
    if prompt.lstrip().startswith("/"):
        return True
    return any(marker in prompt for marker in _MACHINE_PROMPT_MARKERS)


def _has_coding_intent(prompt: str) -> bool:
    """Return True if the prompt looks like a coding request."""
    if not prompt:
        return False
    lowered = prompt.lower().strip()
    for pat in QUESTION_PATTERNS:
        if re.search(pat, lowered):
            return False
    for pat in CODING_INTENT_KEYWORDS:
        if re.search(pat, lowered):
            return True
    return False


_PAYLOAD: dict = {}


def _read_prompt() -> str:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, EOFError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    _PAYLOAD.update(data)
    value = data.get("prompt") or data.get("user_prompt") or data.get("message") or ""
    return value if isinstance(value, str) else ""


def _record_trusted_turn(project_dir: str, prompt: str, trusted_host: str | None) -> str | None:
    # Codex Stop is deliberately nonblocking and does not consume this ledger.
    # Do not open/migrate/write the project DB for an unused completion audit.
    # Mutation authorization remains in SessionStart and PreToolUse.
    if trusted_host != "cursor":
        return None
    thread_id = _PAYLOAD.get("session_id") or _PAYLOAD.get("thread_id")
    turn_id = _PAYLOAD.get("turn_id") or _PAYLOAD.get("request_id")
    if not isinstance(turn_id, str) or not turn_id:
        turn_id = None
    if not isinstance(thread_id, str) or not thread_id:
        return (
            f"[TAUSIK can_stop] Trusted {trusted_host} thread identity is missing; "
            "Stop audit is unavailable; tool authorization is checked independently."
        )
    scripts_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        from can_stop import record_trusted_turn
        from project_backend import SQLiteBackend
        from project_service import ProjectService
        from tausik_utils import utcnow_iso

        backend = SQLiteBackend(os.path.join(project_dir, ".tausik", "tausik.db"))
        try:
            # Commit invalidation separately: if recording the new turn fails,
            # Stop must not fall back to an older unconsumed request.
            with backend.transaction():
                backend._ex(
                    "UPDATE can_stop_turns SET consumed_at=COALESCE(consumed_at,?),"
                    "decision=COALESCE(decision,'superseded') WHERE host_instance=? "
                    "AND thread_id=? AND consumed_at IS NULL",
                    (utcnow_iso(), trusted_host, thread_id),
                )
            record_trusted_turn(
                ProjectService(backend),
                project_dir=project_dir,
                host_instance=trusted_host,
                thread_id=thread_id,
                turn_id=turn_id,
                prompt=prompt,
                payload=_PAYLOAD,
            )
        finally:
            backend.close()
    except Exception as exc:  # noqa: BLE001 - trusted Stop will refuse this turn
        return f"[TAUSIK can_stop] Stop audit unavailable: {type(exc).__name__}; chat completion is not blocked."
    return None


def _answer_budget_nudge(project_dir: str) -> str | None:
    """terse-answers-enforced-by-mechanism: score the answer the human just read.

    Here and not on Stop: a blocked Stop swallows the turn's output. Never blocks,
    never rewrites; a missing transcript or an answer within budget adds nothing.
    """
    path = _PAYLOAD.get("transcript_path")
    if not isinstance(path, str) or not path:
        return None
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from answer_shape import DEFAULT_BUDGET_WORDS, budget_nudge, last_final_answer
        from tausik_utils import load_effective_config

        budget = DEFAULT_BUDGET_WORDS
        value = load_effective_config(project_dir).get("answer_budget_words")
        if isinstance(value, int) and value > 0:
            budget = value
        return budget_nudge(last_final_answer(path), budget)
    except Exception:  # noqa: BLE001 — an advisory line must never break the prompt hook
        return None


def _answer_rules() -> str | None:
    """The answer rules on every human prompt: before the answer, not after a long one."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from answer_shape import rules_line

        return rules_line()
    except Exception:  # noqa: BLE001 — an advisory line must never break the prompt hook
        return None


def _explanation_format(prompt: str) -> str | None:
    """Add the format matrix only when the human asks for explanation or visualization."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from answer_shape import explanation_format_rule

        return explanation_format_rule(prompt)
    except Exception:  # noqa: BLE001 — an advisory line must never break the prompt hook
        return None


def main() -> int:
    # hook-stderr-encoding-locale-dependent: this hook's messages contain
    # non-ASCII, and their readability must not depend on how it was
    # launched. Local import: hooks/ is sys.path[0] only when run as a script.
    from _common import force_utf8_io

    force_utf8_io()

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--trusted-host")
    args, _ = parser.parse_known_args()

    if os.environ.get("TAUSIK_SKIP_HOOKS"):
        return 0

    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    tausik_db = os.path.join(project_dir, ".tausik", "tausik.db")
    if not os.path.exists(tausik_db):
        return 0

    prompt = _read_prompt()
    turn_notice = _record_trusted_turn(project_dir, prompt, args.trusted_host)
    if _is_machine_prompt(prompt) and turn_notice is None:
        return 0

    nudges = [turn_notice] if turn_notice else []

    if _has_coding_intent(prompt) and not _has_active_task(project_dir):
        nudges.append(
            "**[TAUSIK nudge]** This looks like a coding request but no TAUSIK task is active. "
            "Before writing code: run `tausik_task_list --status active` to check, "
            "or create a task via `/plan` (SENAR Rule 1, enforced by PreToolUse hook). "
            "Skipping this step means Write/Edit will be blocked."
        )

    budget_line = _answer_budget_nudge(project_dir)
    if budget_line:
        nudges.append(budget_line)
    rules = _answer_rules()
    if rules:
        nudges.append(rules)
    format_rule = _explanation_format(prompt)
    if format_rule:
        nudges.append(format_rule)

    if not nudges:
        return 0

    output = {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": "\n\n".join(nudges),
        }
    }
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())

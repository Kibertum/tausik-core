"""Task-package binding and freshness checks for execution leases."""

from __future__ import annotations

import json
import hashlib
import ntpath
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, cast

_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_TASK_ARGUMENT_BY_ROUTE = {
    "tausik_decide": "task_slug",
    "tausik_dead_end": "task_slug",
    "tausik_memory_add": "task_slug",
    "tausik_reason_step": "slug",
    "tausik_review_record": "task",
    "tausik_spec_link": "task_slug",
    "tausik_spec_unlink": "task_slug",
    "tausik_usage_event_log": "task_slug",
    "tausik_verify": "task_slug",
    "cli_task_mutation": "slug",
}
_REBIND_ROUTES = frozenset(
    {
        "tausik_task_start",
        "cli_task_start",
        # Contract edits must not strand the same thread on PACKAGE_STALE
        # before the agent can finish required complex fields or resume.
        "tausik_task_update",
        "cli_task_update",
    }
)
_SESSION_BOOTSTRAP_ROUTES = frozenset({"tausik_session_open", "tausik_session_start"})
_UNBOUND_TASK_ROUTES = frozenset({"tausik_task_add", "tausik_task_quick"})
# Fail-closed package freshness only for commit/push (and explicit protected shell).
_STRICT_PACKAGE_ROUTES = frozenset({"codex_protected_shell"})
_OPTIONAL_TASK_ARGUMENT_ROUTES = frozenset(
    {
        "tausik_decide",
        "tausik_dead_end",
        "tausik_memory_add",
        "tausik_usage_event_log",
        "tausik_verify",
    }
)
_CONDITIONAL_TASK_TARGET_ROUTES = frozenset(
    {"tausik_adapt_link", "tausik_actz_link", "tausik_actz_unlink"}
)
_PROJECT_LEVEL_ROUTES = frozenset(
    {
        "tausik_verify_cohort",
        "tausik_verify_hierarchy",
        "cli_verify_cohort",
        "cli_verify_hierarchy",
    }
)


def utc(instant: datetime | None = None) -> datetime:
    value = instant or datetime.now(timezone.utc)
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def iso(instant: datetime) -> str:
    return utc(instant).isoformat().replace("+00:00", "Z")


def normalized_project_hash(project_dir: str) -> str | None:
    raw = str(project_dir).strip()
    if not raw:
        return None
    if _WINDOWS_ABSOLUTE.match(raw):
        normalized = ntpath.normcase(ntpath.normpath(raw)).replace("\\", "/")
    else:
        normalized = os.path.normcase(os.path.realpath(os.path.abspath(raw))).replace("\\", "/")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def normalize_project_identity(project_dir: str) -> str:
    normalized = normalized_project_hash(project_dir)
    if normalized is None:
        from service_execution_lease import ExecutionLeaseError

        raise ExecutionLeaseError("IDENTITY_MISSING", "project path is empty")
    return normalized


def authorization_hash(arguments: Mapping[str, object]) -> str:
    encoded = json.dumps(arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def project_dir_from_tausik(svc: Any) -> str:
    return str(Path(svc.tausik_dir()).resolve().parent)


def active_task_package(svc: Any, *, include_payload: bool = False) -> dict[str, Any] | None:
    columns = ",p.payload_json" if include_payload else ""
    rows = svc.be._q(
        f"SELECT t.slug AS task_slug,p.fingerprint{columns} FROM tasks t "
        "LEFT JOIN task_context_packages p ON p.task_slug=t.slug WHERE t.status='active' "
        "ORDER BY t.started_at DESC,t.id DESC LIMIT 2"
    )
    return cast(
        dict[str, Any] | None,
        rows[0] if len(rows) == 1 else None,
    )


def _bound_task_package(svc: Any, slug: str) -> dict[str, Any] | None:
    return cast(
        dict[str, Any] | None,
        svc.be._q1(
            "SELECT t.slug AS task_slug,t.status,p.fingerprint,p.payload_json "
            "FROM tasks t LEFT JOIN task_context_packages p ON p.task_slug=t.slug "
            "WHERE t.slug=?",
            (slug,),
        ),
    )


def require_task_argument_binding(
    lease: Mapping[str, Any],
    route: str,
    arguments: Mapping[str, object],
    *,
    planning_metadata: bool = False,
) -> None:
    """Keep task-scoped mutations on the task selected by this thread."""
    if route in _REBIND_ROUTES or route in _UNBOUND_TASK_ROUTES:
        return
    if planning_metadata:
        return
    if route == "tausik_task_review" and "cohort" in arguments:
        route = "tausik_review_cohort"
    if route == "tausik_review_cohort":
        if lease.get("task_slug"):
            from service_execution_lease import ExecutionLeaseError

            raise ExecutionLeaseError(
                "TASK_BINDING_SCOPE",
                "task-bound lease cannot authorize project-level review cohort mutation",
            )
        return
    if route in _PROJECT_LEVEL_ROUTES:
        if lease.get("task_slug"):
            from service_execution_lease import ExecutionLeaseError

            raise ExecutionLeaseError(
                "TASK_BINDING_SCOPE",
                f"task-bound lease cannot authorize project-level route {route}",
            )
        return
    argument: str | None
    if route in _CONDITIONAL_TASK_TARGET_ROUTES:
        if arguments.get("target_type") != "task":
            return
        argument = "target_slug"
    else:
        argument = (
            "slug" if route.startswith("tausik_task_") else _TASK_ARGUMENT_BY_ROUTE.get(route)
        )
    if argument is None:
        return
    slug = arguments.get(argument)
    bound = lease.get("task_slug")
    if not isinstance(slug, str) or not slug:
        if route in _OPTIONAL_TASK_ARGUMENT_ROUTES:
            return
        from service_execution_lease import ExecutionLeaseError

        raise ExecutionLeaseError(
            "TASK_BINDING_MISSING", f"{route} requires explicit {argument} for a bound lease"
        )
    if slug != bound:
        from service_execution_lease import ExecutionLeaseError

        raise ExecutionLeaseError(
            "TASK_BINDING_MISMATCH",
            f"lease is bound to {bound!r}, not task {slug!r}",
        )


def allows_planning_metadata(svc: Any, route: str, arguments: Mapping[str, object]) -> bool:
    """Planning a new task does not require selecting it as implementation work."""
    from workflow_policy import is_strict

    if route not in {"tausik_task_plan", "tausik_task_log", "cli_task_mutation"}:
        return False
    if route == "cli_task_mutation" and arguments.get("action") not in {"plan", "log"}:
        return False
    if is_strict(svc.tausik_dir()):
        return False
    slug = arguments.get("slug")
    task = svc.be.task_get(slug) if isinstance(slug, str) else None
    return bool(task and task.get("status") == "planning")


def route_allows_package_bypass(route: str | None, lease: Mapping[str, Any] | None = None) -> bool:
    """Allow only lifecycle routes that establish session/task package context."""
    if route in _REBIND_ROUTES or route in _SESSION_BOOTSTRAP_ROUTES:
        return True
    return bool(route in _UNBOUND_TASK_ROUTES and lease is not None and not lease.get("task_slug"))


def route_requires_strict_package(route: str | None) -> bool:
    """True when PACKAGE_STALE must still fail closed (commit/push shell)."""
    return bool(route in _STRICT_PACKAGE_ROUTES)


def package_freshness_policy(route: str | None, lease: Mapping[str, Any] | None = None) -> str:
    """Return strict | rebind | advisory for package fingerprint checks.

    1.13.4 soften: ordinary Write/MCP continues on a stale package; only
    commit/push protected shells stay fail-closed. Rebind routes skip the
    freshness check so task_update/task_start can recover the binding.
    """
    if route_allows_package_bypass(route, lease):
        return "rebind"
    if route_requires_strict_package(route):
        return "strict"
    return "advisory"


def require_current_task_package(svc: Any, lease: Mapping[str, Any]) -> None:
    """Reject a lease whose persisted task snapshot is absent or out of date."""
    from service_execution_lease import ExecutionLeaseError

    slug = lease.get("task_slug")
    if not isinstance(slug, str) or not slug:
        active_rows = svc.be._q("SELECT slug FROM tasks WHERE status='active' ORDER BY slug")
        active_slugs = [
            str(row["slug"])
            for row in (active_rows or ())
            if isinstance(row, dict) and row.get("slug")
        ]
        n = len(active_slugs)
        if n == 1:
            raise ExecutionLeaseError(
                "PACKAGE_STALE",
                "lease is unbound while one task is active "
                f"({active_slugs[0]}); run task start {active_slugs[0]} to bind",
            )
        if n > 1:
            named = ", ".join(active_slugs)
            raise ExecutionLeaseError(
                "PACKAGE_STALE",
                f"lease is unbound while {n} tasks are active ({named}); "
                "run task start <slug> to bind one",
            )
        return
    bound = _bound_task_package(svc, slug)
    if bound is None or bound.get("status") != "active":
        raise ExecutionLeaseError("PACKAGE_STALE", "bound task is no longer active")
    if not bound.get("fingerprint") or not bound.get("payload_json"):
        raise ExecutionLeaseError(
            "PACKAGE_STALE", "bound active task has no persisted context package"
        )
    if lease.get("task_package_fingerprint") != bound["fingerprint"]:
        raise ExecutionLeaseError(
            "PACKAGE_STALE", "lease fingerprint differs from its bound task package"
        )
    try:
        from task_context_package import load_task_context_package, package_is_current

        package = load_task_context_package(svc, slug)
    except Exception as exc:
        raise ExecutionLeaseError("PACKAGE_STALE", f"stored package is corrupt: {exc}") from exc
    if package is None or not package_is_current(svc, package):
        raise ExecutionLeaseError(
            "PACKAGE_STALE", "task contract or selected memory changed after lease binding"
        )


def renewal_package_binding(
    svc: Any, existing: Mapping[str, Any] | None
) -> tuple[str | None, str | None]:
    """Validate and preserve a prior thread binding during lease renewal."""
    if existing is not None:
        slug = existing.get("task_slug")
        if isinstance(slug, str) and slug:
            bound = _bound_task_package(svc, slug)
            if bound is not None and bound.get("status") == "active":
                # Preserve exact thread provenance even if its package became stale.
                # Protected calls still fail PACKAGE_STALE, while task_start remains
                # the explicit recovery route that can refresh and rebind it.
                fingerprint = existing.get("task_package_fingerprint")
                return slug, fingerprint if isinstance(fingerprint, str) else None
    active = active_task_package(svc, include_payload=True)
    if active is not None:
        if not active.get("fingerprint") or not active.get("payload_json"):
            if existing is None:
                return None, None
            from service_execution_lease import ExecutionLeaseError

            raise ExecutionLeaseError(
                "PACKAGE_STALE", "unbound lease cannot renew: active task has no context package"
            )
        candidate = {
            "task_slug": active["task_slug"],
            "task_package_fingerprint": active.get("fingerprint"),
        }
        if existing is None:
            # A fresh host thread must be able to reach task_start, which is the
            # explicit package refresh/rebind route. Preserve the unique active
            # task identity here; protected work still fails PACKAGE_STALE until
            # that route refreshes the snapshot.
            return active["task_slug"], active["fingerprint"]
        require_current_task_package(svc, candidate)
        return active["task_slug"], active["fingerprint"]
    return None, None

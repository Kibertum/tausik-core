"""Residual-assurance closure gate for ``task done``."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def external_agent_review_enabled(service: Any) -> bool:
    """Whether this project explicitly opts into second-agent closure review."""
    from project_config import load_config

    section = load_config(service.tausik_dir()).get("review")
    return isinstance(section, dict) and section.get("external_agents") is True


def enforce_assurance_review(
    service: Any,
    task: dict[str, Any],
    slug: str,
    risk: dict[str, Any] | None,
    report: dict[str, Any],
) -> bool:
    """Append a blocking failure when the latest review cannot satisfy the route.

    Opt-in ``review.external_agents`` enables the residual-assurance gate for
    ordinary routes. A non-null ``hard_floor`` on the route always enforces
    (TauX TB-012): an L3 hard floor cannot be closed by silence or by a
    supplementary lower-level record alone.
    """
    from review_routing import build_review_route, review_record_blockers
    from stack_registry import registry_for_project
    from task_context_package import _assurance_projection, _review_route

    from workflow_policy import config_for, review_required

    if not review_required(config_for(service.tausik_dir())):
        return False

    stack = task.get("stack")
    stack_assurance = (
        registry_for_project(service.tausik_dir()).assurance_for(str(stack))
        if stack
        else {"profiles": [], "impact": {}}
    )
    assurance_declared = bool(
        task.get("assurance_profiles") is not None
        or task.get("assurance_impact") is not None
        or stack_assurance.get("profiles")
        or stack_assurance.get("impact")
    )
    assurance = _assurance_projection(service, task)
    review_route = _review_route(service, task, assurance)
    if risk is not None:
        from risk_l3_trigger import MIN_MEASURED_WEIGHT, measured_score, measured_weight
        from risk_model import LEVEL_HIGH

        measured_high = bool(
            measured_weight(risk) >= MIN_MEASURED_WEIGHT
            and (measured_score(risk) or 0) >= LEVEL_HIGH
        )
        if measured_high:
            review_route = build_review_route(
                assurance,
                measured_high=True,
                configured_extreme_floor=bool(review_route.get("deep")),
            )
    hard_floor = review_route.get("hard_floor")
    opted_in = external_agent_review_enabled(service)
    if not hard_floor and not opted_in:
        return False
    if not hard_floor and not assurance_declared:
        return False
    project_root = Path(service.tausik_dir()).resolve().parent
    blockers = review_record_blockers(service.be._conn, slug, review_route, project_root)
    if not blockers:
        return False
    report["blocking_failures"].append(
        {
            "stage": "review",
            "gate": "residual-assurance",
            "message": "; ".join(blockers),
        }
    )
    return True

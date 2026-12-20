"""One host-independent policy for the task workflow.

New projects use standard. Explicit legacy full projects retain strict behavior.
Memory-only remains a separate knowledge/backlog footprint, not proof of done.
"""

from __future__ import annotations

from typing import Any, Mapping

PROFILES = frozenset({"light", "standard", "strict"})
ADVISORY_GATES = frozenset(
    {
        "filesize",
        "class_surface",
        "tdd_order",
        "memory_route",
        "doc_coverage",
        "renar_drift_schema",
        "renar_drift_provenance",
        "check_adapt_supersession",
        "at_freshness",
        "claudemd_state_drift",
        "cross_model_parity",
    }
)


def select_gates(
    gates: list[dict[str, Any]], config: Mapping[str, Any], *, quick: bool = False
) -> list[dict[str, Any]]:
    profile = resolve_profile(config)
    selected = []
    for gate in gates:
        if gate["name"] in ADVISORY_GATES:
            if quick or profile == "light":
                continue
            if profile != "strict":
                gate = {**gate, "severity": "warn"}
        selected.append(gate)
    return selected


def resolve_profile(config: Mapping[str, Any]) -> str:
    raw = config.get("workflow_profile")
    if raw is None:
        return "strict" if config.get("governance_profile") == "full" else "standard"
    if not isinstance(raw, str) or raw not in PROFILES:
        raise ValueError("workflow_profile must be light, standard, or strict")
    return raw


def config_for(tausik_dir: str | None = None) -> dict[str, Any]:
    from project_config import load_config

    return load_config(tausik_dir) if tausik_dir is not None else load_config()


def is_strict(tausik_dir: str | None = None) -> bool:
    return resolve_profile(config_for(tausik_dir)) == "strict"


def signed_receipts(config: Mapping[str, Any]) -> bool:
    audit = config.get("audit") or {}
    if not isinstance(audit, dict):
        raise ValueError("audit must be an object")
    enabled = audit.get("signed_receipts", resolve_profile(config) == "strict")
    if not isinstance(enabled, bool):
        raise ValueError("audit.signed_receipts must be a boolean")
    return enabled


def review_routing_enabled(config: Mapping[str, Any]) -> bool:
    """Select detailed recommendations for an explicit, optional review."""
    review = config.get("review") or {}
    return resolve_profile(config) == "strict" or (
        isinstance(review, dict) and review.get("external_agents") is True
    )


# Legacy task-package callers use this name for the advisory routing choice.
review_required = review_routing_enabled


def ordinary_review_route(assurance: Mapping[str, Any]) -> dict[str, Any]:
    from review_routing import build_review_route

    result = build_review_route({**assurance, "depth": "L1", "hard_floor": None})
    result["reasons"] = ["standard workflow: checks required; external review is optional"]
    result["missing_inputs"] = []
    if assurance.get("hard_floor") or assurance.get("depth") == "L3":
        result["recommendation"] = "Review critical changes before release."
    return result

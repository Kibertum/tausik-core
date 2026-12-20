"""Read-only evidence freshness display; existing handles/cache decide reuse."""

from __future__ import annotations

from datetime import datetime, timezone

from project_root import root_from_service
from verify_cache import resolve_gate_signature
from verify_constants import DEFAULT_CACHE_TTL_S
from verify_files_hash import compute_files_hash
from verify_own_export import coverage_files
from verify_run_descriptor import descriptor_from_row


def evidence_projection(svc, slug, route=None):
    from review_cohort_receipt import cohort_review_blockers

    root = root_from_service(svc)
    blockers = cohort_review_blockers(svc.be._conn, slug, root, route)
    review = {
        "state": "unknown"
        if blockers is None
        else (
            "current"
            if not blockers
            else "stale"
            if any("stale" in b for b in blockers)
            else "blocked"
        ),
        "blockers": blockers,
        "closure_required": False,
    }
    row = svc.be._q1(
        "SELECT * FROM verification_runs WHERE task_slug=? "
        "AND (run_trigger='verify' OR run_trigger IS NULL) ORDER BY id DESC LIMIT 1",
        (slug,),
    )
    if not row:
        return {
            "verification": {"state": "unknown", "run_id": None},
            "review": review,
            "reuse": "Existing verification handle/cache rules remain authoritative",
        }
    state = "unknown"
    descriptor = descriptor_from_row(row)
    if row["exit_code"] != 0:
        state = "red"
    elif root and descriptor:
        from project_config import load_config

        ttl = load_config().get("verify_cache_ttl_seconds", DEFAULT_CACHE_TTL_S)
        age = (
            datetime.now(timezone.utc)
            - datetime.fromisoformat(row["ran_at"].replace("Z", "+00:00"))
        ).total_seconds()
        files = coverage_files(list(descriptor.files), slug)
        matches = bool(files) and row["files_hash"] == compute_files_hash(files, root=str(root))
        state = (
            "current"
            if matches
            and 0 <= age <= ttl
            and descriptor.gate_signature == resolve_gate_signature("verify")
            else "stale"
        )
    return {
        "verification": {
            "state": state,
            "run_id": row["id"],
            "replay_policy": row.get("replay_policy"),
            "presentation_policy": row.get("presentation_policy"),
        },
        "review": review,
        "reuse": "Freshness display grants no reuse; existing verification handle/cache rules apply",
    }

"""A budget check and the DONE transition share the same write transaction."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from delivery_budget import create, projection, reserve
from delivery_observation import observe
from project_backend import SQLiteBackend
from project_service import ProjectService
from tausik_utils import ServiceError
from test_delivery_budget import delivery as delivery


def ready(delivery):
    svc, root = delivery
    (root / "tests").mkdir()
    (root / "src.py").write_text("def accepts(value):\n    return value > 0\n")
    (root / "tests/test_src.py").write_text(
        "from src import accepts\ndef test_boundaries():\n    assert accepts(1)\n    assert not accepts(0)\n"
    )
    svc.task_update("work", complexity="simple", rollback_plan="Restore fixture")
    svc.task_start("work")
    svc.task_log("work", "AC-1: \u2713 bounded workflow and invalid-input refusal verified")
    create(svc, "work", review_limit=2, verify_limit=1)
    observe(svc, "work")
    result = svc.run_verify_for_task("work", ["src.py"], scope="standard")
    assert result["passed"], result
    return svc, root


def test_real_close_after_one_verify_needs_no_second_allowance(delivery):
    svc, _ = ready(delivery)
    svc.task_done("work", ac_verified=True, no_knowledge=True)
    assert svc.be.task_get("work")["status"] == "done"
    assert projection(svc.be._conn, "work")["used"]["verify"] == 1
    with pytest.raises(ServiceError, match="TERMINAL"):
        reserve(svc.be._conn, "work", "review", "too-late")


@pytest.mark.parametrize("profile", ["full", "memory-only"])
def test_concurrent_reservation_before_done_commit_prevents_closure(delivery, monkeypatch, profile):
    import service_task_done
    import memory_only_backlog
    import json

    svc, root = ready(delivery)
    checked = Event()
    release = Event()
    if profile == "memory-only":
        (root / ".tausik/config.json").write_text(json.dumps({"governance_profile": profile}))
    module = memory_only_backlog if profile == "memory-only" else service_task_done
    name = "try_light_close" if profile == "memory-only" else "enforce_assurance_review"
    original = getattr(module, name)

    def boundary(*args, **kwargs):
        result = original(*args, **kwargs) if profile == "full" else None
        checked.set()
        assert release.wait(10)
        return result if profile == "full" else original(*args, **kwargs)

    monkeypatch.setattr(module, name, boundary)

    def close():
        worker = ProjectService(SQLiteBackend(str(root / ".tausik/tausik.db")))
        try:
            return worker.task_done("work", ac_verified=True, no_knowledge=True)
        finally:
            worker.be.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(close)
        try:
            assert checked.wait(10), "closure never reached the final transaction boundary"
            operation = reserve(svc.be._conn, "work", "review", "racing-review")
        finally:
            release.set()
        with pytest.raises(ServiceError, match="RESUME_REQUIRED"):
            future.result(timeout=10)
    assert svc.be.task_get("work")["status"] == "active"
    assert (
        projection(svc.be._conn, "work")["operations"][-1]["operation_id"]
        == operation["operation_id"]
    )

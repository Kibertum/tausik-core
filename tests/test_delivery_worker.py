"""Resume a real service verification worker after its owner's session ends."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

from delivery_budget import create, projection, resume
from delivery_observation import observe
from test_delivery_budget import delivery as delivery


def test_real_inflight_verify_survives_two_sessions_without_redispatch(delivery, monkeypatch):
    svc, root = delivery
    (root / "payload.txt").write_text("expected")
    gate = root / "gate.py"
    gate.write_text(
        "from pathlib import Path\nimport time,sys\np=Path('.')\n"
        "(p/'started').write_text('one worker')\nend=time.monotonic()+20\n"
        "while not (p/'release').exists() and time.monotonic()<end: time.sleep(.01)\n"
        "assert (p/'release').exists()\nassert Path(sys.argv[1]).read_text()=='expected'\n"
        "(p/'checked').write_text('verified')\nprint('payload verified')\n",
        encoding="utf-8",
    )
    config = {
        "gates": {
            "delivery_probe": {
                "enabled": True,
                "severity": "block",
                "trigger": ["verify"],
                "files": ["*.txt"],
                "command": "python gate.py {files}",
                "timeout": 30,
            }
        }
    }
    (root / ".tausik/config.json").write_text(json.dumps(config), encoding="utf-8")
    svc.task_update("work", scope="payload.txt", relevant_files=json.dumps(["payload.txt"]))
    create(svc, "work", review_limit=2, verify_limit=1)
    observe(svc, "work")
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    code = "import sys,json;sys.path.insert(0,sys.argv[1]);from service_factory import get_service;s=get_service();r=s.run_verify_for_task('work',['payload.txt']);print(json.dumps({'passed':r['passed']}));s.be.close()"
    proc = subprocess.Popen(
        [sys.executable, "-c", code, str(scripts)],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    try:
        limit = time.monotonic() + 10
        while not (root / "started").exists() and proc.poll() is None and time.monotonic() < limit:
            time.sleep(0.02)
        assert (root / "started").exists(), proc.communicate(timeout=10)
        op = projection(svc.be._conn, "work")["operations"][0]
        assert op["state"] == "running"
        svc.session_end(host_session_id="first")
        monkeypatch.setenv("CODEX_THREAD_ID", "second")
        svc.session_start(host_session_id="second")
        observe(svc, "work")
        continued = resume(svc, "work", op["operation_id"])
        assert continued["owner_session"] != continued["observer_session"]
        assert continued["operation_id"] == op["operation_id"]
        (root / "release").write_text("continue existing worker")
        stdout, stderr = proc.communicate(timeout=15)
        assert proc.returncode == 0, (stdout, stderr)
        assert (root / "checked").read_text() == "verified"
        state = projection(svc.be._conn, "work")
        assert state["used"]["verify"] == 1
        assert len(state["operations"]) == 1
        # The real behavior probe ran; existing mandatory gates still determine
        # the overall verdict and the ledger must preserve that exact outcome.
        verdict = json.loads(stdout.decode().strip())["passed"]
        assert state["operations"][0]["state"] == ("passed" if verdict else "failed")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.communicate(timeout=10)

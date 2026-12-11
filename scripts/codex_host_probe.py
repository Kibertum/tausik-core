"""Inspect native Codex trust; optionally approve reviewed project hooks only."""

from __future__ import annotations

import argparse
import importlib
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time


class NativeHookProbe:
    """Bounded configuration RPC; never creates a model thread or tool lease."""

    def __init__(self, binary: str, cwd: str, timeout: float = 15):
        self.deadline = time.monotonic() + timeout
        self.process = subprocess.Popen(
            [binary, "app-server", "--stdio"],
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.responses: queue.Queue = queue.Queue()
        self.sequence = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            assert self.process.stdout is not None
            for line in self.process.stdout:
                try:
                    self.responses.put(json.loads(line))
                except ValueError:
                    continue
        finally:
            self.responses.put(None)

    def send(self, message):
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def call(self, method, params):
        self.sequence += 1
        self.send({"id": self.sequence, "method": method, "params": params})
        while True:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("native hook probe exceeded its total deadline")
            try:
                response = self.responses.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError("native hook probe exceeded its total deadline") from exc
            if response is None:
                raise RuntimeError("native configuration server closed")
            if not isinstance(response, dict) or response.get("id") != self.sequence:
                continue
            if "error" in response:
                raise RuntimeError(f"native RPC unavailable: {method}")
            return response.get("result")

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=3)
        if self.process.stdin is not None:
            self.process.stdin.close()
        if self.process.stdout is not None:
            self.process.stdout.close()


def summarize_hooks(response: object, project: str) -> dict:
    """Trust is observed from the native host, never inferred from config hashes."""
    if not isinstance(response, dict) or not isinstance(response.get("data"), list):
        raise ValueError("native hooks/list response has no data array")
    expected = os.path.normcase(os.path.realpath(Path(project) / ".codex/hooks.json"))
    hooks = []
    for entry in response["data"]:
        if not isinstance(entry, dict) or entry.get("errors"):
            raise ValueError("native host reported hook configuration errors")
        if not isinstance(entry.get("hooks"), list):
            raise ValueError("native hooks entry has no hooks array")
        for hook in entry.get("hooks", []):
            if not isinstance(hook, dict):
                raise ValueError("native hook is not an object")
            if hook.get("source") != "project":
                continue
            if not isinstance(hook.get("sourcePath"), str):
                raise ValueError("native hook source is missing")
            source = os.path.normcase(os.path.realpath(hook["sourcePath"]))
            if source != expected:
                raise ValueError("native project hook source differs from requested project")
            hooks.append(hook)
    trusted = sum(hook.get("trustStatus") == "trusted" for hook in hooks)
    ready = bool(hooks) and trusted == len(hooks)
    return {
        "project_hooks": len(hooks),
        "trusted_hooks": trusted,
        "untrusted_hooks": len(hooks) - trusted,
        "status": "hooks_trusted_live_identity_unverified"
        if ready
        else "mcp_mutations_unavailable",
        "live_identity_verified": False,
        "next_action": "Call session_open through the real host and verify updatedInput dispatch."
        if ready
        else "Review changed project hooks in this exact host and cwd; project trust is separate.",
    }


def reviewed_edits(response: dict, project: str) -> list[dict]:
    """Authorize only the exact generated commands and source-identical scripts."""
    summarize_hooks(response, project)
    root = Path(project).resolve()
    library = root if (root / "bootstrap/bootstrap_codex.py").is_file() else root / ".tausik-lib"
    sys.path.insert(0, str(library / "bootstrap"))
    build_codex_hooks = importlib.import_module("bootstrap_codex").build_codex_hooks

    profile = root / ".codex"
    manifest = json.loads((profile / "tausik-capability.json").read_text(encoding="utf-8"))
    from hooks.codex_capability import manifest_error

    reason = manifest_error(manifest)
    if reason is not None:
        raise ValueError(f"project capability is not ready: {reason}")
    for script in manifest["adapters"]:
        if (profile / "scripts/hooks" / script).read_bytes() != (
            library / "scripts/hooks" / script
        ).read_bytes():
            raise ValueError(f"deployed security adapter differs from reviewed source: {script}")
    interpreter = manifest["python_executable"]
    runtime = root / ".tausik/venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if os.path.normcase(os.path.realpath(interpreter)) != os.path.normcase(
        os.path.realpath(runtime)
    ):
        raise ValueError("hook interpreter differs from the project runtime")
    generated = build_codex_hooks(str(profile), interpreter)
    installed = json.loads((profile / "hooks.json").read_text(encoding="utf-8"))
    if installed.get("hooks") != generated:
        raise ValueError("project hook events or matchers differ from the generated profile")
    commands = {}
    for entries in generated.values():
        for entry in entries:
            for hook in entry["hooks"]:
                command = hook["command"]
                script = command.tausik_script
                if (profile / "scripts/hooks" / script).read_bytes() != (
                    library / "scripts/hooks" / script
                ).read_bytes():
                    raise ValueError(
                        f"deployed hook differs from reviewed framework source: {script}"
                    )
                commands[str(command)] = True
    native_hooks = [
        hook
        for entry in response["data"]
        for hook in entry["hooks"]
        if hook.get("source") == "project"
    ]
    if set(hook.get("command") for hook in native_hooks) != set(commands):
        raise ValueError("native hooks differ from the generated framework commands")
    edits = []
    for hook in native_hooks:
        if hook.get("trustStatus") == "trusted":
            continue
        key, digest = hook.get("key"), hook.get("currentHash")
        if (
            not isinstance(key, str)
            or not key.startswith(hook["sourcePath"] + ":")
            or not isinstance(digest, str)
            or not digest
        ):
            raise ValueError("native hook approval identity is invalid")
        edits.append(
            {
                "keyPath": "hooks.state." + json.dumps(key) + ".trusted_hash",
                "mergeStrategy": "replace",
                "value": digest,
            }
        )
    return edits


def probe(binary: str, project: str, *, cwd: str | None = None, approve: bool = False) -> dict:
    exact_cwd = cwd or project
    if os.path.normcase(os.path.realpath(exact_cwd)) != os.path.normcase(os.path.realpath(project)):
        raise ValueError("host cwd belongs to a different project")
    client = NativeHookProbe(binary, exact_cwd)
    try:
        client.call(
            "initialize",
            {
                "clientInfo": {"name": "tausik_hook_probe", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            },
        )
        client.send({"method": "initialized"})
        response = client.call("hooks/list", {"cwds": [exact_cwd]})
        if approve:
            edits = reviewed_edits(response, project)
            if edits:
                client.call("config/batchWrite", {"edits": edits, "reloadUserConfig": True})
                response = client.call("hooks/list", {"cwds": [exact_cwd]})
        return summarize_hooks(response, project)
    finally:
        client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--codex", required=True, help="Exact host Codex executable, not an assumed PATH version"
    )
    parser.add_argument("--project", required=True)
    parser.add_argument("--cwd", help="Exact cwd spelling from the host thread")
    parser.add_argument(
        "--approve-project-hooks",
        action="store_true",
        help="Approve only reviewed source-identical generated project hooks through native Codex",
    )
    args = parser.parse_args()
    try:
        result = probe(args.codex, args.project, cwd=args.cwd, approve=args.approve_project_hooks)
    except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
        result = {
            "status": "native_probe_unavailable",
            "live_identity_verified": False,
            "reason": str(exc),
        }
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "hooks_trusted_live_identity_unverified" else 1


if __name__ == "__main__":
    raise SystemExit(main())

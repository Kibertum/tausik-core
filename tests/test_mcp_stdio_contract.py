"""MCP stdio must distinguish call errors from a completed policy decision."""

import asyncio
import json
import sys
from pathlib import Path

import pytest


def test_project_stdio_distinguishes_call_errors_from_policy_denial(tmp_path):
    mcp = pytest.importorskip("mcp")
    from mcp.client.stdio import stdio_client

    root = Path(__file__).resolve().parents[1]
    state_dir = tmp_path / ".tausik"
    state_dir.mkdir()
    config = state_dir / "config.json"
    config.write_text(
        json.dumps(
            {
                "workflow_profile": "standard",
                "updates": {"check": False},
                "mcp": {"compact_tool_list": True},
            }
        ),
        encoding="utf-8",
    )
    server = mcp.StdioServerParameters(
        command=sys.executable,
        args=[
            str(root / "harness" / "claude" / "mcp" / "project" / "server.py"),
            "--project",
            str(tmp_path),
        ],
        env={
            "PYTHONPATH": str(root / "scripts"),
            "TAUSIK_DIR": str(state_dir),
            "TAUSIK_USER_CONFIG": str(config),
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    )

    async def exercise():
        async with stdio_client(server) as (read, write):
            async with mcp.ClientSession(read, write) as session:
                await session.initialize()
                compact = {tool.name: tool for tool in (await session.list_tools()).tools}
                compact_status = await session.call_tool("tausik_gates_status")

                # Both ads offer the same tools and routes. Only the deferred
                # schema/description changes for this representative read tool.
                settings = json.loads(config.read_text(encoding="utf-8"))
                settings["mcp"]["compact_tool_list"] = False
                config.write_text(json.dumps(settings), encoding="utf-8")
                full = {tool.name: tool for tool in (await session.list_tools()).tools}
                full_status = await session.call_tool("tausik_gates_status")
                assert full.keys() == compact.keys()
                for name in ("tausik_verify", "tausik_task_next"):
                    assert full[name].inputSchema == compact[name].inputSchema
                    assert len(compact[name].description) < len(full[name].description)
                on_demand = await session.call_tool("tausik_tool_schema", {"name": "tausik_verify"})
                assert full["tausik_verify"].description in on_demand.content[0].text
                assert (
                    full["tausik_gates_status"].description
                    != compact["tausik_gates_status"].description
                )
                assert not compact_status.isError and not full_status.isError
                assert full_status.content == compact_status.content
                added = await session.call_tool(
                    "tausik_task_add",
                    {
                        "slug": "probe",
                        "title": "Check the sample",
                        "goal": "Check the sample output",
                        "acceptance_criteria": "Sample shows the expected output.",
                    },
                )
                assert not added.isError
                started = await session.call_tool("tausik_task_start", {"slug": "probe"})
                assert not started.isError
                package_args = {"slug": "probe", "mode": "package"}
                compact_package = await session.call_tool("tausik_task_show", package_args)
                verbose_package = await session.call_tool(
                    "tausik_task_show", {**package_args, "verbose": True}
                )
                assert json.loads(compact_package.content[0].text)["projection"] == "brief"
                assert json.loads(verbose_package.content[0].text)["fingerprint"]
                invalid_verbose = await session.call_tool(
                    "tausik_task_show", {**package_args, "verbose": "false"}
                )
                assert invalid_verbose.isError is True

                for arguments, diagnostic in (
                    ({"slug": "probe", "extra": True}, "does not declare 'extra'"),
                    ({"slug": 42}, "not of type 'string'"),
                    ({"slug": "probe", "packet": "{"}, "packet must be a JSON object"),
                ):
                    result = await session.call_tool("tausik_task_show", arguments)
                    assert result.isError is True
                    assert diagnostic in result.content[0].text

                denial = await session.call_tool(
                    "tausik_task_done", {"slug": "probe", "ac_verified": False}
                )
                assert denial.isError is False
                report = json.loads(denial.content[0].text)
                assert report["ok"] is False
                assert report["blocking_failures"][0]["stage"] == "ac"

                status = await session.call_tool("tausik_task_show", {"slug": "probe"})
                assert status.isError is False
                assert "Status: active" in status.content[0].text

    asyncio.run(asyncio.wait_for(exercise(), timeout=20))

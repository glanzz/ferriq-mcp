import json
import subprocess
import sys

import pytest
from mcp.client import Client

from ferriq_mcp.server import build_server, parse_groups

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_default_groups():
    assert parse_groups(None) == ["verify", "simulate"]
    assert parse_groups("unit-tests,tutor") == ["unit_tests", "tutor"]
    assert len(parse_groups("all")) == 5
    with pytest.raises(SystemExit):
        parse_groups("nope")


async def tool_names(groups):
    async with Client(build_server(groups)) as client:
        return sorted(t.name for t in (await client.list_tools()).tools)


async def test_default_tool_list():
    assert await tool_names(parse_groups(None)) == [
        "check_equivalence",
        "check_state",
        "expectation",
        "inspect_circuit",
        "run_circuit",
        "sample",
    ]


async def test_all_tools_have_descriptions():
    async with Client(build_server(parse_groups("all"))) as client:
        tools = (await client.list_tools()).tools
    assert len(tools) == 12
    assert all(t.description and len(t.description) > 40 for t in tools)


async def test_tool_annotations_and_titles():
    groups = parse_groups("verify,simulate,hardware,tutor")
    async with Client(build_server(groups)) as client:
        tools = (await client.list_tools()).tools
    assert len(tools) == 10
    non_idempotent = {"sample", "run_noisy"}
    for tool in tools:
        assert tool.title, f"{tool.name} is missing a title"
        assert tool.annotations is not None, f"{tool.name} is missing annotations"
        assert tool.annotations.read_only_hint is True, f"{tool.name} should be read-only"
        assert tool.annotations.destructive_hint is False, f"{tool.name} should be non-destructive"
        assert tool.annotations.open_world_hint is False, f"{tool.name} should be closed-world"
        assert tool.annotations.idempotent_hint is (tool.name not in non_idempotent), (
            f"{tool.name} has unexpected idempotent_hint={tool.annotations.idempotent_hint}"
        )


async def test_call_and_error(bell):
    async with Client(build_server(parse_groups(None))) as client:
        ok = await client.call_tool("check_state", {"circuit": bell, "target": {"00": 1, "11": 1}})
        assert not ok.is_error
        assert json.loads(ok.content[0].text)["matches"] is True
        bad = await client.call_tool(
            "sample", {"circuit": "OPENQASM 2.0;\nqreg q[1];\nfoo q[0];", "shots": 5}
        )
        assert bad.is_error
        assert "line 3" in bad.content[0].text


def test_command_line_version():
    out = subprocess.run([sys.executable, "-m", "ferriq_mcp", "--version"], capture_output=True, text=True)
    assert out.stdout.startswith("ferriq-mcp ")


def test_command_line_list_tools():
    out = subprocess.run([sys.executable, "-m", "ferriq_mcp", "--list-tools"], capture_output=True, text=True)
    assert out.returncode == 0
    for group in ("verify (default)", "simulate (default)", "hardware", "tutor", "unit-tests"):
        assert group in out.stdout
    for tool in (
        "check_equivalence",
        "check_state",
        "run_circuit",
        "sample",
        "expectation",
        "inspect_circuit",
        "list_devices",
        "run_noisy",
        "step_through",
        "explain_gate",
        "check_expectations",
        "write_test",
    ):
        assert tool in out.stdout

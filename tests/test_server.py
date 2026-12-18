import json
import subprocess
import sys

import pytest
from mcp.client import Client

from conftest import GHZ, S2
from ferriq_mcp.server import build_server, parse_groups

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_default_groups():
    assert parse_groups(None) == ["verify", "simulate"]
    assert parse_groups("spec,tutor") == ["spec", "tutor"]
    assert len(parse_groups("all")) == 5
    with pytest.raises(SystemExit):
        parse_groups("nope")
    for old in ("unit-tests", "flow"):
        with pytest.raises(SystemExit, match="now called spec"):
            parse_groups(old)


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
    assert len(tools) == 13
    assert all(t.description and len(t.description) > 40 for t in tools)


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


async def test_spec_group_is_opt_in():
    async with Client(build_server(parse_groups(None))) as client:
        assert "check_spec" not in {t.name for t in (await client.list_tools()).tools}
        assert "check_spec" not in (client.instructions or "")
    async with Client(build_server(parse_groups("spec,verify,simulate"))) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert "check_spec" in tools
        assert "ESTABLISHED" in tools["check_spec"].description
        assert {"draft_spec", "check_spec", "write_test"} <= set(tools)
        assert "check_expectations" not in tools
        assert "draft_spec" in client.instructions and "check_spec" in client.instructions


async def test_check_spec_call():
    async with Client(build_server(parse_groups("spec"))) as client:
        out = await client.call_tool(
            "check_spec",
            {"circuit": GHZ, "facts": [{"kind": "state", "values": {"000": S2, "111": S2}}]},
        )
        assert not out.is_error
        assert json.loads(out.content[0].text)["status"] == "PASS"
        # an unusable circuit is a structured ERROR report, not a tool failure
        out = await client.call_tool(
            "check_spec", {"circuit": "nope", "facts": [{"kind": "never", "bitstrings": ["0"]}]}
        )
        assert not out.is_error
        assert json.loads(out.content[0].text)["status"] == "ERROR"

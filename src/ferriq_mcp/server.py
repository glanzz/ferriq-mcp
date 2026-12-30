"""The ferriq-mcp server: picks tool groups and runs over stdio."""

from __future__ import annotations

import argparse
import importlib
import os

from mcp.server.mcpserver import MCPServer

from . import __version__
from .groups import DEFAULT_GROUPS, GROUPS

INSTRUCTIONS = """Ferriq runs quantum circuits exactly on this machine. Pass circuits as
OpenQASM 2.0 text. Bit strings put qubit 0 on the right, as in Qiskit.
Use check_equivalence or check_state to confirm that a circuit you wrote does
what was asked before you present it."""


def parse_groups(value: str | None) -> list[str]:
    if not value:
        return list(DEFAULT_GROUPS)
    names = [v.strip().replace("-", "_") for v in value.split(",") if v.strip()]
    if names == ["all"]:
        return list(GROUPS)
    unknown = [n for n in names if n not in GROUPS]
    if unknown:
        raise SystemExit(
            f"ferriq-mcp: unknown tool group {', '.join(unknown)}. "
            f"Groups: {', '.join(g.replace('_', '-') for g in GROUPS)}, or all."
        )
    return names


def build_server(groups: list[str]) -> MCPServer:
    server = MCPServer(name="ferriq", version=__version__, instructions=INSTRUCTIONS)
    for group in groups:
        importlib.import_module(f".groups.{group}", __package__).register(server)
    return server


class _ToolRecorder:
    def __init__(self) -> None:
        self.tools: list = []

    def tool(self, *args, **kwargs):
        def record(fn):
            self.tools.append(fn)
            return fn

        return record


def format_tools_listing() -> str:
    sections: list[tuple[str, list[tuple[str, str]]]] = []
    max_name = 0
    for group in GROUPS:
        recorder = _ToolRecorder()
        importlib.import_module(f".groups.{group}", __package__).register(recorder)
        label = group.replace("_", "-")
        if group in DEFAULT_GROUPS:
            label = f"{label} (default)"
        entries = []
        for fn in recorder.tools:
            summary = (fn.__doc__ or "").strip().splitlines()[0] if fn.__doc__ else ""
            entries.append((fn.__name__, summary))
            max_name = max(max_name, len(fn.__name__))
        sections.append((label, entries))

    lines: list[str] = []
    for label, entries in sections:
        lines.append(label)
        for name, summary in entries:
            lines.append(f"  {name:<{max_name}}  {summary}" if summary else f"  {name}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ferriq-mcp", description=__doc__)
    parser.add_argument(
        "--tools",
        default=os.environ.get("FERRIQ_MCP_TOOLS"),
        help="Comma-separated tool groups: verify, simulate, hardware, tutor, unit-tests, "
        "or all. Default: verify,simulate. Also read from FERRIQ_MCP_TOOLS.",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Print each tool group and its tools, then exit.",
    )
    parser.add_argument("--version", action="version", version=f"ferriq-mcp {__version__}")
    args = parser.parse_args(argv)
    if args.list_tools:
        print(format_tools_listing())
        return
    build_server(parse_groups(args.tools)).run("stdio")

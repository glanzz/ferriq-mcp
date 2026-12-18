"""The ferriq-mcp server: picks tool groups and runs over stdio."""

from __future__ import annotations

import argparse
import importlib
import os

from mcp.server.mcpserver import MCPServer

from . import __version__
from .groups import DEFAULT_GROUPS, GROUPS, RENAMED

INSTRUCTIONS = """Ferriq runs quantum circuits exactly on this machine. Pass circuits as
OpenQASM 2.0 text. Bit strings put qubit 0 on the right, as in Qiskit.
Use check_equivalence or check_state to confirm that a circuit you wrote does
what was asked before you present it."""

SPEC_INSTRUCTIONS = """
When you write or change a circuit for a user, give it a spec: the facts it
must meet to do what was asked. Call draft_spec with the circuit and the
request; it proposes facts filled in from what the circuit does, marked
observed. Compare each with the request, then drop, correct or keep it and
mark the ones you keep "source": "request". Call check_spec when results are
in, after any change, and before you present or save the circuit. Report its
status and coverage as they are: a PASS establishes only the properties
marked ESTABLISHED, and an ERROR means nothing was concluded, so never put a
value of your own in its place. Use write_test only when the user wants a
pytest file."""


def parse_groups(value: str | None) -> list[str]:
    if not value:
        return list(DEFAULT_GROUPS)
    names = [v.strip().replace("-", "_") for v in value.split(",") if v.strip()]
    if names == ["all"]:
        return list(GROUPS)
    renamed = [n for n in names if n in RENAMED]
    if renamed:
        raise SystemExit(
            "ferriq-mcp: "
            + "; ".join(f"the {n.replace('_', '-')} group is now called {RENAMED[n]}" for n in renamed)
            + "."
        )
    unknown = [n for n in names if n not in GROUPS]
    if unknown:
        raise SystemExit(
            f"ferriq-mcp: unknown tool group {', '.join(unknown)}. "
            f"Groups: {', '.join(g.replace('_', '-') for g in GROUPS)}, or all."
        )
    return names


def build_server(groups: list[str]) -> MCPServer:
    instructions = INSTRUCTIONS + (SPEC_INSTRUCTIONS if "spec" in groups else "")
    server = MCPServer(name="ferriq", version=__version__, instructions=instructions)
    for group in groups:
        importlib.import_module(f".groups.{group}", __package__).register(server)
    return server


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ferriq-mcp", description=__doc__)
    parser.add_argument(
        "--tools",
        default=os.environ.get("FERRIQ_MCP_TOOLS"),
        help="Comma-separated tool groups: verify, simulate, hardware, tutor, spec, "
        "or all. Default: verify,simulate. Also read from FERRIQ_MCP_TOOLS.",
    )
    parser.add_argument("--version", action="version", version=f"ferriq-mcp {__version__}")
    args = parser.parse_args(argv)
    build_server(parse_groups(args.tools)).run("stdio")

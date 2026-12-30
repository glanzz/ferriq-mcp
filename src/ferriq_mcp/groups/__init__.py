"""Tool groups. Each module has a `register(server)` function."""

from mcp.types import ToolAnnotations

GROUPS = ("verify", "simulate", "hardware", "tutor", "unit_tests")
DEFAULT_GROUPS = ("verify", "simulate")


def register_read_only_tool(server, fn, title: str, *, idempotent: bool = True) -> None:
    """Register a read-only local MCP tool with its title and annotations."""
    server.tool(
        title=title,
        annotations=ToolAnnotations(
            title=title,
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=idempotent,
            open_world_hint=False,
        ),
    )(fn)

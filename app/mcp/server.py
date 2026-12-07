"""JobPilot MCP server. Tools are classified before the process serves anyone."""

from __future__ import annotations

import asyncio

from fastmcp import FastMCP

from app.errors import UnknownToolError
from app.mcp.registry import tool_class

mcp = FastMCP("JobPilot-MCP")


def register() -> None:
    """Import the tool modules so their decorators attach to ``mcp``."""
    # הייבוא בתחתית מונע מעגל: הכלים צריכים את האובייקט mcp שכבר נוצר
    from app.mcp import read_tools, write_tools

    _ = (read_tools, write_tools)


async def assert_tools_classified() -> list[str]:
    """Refuse to serve a tool that is unclassified or whose name contains ``send``."""
    listed = await mcp.list_tools()
    names = [tool.name for tool in listed]
    if not names:
        raise RuntimeError("mcp server has no tools")
    for name in names:
        try:
            tool_class(name)
        except UnknownToolError as exc:
            raise RuntimeError(f"refusing to start: {exc}") from exc
    return names


def main() -> None:
    """Check the registry, then serve stdio. The banner stays off."""
    asyncio.run(assert_tools_classified())
    mcp.run(transport="stdio", show_banner=False)


register()


if __name__ == "__main__":
    main()

"""Load JobPilot MCP tools and split them. WRITE tools are never retried."""

from __future__ import annotations

import asyncio
import shlex
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from langchain.mcp import MCPAdapter
from langchain_core.tools import BaseTool, StructuredTool

from app.mcp.registry import tool_class
from app.settings import Settings

ToolRunner = Callable[..., Awaitable[Any]]


@dataclass
class LoadedTools:
    """READ tools may be retried. WRITE tools are the originals, with no retry wrapper."""

    read: list[BaseTool]
    write: list[BaseTool]


def server_config(settings: Settings) -> dict[str, Any]:
    """Stdio config. ``{python}`` becomes this interpreter."""
    command = settings.mcp_server_command.replace("{python}", sys.executable)
    return {"mcpServers": {"jobpilot": {"command": command, "args": shlex.split(settings.mcp_server_args)}}}


async def load_tools(settings: Settings, target: Any | None = None) -> LoadedTools:
    """Discover tools, classify the final names, and wrap only the READ tools."""
    chosen = server_config(settings) if target is None else target
    async with MCPAdapter(chosen) as adapter:
        discovered = await adapter.list_tools()
    read: list[BaseTool] = []
    write: list[BaseTool] = []
    for tool in discovered:
        kind = tool_class(tool.name)
        if kind == "read":
            read.append(_with_read_policy(tool, settings))
        else:
            tool.metadata = {**(tool.metadata or {}), "jobpilot_class": "write", "jobpilot_retry": False}
            write.append(tool)
    return LoadedTools(read=read, write=write)


def _with_read_policy(tool: BaseTool, settings: Settings) -> BaseTool:
    """Timeout plus retries for timeouts only. Any other failure becomes a short tool message."""

    async def _run(**kwargs: Any) -> Any:
        attempts = settings.tool_max_retries + 1
        last = "TimeoutError"
        for attempt in range(attempts):
            try:
                return await asyncio.wait_for(tool.ainvoke(kwargs), timeout=settings.tool_timeout_seconds)
            except TimeoutError:
                last = "TimeoutError"
                if attempt + 1 == attempts:
                    break
            except Exception as exc:
                return _failure(tool.name, type(exc).__name__)
        return _failure(tool.name, last)

    wrapped = StructuredTool(
        name=tool.name,
        description=tool.description,
        args_schema=tool.args_schema,
        coroutine=_run,
        response_format=getattr(tool, "response_format", "content"),
        metadata={**(tool.metadata or {}), "jobpilot_class": "read", "jobpilot_retry": True},
    )
    return wrapped


def _failure(name: str, error_name: str) -> tuple[str, None]:
    """The text a model is allowed to see. No exception body and no secrets."""
    return (f"{name} unavailable ({error_name}); do not guess.", None)


def describe(loaded: LoadedTools) -> list[tuple[str, str]]:
    """Pairs of tool name and class, for a startup check."""
    rows = [(tool.name, "read") for tool in loaded.read]
    rows.extend((tool.name, "write") for tool in loaded.write)
    return sorted(rows)


# שומר את החתימה גלויה לבדיקות שמוודאות שכלי כתיבה לא עטופים
RetryWrapper = ToolRunner

"""Load JobPilot MCP tools and split them. WRITE tools are never retried."""

from __future__ import annotations

import asyncio
import os
import shlex
import sys
import warnings
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool

from app.mcp.registry import tool_class
from app.settings import Settings

# האזהרה היא על הסטטוס של החבילה, לא על תקלה בקריאה
warnings.filterwarnings("ignore", message=".*langchain.mcp.*beta.*")
from langchain.mcp import MCPAdapter  # noqa: E402


@dataclass
class LoadedTools:
    """READ tools may be retried. WRITE tools are the originals, with no retry wrapper."""

    read: list[BaseTool]
    write: list[BaseTool]


def server_config(settings: Settings) -> dict[str, Any]:
    """Stdio config. ``{python}`` becomes this interpreter."""
    command = settings.mcp_server_command.replace("{python}", sys.executable)
    # ה-SDK מעביר לילד רק סביבה מצומצמת. בלי זה הסוד והמסד נעלמים כשאין קובץ .env
    return {
        "mcpServers": {
            "jobpilot": {
                "command": command,
                "args": shlex.split(settings.mcp_server_args),
                "env": child_env(settings),
            }
        }
    }


def child_env(settings: Settings) -> dict[str, str]:
    """Values the MCP child must see even when they exist only in the parent process."""
    env: dict[str, str] = {}
    if settings.approval_secret is not None:
        env["APPROVAL_SECRET"] = settings.approval_secret.get_secret_value()
    if settings.database_url.strip():
        env["DATABASE_URL"] = settings.database_url
    env["APP_ENV"] = settings.app_env
    env["JOBS_SOURCE"] = settings.jobs_source
    if settings.exa_api_key is not None:
        env["EXA_API_KEY"] = settings.exa_api_key.get_secret_value()
    if settings.tavily_api_key is not None:
        env["TAVILY_API_KEY"] = settings.tavily_api_key.get_secret_value()
    # שומרים משתני בסיס שהתהליך עצמו צריך, אם הם כבר קיימים אצל ההורה
    for key in ("PATH", "HOME", "LANG", "LC_ALL", "VIRTUAL_ENV"):
        value = os.environ.get(key)
        if value:
            env[key] = value
    return env


async def load_tools(settings: Settings, target: Any | None = None) -> LoadedTools:
    """Discover tools, classify the final names, and wrap only the READ tools."""
    async with open_mcp(settings, target) as loaded:
        return loaded


@asynccontextmanager
async def open_mcp(settings: Settings, target: Any | None = None) -> AsyncIterator[LoadedTools]:
    """Keep the MCP session open. Callers use the tools before leaving the block."""
    # היציאה מה-with סוגרת את התהליך. הכלים לא חיים אחריה
    chosen = server_config(settings) if target is None else target
    async with MCPAdapter(chosen) as adapter:
        discovered = await adapter.list_tools()
        yield _classify(discovered, settings)


def _classify(discovered: list[BaseTool], settings: Settings) -> LoadedTools:
    """Split the session tools. READ tools get the timeout policy. WRITE tools do not."""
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
                result = await asyncio.wait_for(tool.ainvoke(kwargs), timeout=settings.tool_timeout_seconds)
            except TimeoutError:
                last = "TimeoutError"
                if attempt + 1 == attempts:
                    break
                # ההשהיה מההגדרות. אפס לא ישן, כדי שבדיקות יישארו מיידיות
                if settings.tool_retry_delay_seconds > 0:
                    await asyncio.sleep(settings.tool_retry_delay_seconds)
                continue
            except Exception as exc:
                return _failure(tool.name, type(exc).__name__)
            # כלי MCP מחזיר לפעמים (תוכן, artifact). המודל צריך את התוכן.
            if isinstance(result, tuple) and len(result) == 2:
                return result[0]
            return result
        return _failure(tool.name, last)

    schema = tool.args_schema if tool.args_schema is not None else {"type": "object", "properties": {}}
    wrapped = StructuredTool(
        name=tool.name,
        description=tool.description,
        args_schema=schema,
        coroutine=_run,
        response_format="content",
        metadata={**(tool.metadata or {}), "jobpilot_class": "read", "jobpilot_retry": True},
    )
    return wrapped


def _failure(name: str, error_name: str) -> str:
    """The text a model is allowed to see. No exception body and no secrets."""
    return f"{name} unavailable ({error_name}); do not guess."


def describe(loaded: LoadedTools) -> list[tuple[str, str]]:
    """Pairs of tool name and class, for a startup check."""
    rows = [(tool.name, "read") for tool in loaded.read]
    rows.extend((tool.name, "write") for tool in loaded.write)
    return sorted(rows)

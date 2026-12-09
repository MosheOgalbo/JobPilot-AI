"""Example 04 (client) - load MCP tools with LangChain, split READ_ONLY_TOOLS vs WRITE_TOOLS, gate writes.

Run:  python examples/ex04_mcp_read_write.py      (starts ex04_mcp_server.py over stdio; no model needed)

Up to date (verified 2026-12-06): LangChain now ships MCP support in `langchain.mcp` (`MCPAdapter`, beta,
`pip install "langchain[mcp]"`), replacing the standalone `langchain-mcp-adapters` / `MultiServerMCPClient`
used in the course. Note: langchain-mcp-adapters 0.3.2 requires mcp<2, while langchain[mcp] pulls mcp 2.x,
so pick ONE of them per environment.

Sources (adapted, not copied):
- Course: cmdguide/e05g_mcp.py (MultiServerMCPClient), project/support_app_solution/app/tools.py (READ/WRITE lists)
- Official: https://docs.langchain.com/oss/python/langchain/mcp            (MCPAdapter, list_tools, transports)
- Official: https://docs.langchain.com/oss/python/migrate/langchain-mcp-adapters
"""

from __future__ import annotations

import asyncio
import os
import sys
import warnings
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool

# langchain.mcp בגרסת בטא ומדפיס אזהרה פעם אחת; משתיקים אותה בדמו בלבד
warnings.filterwarnings("ignore", message=".*langchain.mcp.*beta.*")
from langchain.mcp import MCPAdapter  # noqa: E402

try:
    from examples.approval_token import issue_approval
except ImportError:
    from approval_token import issue_approval  # type: ignore[no-redef]

# מקור אמת יחיד לסיווג הכלים (בפרויקט: app/mcp/registry.py)
READ_ONLY_TOOLS = frozenset({"search_jobs", "validate_link"})
WRITE_TOOLS = frozenset({"gmail_create_draft"})
# נתיב קובץ השרת; Path => MCPAdapter מפעיל אותו כתהליך stdio
SERVER = Path(__file__).resolve().parent / "ex04_mcp_server.py"


def split_tools(tools: list[BaseTool]) -> tuple[dict[str, BaseTool], dict[str, BaseTool]]:
    """Split by the registry; an unclassified tool or any name containing 'send' is an error (fail closed)."""
    read: dict[str, BaseTool] = {}
    write: dict[str, BaseTool] = {}
    for tool in tools:
        # אין כלי שליחה בפרויקט, בשום מצב
        if "send" in tool.name:
            raise RuntimeError(f"forbidden tool name: {tool.name}")
        # מסווגים לפי הרשימות
        if tool.name in READ_ONLY_TOOLS:
            read[tool.name] = tool
        elif tool.name in WRITE_TOOLS:
            write[tool.name] = tool
        else:
            # כלי לא מוכר: מסרבים (ברירת מחדל בטוחה)
            raise RuntimeError(f"unclassified tool: {tool.name}")
    return read, write


async def call(tool: BaseTool, args: dict[str, Any]) -> str:
    """Call a tool and turn a refusal into text (MCP tool errors come back as errors, not crashes)."""
    try:
        # כלי MCP הם אסינכרוניים בלבד => ainvoke
        out = await tool.ainvoke(args)
        return str(out)
    except Exception as exc:
        # שגיאת כלי (למשל סירוב לכתיבה) מוצגת כטקסט מבוקר
        return f"ERROR {type(exc).__name__}: {exc}"


def _stdio_target(target: Any) -> Any:
    """Pass APPROVAL_SECRET into the child. A Path target otherwise inherits a sanitized env."""
    if not isinstance(target, Path):
        return target
    env: dict[str, str] = {}
    secret = os.environ.get("APPROVAL_SECRET")
    if secret:
        # בלי זה הילד חותם עם סוד הדמו, וההורה עם הסוד של הסביבה
        env["APPROVAL_SECRET"] = secret
    return {
        "mcpServers": {
            "demo": {"command": sys.executable, "args": [str(target)], "env": env},
        }
    }


async def demo(target: Any = SERVER) -> dict[str, str]:
    """List tools, split them, run READ freely, and show the WRITE gate in action."""
    # פותחים חיבור לשרת; הכלים ממשיכים לעבוד רק בתוך ה-context
    async with MCPAdapter(_stdio_target(target)) as adapter:
        # מגלים את הכלים ומקבלים אותם ככלי LangChain
        tools = await adapter.list_tools()
        read, write = split_tools(tools)
        print("READ tools :", sorted(read))
        print("WRITE tools:", sorted(write))
        # כלי קריאה: רצים בלי אישור
        jobs = await call(read["search_jobs"], {"keyword": "backend"})
        # הארגומנטים של הכתיבה שהמשתמש אמור לאשר
        args = {"subject": "Backend Engineer application", "body": "Hello JFrog team..."}
        # ניסיון כתיבה בלי אישור: השרת מסרב
        no_approval = await call(write["gmail_create_draft"], args)
        # המשתמש אישר => מנפיקים טוקן חתום הקשור לארגומנטים האלה בדיוק
        token = issue_approval("gmail_create_draft", args)
        approved = await call(write["gmail_create_draft"], {**args, "approval_id": token})
        # שימוש חוזר באותו טוקן: נדחה (חד-פעמי)
        replay = await call(write["gmail_create_draft"], {**args, "approval_id": token})
        # שינוי הארגומנטים אחרי האישור: נדחה (החתימה לא תואמת)
        tampered = await call(
            write["gmail_create_draft"],
            {**args, "body": "changed!", "approval_id": issue_approval("gmail_create_draft", args)},
        )
    results = {"read": jobs, "no_approval": no_approval, "approved": approved, "replay": replay, "tampered": tampered}
    for key, value in results.items():
        print(f"{key:12}: {value[:110]}")
    return results


if __name__ == "__main__":
    asyncio.run(demo())

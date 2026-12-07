"""Example 04 (server) - a tiny local MCP server with READ tools and one WRITE tool.

Run by the client (ex04_mcp_read_write.py) over stdio, or in-process for tests.

Note (verified 2026-12-06): `mcp` 2.x renamed FastMCP to MCPServer (`mcp.server.mcpserver`), so the course's
`from mcp.server.fastmcp import FastMCP` only works with mcp<2. `langchain[mcp]` installs the standalone
`fastmcp` package, which we use here.

Sources (adapted, not copied):
- Course: cmdguide/mcp_fx_server.py, demo10/extras/mcp_tiny_server.py (demo 10a)
- Official: https://gofastmcp.com/servers/tools  (FastMCP, Apache-2.0)
- Official: https://py.sdk.modelcontextprotocol.io/v2/migration/  (FastMCP -> MCPServer rename in mcp 2.x)
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

# מאפשרים import של approval_token גם כשהשרת רץ כתהליך נפרד
sys.path.insert(0, str(Path(__file__).resolve().parent))
from approval_token import verify_approval

# שם השרת
mcp = FastMCP("JobPilot-Demo-MCP")
# אישורים שכבר נוצלו (בפרויקט: עמודת used_at בטבלת approvals)
USED_APPROVALS: set[str] = set()
# "מסד" טיוטות בזיכרון
DRAFTS: list[dict[str, str]] = []
# משרות לדוגמה (בפרויקט: Greenhouse API או fixtures)
JOBS = [
    {"id": "jf-1", "company": "JFrog", "title": "Backend Engineer", "location": "Tel Aviv"},
    {"id": "tb-7", "company": "Taboola", "title": "ML Engineer", "location": "Tel Aviv"},
]


@mcp.tool
def search_jobs(keyword: Annotated[str, "Word to look for in the job title, e.g. Backend"]) -> list[dict[str, str]]:
    """READ: list demo jobs whose title contains the keyword."""
    # חיפוש פשוט לפי מילה בכותרת, בלי תלות ברישיות
    return [j for j in JOBS if keyword.lower() in j["title"].lower()]


@mcp.tool
def validate_link(url: Annotated[str, "http(s) URL to check"]) -> dict[str, object]:
    """READ: a fake link check (the real one does HEAD then GET with a 5 s timeout)."""
    # בדיקה מדומה: רק כתובות https נחשבות תקינות בדמו
    return {"url": url, "ok": url.startswith("https://")}


@mcp.tool
def gmail_create_draft(
    subject: Annotated[str, "Email subject"],
    body: Annotated[str, "Email body"],
    approval_id: Annotated[str, "Signed approval token issued after the user approved"] = "",
) -> str:
    """WRITE: create a DRAFT (never sends). Refuses without a valid, unused approval bound to these args."""
    # בודקים את האישור מול הארגומנטים המדויקים שהגיעו
    reason = verify_approval(approval_id, "gmail_create_draft", {"subject": subject, "body": body}, USED_APPROVALS)
    # אישור לא תקין: מסרבים בשגיאה מבוקרת (בפרויקט: גם שורת audit עם outcome=refused)
    if reason:
        raise ToolError(f"refused: {reason}")
    # רק עכשיו כותבים
    DRAFTS.append({"subject": subject, "body": body})
    return f"draft #{len(DRAFTS)} created (not sent)"


if __name__ == "__main__":
    # תעבורת stdio: הלקוח מפעיל את הקובץ כתהליך ומדבר איתו דרך stdin/stdout
    mcp.run(transport="stdio", show_banner=False)

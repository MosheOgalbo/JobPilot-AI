# 05 · MCP: שרת, לקוח והפרדה בין כלי קריאה לכתיבה

> קבצי קורס: [`cmdguide/mcp_fx_server.py`](../cmdguide/mcp_fx_server.py), [`demo10/extras/mcp_tiny_server.py`](../demo10/extras/mcp_tiny_server.py), [`cmdguide/e05g_mcp.py`](../cmdguide/e05g_mcp.py), [`app/tools.py`](../project/support_app_solution/app/tools.py) (`READ_ONLY_TOOLS`, `WRITE_TOOLS`)
> דוגמאות: [`examples/ex04_mcp_server.py`](../../examples/ex04_mcp_server.py), [`examples/ex04_mcp_read_write.py`](../../examples/ex04_mcp_read_write.py)
> מסמכים רשמיים: <https://docs.langchain.com/oss/python/langchain/mcp> · <https://gofastmcp.com/servers/tools> · <https://py.sdk.modelcontextprotocol.io/v2/migration/>

## הרעיון

**MCP (Model Context Protocol)** הוא פרוטוקול סטנדרטי שבו **שרת** חושף כלים (פונקציות עם שם, תיאור וסכמה), ו**לקוח** (האפליקציה/הסוכן) מגלה אותם ומפעיל אותם. היתרון: הכלים יושבים בתהליך נפרד עם גבול ברור (אפשר להריץ אותם בכל שפה, לבדוק אותם לבד, ולהחליף אותם בלי לגעת בסוכן). בדמו 10a בקורס: שרת זעיר של שערי מטבע; בדמו 10b: סוכן שמשתמש בו.

העברה (transport): `stdio` = הלקוח מפעיל את השרת כתהליך-בן ומדבר איתו דרך stdin/stdout (הכי פשוט למחשב אחד; זה מה ש-JobPilot משתמש בו).

## מה שונה מהקורס: ה-API העדכני (נבדק 6.12.2026)

| | בקורס | בפרויקט היום |
|---|---|---|
| שרת | `from mcp.server.fastmcp import FastMCP` | `from fastmcp import FastMCP` (חבילה עצמאית, Apache-2.0). ב-`mcp` 2.x הייבוא הישן **לא קיים**: הוחלף ל-`MCPServer` |
| הגדרת כלי | `@MCP.tool()` | `@mcp.tool` |
| שגיאה מבוקרת | `ToolError` | `from fastmcp.exceptions import ToolError` |
| הרצה | `MCP.run(transport="stdio")` | `mcp.run(transport="stdio", show_banner=False)` |
| לקוח | `langchain_mcp_adapters` → `MultiServerMCPClient`, `await client.get_tools()` | `from langchain.mcp import MCPAdapter` (בטא), `async with MCPAdapter(target) as a: tools = await a.list_tools()` |
| התקנה | `pip install langchain-mcp-adapters` | `langchain[mcp]` (**לא** להתקין את `langchain-mcp-adapters` יחד: הוא דורש `mcp<2`) |

> אם קוד הקורס עם `MultiServerMCPClient` עדיין רץ אצלכם, זה כי הסביבה על `mcp<2`. בפרויקט החדש בנו על ה-API העדכני ושמרו את ההערה ב-ADR.

## דוגמה 1: שרת עם כלי READ וכלי WRITE שדורש אישור

```python
# ex04_mcp_server.py (שלד): שרת fastmcp
from typing import Annotated
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

mcp = FastMCP("JobPilot-Demo-MCP")

@mcp.tool
def search_jobs(keyword: Annotated[str, "Word to look for in the job title"]) -> list[dict[str, str]]:
    """READ: list demo jobs whose title contains the keyword."""
    # תיאור הכלי (docstring) הוא מה שהמודל קורא כדי להחליט מתי להשתמש בו
    ...

@mcp.tool
def gmail_create_draft(subject: str, body: str, approval_id: str = "") -> str:
    """WRITE: create a DRAFT (never sends). Refuses without a valid, unused approval."""
    reason = verify_approval(approval_id, "gmail_create_draft", {"subject": subject, "body": body}, USED)
    if reason:
        # שגיאה מבוקרת: המודל והלקוח רואים הודעה ברורה, לא קריסה
        raise ToolError(f"refused: {reason}")
    ...

if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False)
```

## דוגמה 2: לקוח, פיצול READ/WRITE ובדיקת השער (רץ מקצה לקצה)

```python run
# הלקוח מפעיל את השרת כתהליך stdio, מפצל כלים ובודק: בלי אישור / עם אישור / שימוש חוזר / שינוי ארגומנטים
import asyncio
from examples import ex04_mcp_read_write as ex04

results = asyncio.run(ex04.demo())
print(sorted(results))
# כתיבה ללא אישור נדחתה; עם אישור נוצרה; שימוש חוזר ושינוי נדחו
print(results["no_approval"][:60])
print("approved:", "created" in results["approved"], "| replay refused:", "already used" in results["replay"])
```

## סיווג בנקודה אחת, ו"נכשל סגור" (fail closed)

```python run
# registry: מקור אמת יחיד; כלי לא מסווג או עם send בשם => שגיאה
from examples.ex04_mcp_read_write import READ_ONLY_TOOLS, WRITE_TOOLS, split_tools
from langchain_core.tools import tool


@tool
def mystery_tool(x: str) -> str:
    """not classified"""
    return x


@tool
def send_email(x: str) -> str:
    """forbidden name"""
    return x


for bad in (mystery_tool, send_email):
    try:
        split_tools([bad])
    except RuntimeError as e:
        print("refused:", e)
print(sorted(READ_ONLY_TOOLS), sorted(WRITE_TOOLS))
```

בקורס ההפרדה היא רשימות פייתון פשוטות ב-`tools.py` (`READ_ONLY_TOOLS = [...]`, `WRITE_TOOLS = [...]`), ומשם נגזרת המדיניות ב-`agent.py`. ב-JobPilot אותו רעיון עם חוק מחמיר: **אין כלי `send`** ובדיקה שמוכיחה זאת; השרת מסרב לעלות אם כלי לא מסווג.

| סוג | דוגמאות | מדיניות |
|---|---|---|
| READ | `search_jobs`, `validate_links`, `evidence_search`, `tracker_list` | רץ חופשי, retry על timeout, פלט שמגיע מהרשת עטוף כ"לא מהימן" |
| WRITE | `gmail_create_draft`, `tracker_upsert`, `outreach_save_draft` | `interrupt` + טוקן חתום + אידמפוטנטי + audit, לעולם לא retry |

## בדיקות ללא תהליך נפרד

```python run
# in-memory: המתאם מקבל ישירות את אובייקט ה-FastMCP (בלי subprocess), מהיר ויציב לבדיקות
import asyncio
from examples import ex04_mcp_server as server
from examples.ex04_mcp_read_write import MCPAdapter, split_tools


async def main() -> None:
    async with MCPAdapter(server.mcp) as adapter:
        tools = await adapter.list_tools()
        read, write = split_tools(tools)
        print(sorted(read), sorted(write))
        # אין שום כלי עם send בשם
        assert not any("send" in t.name for t in tools)


asyncio.run(main())
```

בדיקת stdio אמיתית אחת (עם `-m integration`) מספיקה כדי להוכיח שהתהליך עולה.

## מלכודות

1. **כלי MCP הם אסינכרוניים בלבד** (`ainvoke`): הגרף, ה-service וה-API אסינכרוניים מקצה לקצה.
2. **המתאם חייב להישאר פתוח** בזמן השימוש בכלים (`async with`); ב-FastAPI פותחים אותו ב-`lifespan`.
3. **שגיאות כלי חוזרות כטקסט/הודעת כלי**, לא כחריגה שמפילה את הגרף; הקורס מדגים זאת ב"Tool exception interception" (דמו 10a).
4. **באג כלי החילוק בדמו 10a** (ראו ההרצאה): כלי "טוב לפי הסכמה" יכול להחזיר תשובה שגויה; בודקים כלים כמו קוד.
5. עם כמה שרתים בקונפיג אחד שמות הכלים עלולים לקבל תחילית: מסווגים את השמות הסופיים.
6. סוד האישור (`APPROVAL_SECRET`) לא נשלח למודל ולא נרשם; הוא נשאר בשרת.

## בדיקה עצמית

- למה הסיווג נבדק גם בשרת וגם בלקוח?
- מה יקרה אם מוסיפים כלי חדש ושוכחים לסווג? (השרת/ה-split מסרב.)
- ראו skill: [`.agents/skills/add-a-new-tool`](../../.agents/skills/add-a-new-tool/SKILL.md) ו-[`add-an-mcp-server`](../../.agents/skills/add-an-mcp-server/SKILL.md).

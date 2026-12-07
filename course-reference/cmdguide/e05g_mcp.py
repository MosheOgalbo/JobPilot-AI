# מודול 05, דמואים 10a/10b ותרגיל 09: לקוח MCP שהופך כלי MCP לכלי LangChain (רץ מקומית, בלי רשת ובלי LLM)
import asyncio, sys                                            # MCP הוא אסינכרוני
from langchain_mcp_adapters.client import MultiServerMCPClient  # מתחבר לכמה שרתי MCP בבת אחת

async def main():                                              # פונקציה אסינכרונית
    client = MultiServerMCPClient({                            # מילון: שם שרת -> איך מתחברים
        "fx": {"command": sys.executable, "args": ["mcp_fx_server.py"], "transport": "stdio"},  # מפעיל את השרת כתהליך
    })
    tools = await client.get_tools()                           # get_tools: כל כלי MCP הופך ל-BaseTool של LangChain
    t = tools[0]                                               # הכלי היחיד
    print("tool:", t.name, "| args:", list(t.args))            # שם וארגומנטים (מה-Annotated בשרת)
    out = await t.ainvoke({"amount": 100, "currency": "USD"})  # ainvoke: הרצה אסינכרונית של הכלי
    print("ok:", out[0]["text"].replace("\n", "").replace("  ", ""))  # התוצאה מגיעה כבלוק טקסט עם JSON
    try:                                                       # מטבע לא נתמך
        print("JPY:", await t.ainvoke({"amount": 5, "currency": "JPY"}))  # השרת זורק ToolError; בגרסה הזו המתאם מחזיר אותו כטקסט שגיאה (המודל יראה אותו)
    except Exception as e:                                     # ליתר ביטחון: אם גרסה אחרת זורקת חריגה
        print("error:", type(e).__name__, str(e)[:45])         # סוג השגיאה וההודעה
asyncio.run(main())                                            # מריצים

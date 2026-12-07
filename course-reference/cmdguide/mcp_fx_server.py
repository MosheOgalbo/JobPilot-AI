# שרת MCP קטן (בהשראת דמו 10a): שער מטבע קבוע ומזויף, בלי רשת
from typing import Annotated, TypedDict                        # Annotated: תיאור לפרמטר; TypedDict: צורת התוצאה
from mcp.server.fastmcp import FastMCP                         # FastMCP: הדרך המהירה לבנות שרת MCP
from mcp.server.fastmcp.exceptions import ToolError            # שגיאה שהלקוח מקבל כהודעה מסודרת

MCP = FastMCP("Fake-FX-MCP")                                   # שם השרת
RATES = {"USD": 3.7, "EUR": 4.0}                               # שערים מזויפים לשקל

class Conversion(TypedDict):                                   # צורת התשובה => הופכת ל-output schema של הכלי
    amount_ils: float                                          # הסכום בשקלים
    rate: float                                                # השער ששימש

@MCP.tool()                                                    # רושם פונקציה ככלי MCP
def convert_to_ils(amount: Annotated[float, "Amount to convert"], currency: Annotated[str, "USD or EUR"]) -> Conversion:
    """Convert an amount to Israeli shekels (fake fixed rates)."""
    if currency not in RATES: raise ToolError(f"unsupported currency: {currency}")  # שגיאה מבוקרת
    return Conversion(amount_ils=round(amount * RATES[currency], 2), rate=RATES[currency])  # התוצאה

if __name__ == "__main__":                                     # כשהלקוח מפעיל את הקובץ כתהליך
    MCP.run(transport="stdio")                                 # מדברים דרך stdin/stdout

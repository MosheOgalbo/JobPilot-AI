# מודול 03: Pydantic כ"חוזה" לפלט JSON של LLM. אין כאן קריאה ל-OpenAI: הטקסטים "מהמודל" קבועים (לא AI)
import json                                                    # לפענוח JSON גולמי
from typing import Literal, Optional                           # Literal לקטגוריות, Optional לשדה שיכול להיות None
from pydantic import BaseModel, Field, ValidationError         # הכלים מהמחברת

class TicketClassification(BaseModel):                         # כמו במחברת: סיווג פנייה
    category: Literal["billing", "technical", "account"]      # המודל חייב לבחור אחת משלוש
    priority: int = Field(ge=1, le=5)                          # ge/le: טווח מספרי 1..5
    reason: str = Field(min_length=10)                         # נימוק של 10 תווים לפחות
    order_id: Optional[str] = None                             # לא חובה

schema = TicketClassification.model_json_schema()              # model_json_schema: ה-JSON Schema שנשלח ל-LLM כ-structured output
print("schema keys:", list(schema["properties"]))              # אילו שדות המודל יתבקש למלא
print("category enum:", schema["properties"]["category"]["enum"])  # ה-Literal הפך ל-enum בסכמה

good_text = '{"category": "billing", "priority": 2, "reason": "Charged twice this month"}'  # "תשובת מודל" תקינה
t = TicketClassification.model_validate_json(good_text)        # model_validate_json: מחרוזת JSON -> מודל מאומת
print("parsed:", t)                                            # האובייקט עצמו
print("as json:", t.model_dump_json(exclude_none=True))        # model_dump_json: מודל -> מחרוזת JSON (בלי None)

bad_text = '{"category": "sales", "priority": 9, "reason": "short"}'  # "תשובת מודל" שבורה
try:                                                           # נלכוד את השגיאה כמו במחברת
    TicketClassification.model_validate(json.loads(bad_text))  # model_validate על dict (אחרי json.loads)
except ValidationError as e:                                   # כל השדות השגויים בבת אחת
    for err in e.errors():                                     # עוברים על השגיאות
        print(" -", err["loc"][0], err["type"])                # איזה שדה ואיזה סוג שגיאה

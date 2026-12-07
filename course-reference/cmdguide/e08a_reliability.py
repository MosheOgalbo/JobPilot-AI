# מודול 08a: ToolStrategy + field_validator/model_validator, ‏AgentMiddleware עם hook_config, ‏content_and_artifact, ‏ToolErrorMiddleware, ‏dataclass לרישום ריצה
# המודל הוא ScriptedChat (תסריט קבוע, לא AI)
import time                                                    # לשעון הריצה
from dataclasses import dataclass, field, asdict               # רשומת ריצה פנימית
from typing import Literal                                     # תוצאות סגורות
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator  # ולידציה עסקית
from langchain.agents import create_agent                      # הסוכן
from langchain.agents.middleware import AgentMiddleware, ToolErrorMiddleware, hook_config  # middleware מותאם + טיפול בשגיאות כלים
from langchain.agents.structured_output import ToolStrategy    # פלט מובנה
from langchain_core.messages import AIMessage, ToolMessage     # הודעות
from langchain_core.tools import tool                          # כלים
from fake import ScriptedChat, call                            # המודל המזויף

class SupportAnswer(BaseModel):                                # כמו app/schemas.py (מקוצר)
    message: str = Field(min_length=1, max_length=2000, description="The reply to the user.")  # ה-description נשלח למודל
    outcome: Literal["answered", "needs_human"]                # תוצאה סגורה
    cited_sources: list[str] = Field(default_factory=list)     # מקורות
    @field_validator("cited_sources")                          # מנקה כל שדה בנפרד
    @classmethod
    def strip_ids(cls, v: list[str]) -> list[str]:             # מסיר רווחים וכפולים
        return sorted({s.strip() for s in v if s.strip()})     # רשימה נקייה
    @model_validator(mode="after")                             # כלל עסקי שתלוי בכמה שדות יחד
    def answered_needs_source(self):                           # "answered" בלי מקור = לא חוקי
        if self.outcome == "answered" and not self.cited_sources:  # הבדיקה
            raise ValueError("answered requires at least one cited source")  # שגיאה
        return self                                            # תקין

@tool(response_format="content_and_artifact")                  # הכלי מחזיר (טקסט למודל, artifact לקוד בלבד)
def search_policy(query: str) -> tuple[str, dict]:
    """Search support policies."""
    return "Refunds within 30 days.", {"doc_ids": ["POL-7"], "query": query}  # content, artifact

@tool
def broken_status() -> str:
    """Check service status (always fails here)."""
    raise ConnectionError("status API down")                   # שגיאה תמיד

@dataclass
class RunRecord:                                               # רשומת ריצה (כמו app/recording.py), אובייקט פנימי
    run_id: str                                                # מזהה
    model_calls: int = 0                                       # מונה קריאות
    events: list[str] = field(default_factory=list)            # אירועים

class Deadline(AgentMiddleware):                               # middleware מותאם כמחלקה (כמו app/limits.py)
    def __init__(self, seconds: float, record: RunRecord):     # פרמטרים
        super().__init__(); self.deadline = time.monotonic() + seconds; self.record = record  # שומרים מועד אחרון
    @hook_config(can_jump_to=["end"])                          # מצהירים מראש: ה-hook רשאי לקפוץ לסוף
    def before_model(self, state, runtime):                    # לפני כל קריאה למודל
        self.record.model_calls += 1                           # סופרים
        if time.monotonic() > self.deadline:                   # עבר הזמן?
            self.record.events.append("deadline")              # רושמים
            return {"jump_to": "end", "messages": [AIMessage("Out of time, a human will follow up.")]}  # קפיצה לסוף + הודעה
        return None                                            # אחרת ממשיכים

def describe_tool_failure(exc: Exception, request) -> str | None:  # כמו בפרויקט: מה המודל ישמע על כשל כלי
    if isinstance(exc, (ConnectionError, TimeoutError)):       # רק תקלות תשתית צפויות
        return f"{request.tool_call['name']} unavailable ({type(exc).__name__}); do not guess."  # שם סוג השגיאה, לא פרטים פנימיים
    return None                                                # כל השאר: החריגה ממשיכה ועוצרת את הריצה

rec = RunRecord("run-1")                                       # רשומה לריצה הזו
model = ScriptedChat(messages=iter([                           # תסריט
    AIMessage("", tool_calls=[{"name": "search_policy", "args": {"query": "refund"}, "id": "a"},
                              {"name": "broken_status", "args": {}, "id": "b"}]),  # שני כלים, אחד נכשל
    call("SupportAnswer", {"message": "Refunds are allowed within 30 days.", "outcome": "answered", "cited_sources": [" POL-7", "POL-7 "]}, "f"),  # פלט סופי
]))
agent = create_agent(model=model, tools=[search_policy, broken_status],
                     response_format=ToolStrategy(SupportAnswer),  # הסוכן חייב לסיים ב-SupportAnswer תקין
                     middleware=[Deadline(seconds=5, record=rec), ToolErrorMiddleware(describe_tool_failure)])  # שגיאת כלי => ToolMessage(status='error') במקום קריסה
r = agent.invoke({"messages": [("user", "can I get a refund?")]})  # הרצה
for m in r["messages"]:                                        # מה הכלים החזירו
    if isinstance(m, ToolMessage) and m.name in ("search_policy", "broken_status"):  # רק הכלים שלנו
        print(f"tool {m.name}: status={m.status} content={m.content[:40]!r} artifact={m.artifact}")  # artifact לא נשלח למודל
print("answer:", r["structured_response"])                     # עבר את שני ה-validators (cited_sources נוקה)
print("record:", asdict(rec))                                  # dataclass -> dict לשמירה כ-JSON
try: SupportAnswer(message="x", outcome="answered")            # בלי מקורות
except ValidationError as e: print("model_validator:", e.errors()[0]["msg"])  # הכלל העסקי עצר
print("model_copy:", r["structured_response"].model_copy(update={"outcome": "needs_human"}).outcome)  # עותק עם שינוי (בלי ולידציה מחדש!)

late = RunRecord("run-2")                                      # ריצה שנייה: deadline שכבר עבר
agent2 = create_agent(model=ScriptedChat(messages=iter([AIMessage("never used")])), tools=[],  # המודל לא ייקרא
                      middleware=[Deadline(seconds=-1, record=late)])  # מועד אחרון בעבר
print("deadline run:", agent2.invoke({"messages": [("user", "hi")]})["messages"][-1].content, "|", late.events)  # קפץ לסוף

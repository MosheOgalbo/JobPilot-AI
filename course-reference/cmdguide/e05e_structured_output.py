# מודול 05 (crash course, דמו 9, דמו 11, דמו 12, תרגיל 08) + 08b (judge): שלוש דרכים לקבל פלט מובנה
# המודל כאן הוא ScriptedChat: תסריט קבוע, לא AI. ב-ToolStrategy/with_structured_output הפלט מגיע כ-tool call בשם המחלקה
from typing import Literal                                     # קטגוריות
from pydantic import BaseModel, Field                          # סכמת הפלט
from langchain.agents import create_agent                      # סוכן מוכן
from langchain.agents.structured_output import ToolStrategy    # אסטרטגיה: הפלט כ"כלי" מיוחד
from fake import ScriptedChat, call                            # המודל המזויף

class ResearchPlan(BaseModel):                                 # כמו ResearchPlan בדמו 12
    subtasks: list[str] = Field(min_length=1, max_length=3, description="1-3 research subtasks")  # אילוץ על אורך הרשימה
    risk: Literal["low", "high"]                               # ערך סגור

# --- דרך 1: with_structured_output על מודל (בלי סוכן, בלי כלים) ---
m1 = ScriptedChat(messages=iter([call("ResearchPlan", {"subtasks": ["find sources", "compare"], "risk": "low"}, "s1")]))  # "תשובת מודל"
planner = m1.with_structured_output(ResearchPlan)              # מחזיר Runnable שמוציא אובייקט ResearchPlan
plan = planner.invoke("Plan research on trade wars")           # קלט: מחרוזת או רשימת הודעות
print("1) with_structured_output ->", type(plan).__name__, plan.subtasks)  # אובייקט Pydantic מאומת

# --- include_raw=True: גם ההודעה הגולמית וגם שגיאת פענוח אם הייתה (דמו 12) ---
m2 = ScriptedChat(messages=iter([call("ResearchPlan", {"subtasks": [], "risk": "low"}, "s2")]))  # רשימה ריקה: מפר min_length
raw = m2.with_structured_output(ResearchPlan, include_raw=True).invoke("x")  # לא זורק: מחזיר dict
print("   include_raw keys:", sorted(raw), "| parsed:", raw["parsed"], "| error:", type(raw["parsing_error"]).__name__)  # parsed=None + השגיאה

# --- דרך 2: create_agent(response_format=...) : הסוכן מסיים בפלט מובנה (דמו 9, ‏08a) ---
m3 = ScriptedChat(messages=iter([call("ResearchPlan", {"subtasks": ["read report"], "risk": "high"}, "s3")]))  # הצעד היחיד: הפלט הסופי
agent = create_agent(model=m3, tools=[], response_format=ToolStrategy(ResearchPlan))  # ToolStrategy: מתאים לכל מודל שתומך בכלים
r = agent.invoke({"messages": [("user", "plan it")]})          # מריצים
print("2) structured_response ->", r["structured_response"])   # האובייקט נשמר במפתח structured_response
print("   last messages:", [type(m).__name__ for m in r["messages"]])  # הסוכן מוסיף ToolMessage שמאשר את הפלט

# --- דרך 3: Pydantic ידנית על טקסט JSON (מודול 03, ‏evals/cases.py) ---
print("3) model_validate_json ->", ResearchPlan.model_validate_json('{"subtasks":["a"],"risk":"low"}'))  # בלי LangChain בכלל

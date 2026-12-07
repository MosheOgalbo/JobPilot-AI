# מודול 05, crash course + תרגילים 01/02: יסודות StateGraph. אין כאן מודל בכלל: nodes הם פונקציות Python רגילות
import operator                                                # operator.add = חיבור רשימות, משמש כ-reducer
from typing import Annotated, Literal, TypedDict               # Annotated מצמיד reducer לשדה
from pydantic import BaseModel, field_validator                # state מסוג Pydantic (כמו ב-crash course)
from langgraph.graph import StateGraph, START, END             # הבונה, וצמתי ההתחלה והסיום המיוחדים
from langgraph.errors import GraphRecursionError               # נזרקת כשעוברים את recursion_limit
from langgraph.managed import RemainingSteps                   # שדה "מנוהל": כמה צעדים נשארו

class RouteState(TypedDict):                                   # ה-state: TypedDict (הנפוץ ביותר בקורס)
    text: str                                                  # קלט
    route: Literal["billing", "tech"]                          # החלטת הניתוב
    log: Annotated[list[str], operator.add]                    # reducer: כל node מוסיף לרשימה ולא דורס

def classify(state: RouteState) -> dict:                       # node = פונקציה שמקבלת state ומחזירה עדכון חלקי
    r = "billing" if "charge" in state["text"] else "tech"     # "סיווג" דטרמיניסטי
    return {"route": r, "log": [f"classify->{r}"]}             # מחזירים רק את מה שהשתנה
def billing(state: RouteState) -> dict:                        # ענף 1
    return {"log": ["billing handled"]}                        # מוסיף ללוג
def tech(state: RouteState) -> dict:                           # ענף 2
    return {"log": ["tech handled"]}                           # מוסיף ללוג

b = StateGraph(RouteState)                                     # בונים גרף לפי סכמת ה-state
b.add_node("classify", classify)                               # add_node(שם, פונקציה)
b.add_node("billing", billing)                                 # צומת נוסף
b.add_node("tech", tech)                                       # צומת נוסף
b.add_edge(START, "classify")                                  # add_edge: קשת קבועה מההתחלה
b.add_conditional_edges("classify", lambda s: s["route"], {"billing": "billing", "tech": "tech"})  # פונקציית ניתוב + מפת יעדים
b.add_edge("billing", END)                                     # סיום
b.add_edge("tech", END)                                        # סיום
graph = b.compile()                                            # compile: בודק את המבנה ומחזיר גרף שאפשר להריץ
print("invoke:", graph.invoke({"text": "double charge", "log": []}))  # invoke מחזיר את ה-state הסופי
print("mermaid edges:", [l.strip() for l in graph.get_graph().draw_mermaid().splitlines() if "-->" in l or "-.->" in l])  # get_graph().draw_mermaid(): ציור הגרף כטקסט

class PState(BaseModel):                                       # state מסוג Pydantic: ולידציה על הקלט לגרף
    n: int                                                     # מספר
    @field_validator("n")                                      # field_validator: בדיקה מותאמת לשדה
    @classmethod
    def positive(cls, v: int) -> int:                          # חייב להיות חיובי
        if v <= 0: raise ValueError("n must be positive")      # אחרת שגיאה
        return v                                               # מחזירים את הערך
pb = StateGraph(PState)                                        # גרף עם state של Pydantic
pb.add_node("double", lambda s: {"n": s.n * 2})                # ב-Pydantic ניגשים s.n ולא s["n"]
pb.add_edge(START, "double"); pb.add_edge("double", END)       # קשתות
pg = pb.compile()                                              # קומפילציה
print("pydantic state:", pg.invoke({"n": 4}))                  # עובד
try: pg.invoke({"n": -1})                                      # קלט לא חוקי
except Exception as e: print("pydantic rejected:", type(e).__name__)  # הוולידציה עצרה לפני ההרצה

class LoopState(TypedDict):                                    # גרף עם לולאה אינסופית בכוונה
    attempts: int                                              # מונה
    remaining_steps: RemainingSteps                            # LangGraph ממלא אוטומטית
lb = StateGraph(LoopState)                                     # בונים
lb.add_node("retry", lambda s: {"attempts": s["attempts"] + 1})  # כל סיבוב מגדיל
lb.add_edge(START, "retry")                                    # התחלה
lb.add_conditional_edges("retry", lambda s: END if s["remaining_steps"] <= 2 else "retry")  # עוצרים לפני שהתקציב נגמר
print("RemainingSteps stop:", lb.compile().invoke({"attempts": 0}, {"recursion_limit": 6}))  # recursion_limit = מקסימום צעדים
lb2 = StateGraph(LoopState); lb2.add_node("retry", lambda s: {"attempts": s["attempts"] + 1})  # אותו גרף בלי עצירה
lb2.add_edge(START, "retry"); lb2.add_edge("retry", "retry")   # לולאה אינסופית
try: lb2.compile().invoke({"attempts": 0}, {"recursion_limit": 5})  # recursion_limit הוא מפתח עליון ב-config, לא בתוך configurable
except GraphRecursionError: print("GraphRecursionError: hit recursion_limit=5")  # ההגנה עבדה

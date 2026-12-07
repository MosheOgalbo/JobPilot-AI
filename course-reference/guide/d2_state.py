import operator
from typing import Annotated, TypedDict
from pydantic import BaseModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages               # ה-reducer של הודעות

# --- A. בלי reducer: כל עדכון דורס ---
class NoReducer(TypedDict):
    items: list[str]
def a(s): return {"items": ["from a"]}                         # עדכון חלקי: רק השדה שהשתנה
def b(s): return {"items": ["from b"]}
g = StateGraph(NoReducer); g.add_node("a", a); g.add_node("b", b)
g.add_edge(START, "a"); g.add_edge("a", "b"); g.add_edge("b", END)
print("A) overwrite:", g.compile().invoke({"items": ["start"]}))  # רק הערך האחרון שורד

# --- B. עם operator.add: עדכונים מצטרפים ---
class WithReducer(TypedDict):
    items: Annotated[list[str], operator.add]                  # reducer = איך למזג ערך ישן + חדש
g = StateGraph(WithReducer); g.add_node("a", a); g.add_node("b", b)
g.add_edge(START, "a"); g.add_edge("a", "b"); g.add_edge("b", END)
print("B) operator.add:", g.compile().invoke({"items": ["start"]}))

# --- C. add_messages: מצרף, וגם מחליף הודעה עם אותו id ---
old = [HumanMessage("hi", id="1"), AIMessage("טיוטה", id="2")]
new = [AIMessage("גרסה מתוקנת", id="2"), AIMessage("עוד הודעה", id="3")]
print("C) add_messages:", [(m.id, m.content) for m in add_messages(old, new)])
print("C) מקבל גם dict/tuple:", [type(m).__name__ for m in add_messages([], [("user", "שלום")])])

# --- D. מלכודת: שינוי הרשימה במקום (mutation) במקום להחזיר עדכון ---
class Bad(TypedDict):
    items: list[str]
def mutate(s):
    s["items"].append("mutated")                               # שינוי ישיר של ה-state: לא חוזה, לא נשמר כעדכון
    return {}                                                  # לא החזרנו כלום
g = StateGraph(Bad); g.add_node("m", mutate); g.add_edge(START, "m"); g.add_edge("m", END)
from langgraph.checkpoint.memory import InMemorySaver
gc = g.compile(checkpointer=InMemorySaver()); cfg = {"configurable": {"thread_id": "x"}}
gc.invoke({"items": ["start"]}, cfg)
print("D) checkpoint after mutation:", gc.get_state(cfg).values) # השינוי לא נרשם ב-checkpoint

# --- E. Pydantic כ-state: ולידציה של הקלט לגרף ---
class PState(BaseModel):
    num: int
    path: str = ""
def parity(s: PState):                                         # בתוך ה-node מקבלים אובייקט Pydantic מאומת
    print("E) inside node: type(s.num) =", type(s.num).__name__) # כאן זה כבר int
    return {"path": "even" if s.num % 2 == 0 else "odd"}        # ב-Pydantic ניגשים כ-s.num ולא s["num"]
g = StateGraph(PState); g.add_node("p", parity); g.add_edge(START, "p"); g.add_edge("p", END)
pg = g.compile()
print("E) pydantic ok:", pg.invoke({"num": "4"}))               # שימו לב: הפלט מחזיר את הקלט הגולמי '4'; ה-node קיבל int
try:
    pg.invoke({"num": "four"})
except Exception as e:
    print("E) pydantic rejects:", type(e).__name__)

# --- F. input/output schemas: מה נכנס ומה יוצא מהגרף ---
class In(TypedDict): question: str
class Out(TypedDict): answer: str
class Full(In, Out): scratch: str                              # שדות פנימיים שלא חושפים החוצה
def think(s): return {"scratch": "חשבתי על " + s["question"]}
def reply(s): return {"answer": s["scratch"] + " -> 42"}
g = StateGraph(Full, input_schema=In, output_schema=Out)
g.add_node("think", think); g.add_node("reply", reply)
g.add_edge(START, "think"); g.add_edge("think", "reply"); g.add_edge("reply", END)
print("F) output only:", g.compile().invoke({"question": "משמעות החיים"}))  # scratch לא חוזר

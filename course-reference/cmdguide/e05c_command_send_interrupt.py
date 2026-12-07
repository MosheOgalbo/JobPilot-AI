# מודול 05 (crash course, דמו 5, דמו 9, תרגיל 04): Command, ‏Send, ‏interrupt, ‏checkpointer, ‏get_state/get_state_history
import operator                                                # reducer לרשימות
import sqlite3                                                 # SqliteSaver צריך חיבור sqlite
from typing import Annotated, Literal, TypedDict               # טיפוסי state
from langgraph.graph import StateGraph, START, END             # בונה הגרף
from langgraph.types import Command, Send, interrupt           # שלושת "הפקודות" של זרימה דינמית
from langgraph.checkpoint.memory import InMemorySaver          # זיכרון קצר-טווח בתהליך
from langgraph.checkpoint.sqlite import SqliteSaver            # אותו דבר אבל בקובץ/DB (דמו 5 ודמו 8)
from langgraph.errors import InvalidUpdateError                # נזרקת כש-node מחזיר משהו שאינו עדכון חוקי

class Review(TypedDict):                                       # state של "סקירת פוליסות" (בהשראת תרגיל 04, לא הפתרון)
    policy_ids: list[str]                                      # אילו פוליסות לבדוק
    lookups: Annotated[list[str], operator.add]                # כל worker מוסיף תוצאה אחת
    approved: bool                                             # האם אדם אישר

def plan(state: Review) -> Command[Literal["answer", "worker"]]:  # node שמחליט לאן ממשיכים
    if not state["policy_ids"]:                                # אין מה לבדוק
        return Command(update={"lookups": ["nothing to do"]}, goto="answer")  # Command: עדכון + קפיצה בפקודה אחת
    return Command(goto=[Send("worker", {"policy_id": pid}) for pid in state["policy_ids"]])  # Send: worker נפרד לכל פריט (fan-out). node מחזיר Send רק בתוך Command

def worker(arg: dict) -> dict:                                 # מקבל את ה-payload של Send, לא את כל ה-state
    return {"lookups": [f"{arg['policy_id']}=ok"]}             # התוצאה מתמזגת ל-state דרך ה-reducer

def human_gate(state: Review) -> dict:                         # עצירה לאישור אנושי
    decision = interrupt({"question": "approve?", "found": state["lookups"]})  # interrupt: עוצר את הגרף ושומר checkpoint
    return {"approved": decision == "yes"}                     # כשממשיכים, interrupt מחזיר את ערך ה-resume

def answer(state: Review) -> dict:                             # סיום
    return {}                                                  # לא משנים כלום

b = StateGraph(Review)                                         # בונים
b.add_node("plan", plan, destinations=("answer", "worker"))    # destinations: עוזר לציור הגרף כשיש Command/Send
b.add_node("worker", worker)                                   # צומת ה-worker
b.add_node("human_gate", human_gate)                           # צומת האישור
b.add_node("answer", answer)                                   # צומת הסיום
b.add_edge(START, "plan")                                      # התחלה
b.add_edge("worker", "human_gate")                             # כל ה-workers מתכנסים לאישור
b.add_edge("human_gate", "answer")                             # ואז תשובה
b.add_edge("answer", END)                                      # סיום
g = b.compile(checkpointer=InMemorySaver())                    # בלי checkpointer אין interrupt ואין זיכרון בין קריאות

cfg = {"configurable": {"thread_id": "review-1"}}              # thread_id = מזהה השיחה/הריצה
r = g.invoke({"policy_ids": ["P1", "P2", "P3"], "lookups": [], "approved": False}, cfg)  # רץ עד interrupt
print("paused with:", r["__interrupt__"][0].value)             # מה שה-interrupt שלח החוצה
snap = g.get_state(cfg)                                        # get_state: תמונת מצב של ה-thread
print("next node:", snap.next, "| lookups:", snap.values["lookups"])  # איפה עצרנו ומה נאסף
r = g.invoke(Command(resume="yes"), cfg)                       # Command(resume=...): ממשיכים מאותה נקודה
print("after resume:", {k: r[k] for k in ("lookups", "approved")})  # התוצאה הסופית
print("history steps:", len(list(g.get_state_history(cfg))))   # get_state_history: כל ה-checkpoints של ה-thread

saver = SqliteSaver(sqlite3.connect(":memory:", check_same_thread=False))  # SqliteSaver: אותו API, אחסון ב-SQLite (בקורס: קובץ .db)
g2 = b.compile(checkpointer=saver)                             # אותו builder, checkpointer אחר
g2.invoke({"policy_ids": [], "lookups": [], "approved": False}, {"configurable": {"thread_id": "s1"}})  # ענף "אין מה לבדוק"
print("sqlite state:", g2.get_state({"configurable": {"thread_id": "s1"}}).values["lookups"])  # נשמר ב-SQLite

bad = StateGraph(Review)                                       # הדגמת טעות נפוצה
bad.add_node("plan", lambda s: [Send("worker", {"policy_id": "P1"})])  # node שמחזיר list[Send] ישירות (לא חוקי)
bad.add_node("worker", worker); bad.add_edge(START, "plan"); bad.add_edge("worker", END)  # שאר הגרף
try: bad.compile().invoke({"policy_ids": ["P1"], "lookups": [], "approved": False})  # מריצים
except InvalidUpdateError as e: print("InvalidUpdateError:", str(e).splitlines()[0][:60])  # רשימת Send מותרת רק מפונקציית ניתוב או בתוך Command(goto=...)

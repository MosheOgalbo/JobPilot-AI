# מודול 05 (מחברת middleware, תרגילים 06/07) ושימוש ב-07/08: create_agent + middleware מובנים ו-decorators
# המודל הוא ScriptedChat (תסריט קבוע, לא AI)
from langchain.agents import create_agent                      # הסוכן
from langchain.agents.middleware import (                      # middleware מובנים שמופיעים בקורס
    PIIMiddleware, ToolRetryMiddleware, ToolCallLimitMiddleware, ModelCallLimitMiddleware,
    before_agent, before_model, after_model, after_agent, wrap_tool_call, wrap_model_call)
from langchain.chat_models import init_chat_model              # יצירת מודל לפי מחרוזת ספק:שם
from langchain_core.messages import AIMessage                  # הודעת מודל
from langchain_core.tools import tool                          # כלים
from langgraph.checkpoint.memory import InMemorySaver          # כדי לקרוא get_state בסוף
from fake import ScriptedChat, call                            # המודל המזויף

m = init_chat_model("openai:gpt-5-mini", api_key="sk-fake", timeout=30)  # init_chat_model: רק בונה אובייקט, לא שולח כלום
print("init_chat_model ->", type(m).__name__, m.model_name)    # ChatOpenAI עם השם שביקשנו

attempts = {"n": 0}                                            # מונה לכלי "שביר"
@tool
def flaky_lookup(order_id: str) -> str:
    """Look up an order (fails once, then works)."""
    attempts["n"] += 1                                         # סופרים ניסיונות
    if attempts["n"] == 1: raise TimeoutError("upstream timeout")  # בפעם הראשונה: תקלה זמנית
    return f"{order_id}: shipped"                              # בפעם השנייה: הצלחה

@before_agent                                                  # רץ פעם אחת בתחילת הריצה
def start(state, runtime): print("  [before_agent] messages:", len(state["messages"]))
@before_model                                                  # רץ לפני כל קריאה למודל
def pre(state, runtime): print("  [before_model] last:", state["messages"][-1].content[:40])  # רואים את ה-PII אחרי redact
@after_model                                                   # רץ אחרי כל תשובת מודל
def post(state, runtime): print("  [after_model] tool_calls:", [t["name"] for t in state["messages"][-1].tool_calls])
@after_agent                                                   # רץ פעם אחת בסוף
def end(state, runtime): print("  [after_agent] total messages:", len(state["messages"]))
@wrap_model_call                                               # עוטף את קריאת המודל עצמה (handler = הקריאה האמיתית)
def timing(request, handler):
    print("  [wrap_model_call] tools offered:", [t.name for t in request.tools])  # אפשר לראות/לשנות את הבקשה
    return handler(request)                                    # חובה לקרוא ל-handler (או להחזיר תשובה אחרת)
@wrap_tool_call                                                # עוטף כל הרצת כלי
def audit(request, handler):
    print("  [wrap_tool_call] ->", request.tool_call["name"], request.tool_call["args"])  # לוג/מדיניות לפני הכלי
    return handler(request)                                    # מריצים את הכלי

model = ScriptedChat(messages=iter([                           # תסריט: קריאה לכלי ואז תשובה
    call("flaky_lookup", {"order_id": "A-17"}, "c1"),
    AIMessage("ההזמנה A-17 נשלחה."),
]))
agent = create_agent(
    model=model, tools=[flaky_lookup], system_prompt="You are a support agent.",  # בסיס
    middleware=[start, pre, post, end, timing, audit,          # decorators הם middleware לכל דבר
                PIIMiddleware("email", strategy="redact", apply_to_input=True),   # מסתיר מיילים בקלט לפני המודל
                ToolRetryMiddleware(max_retries=2, initial_delay=0.01, jitter=False),  # מנסה שוב כלי שנכשל
                ToolCallLimitMiddleware(run_limit=3),           # תקרת קריאות כלים לריצה
                ModelCallLimitMiddleware(run_limit=5, exit_behavior="end")],  # תקרת קריאות מודל
    checkpointer=InMemorySaver())                              # כדי ש-get_state יעבוד
cfg = {"configurable": {"thread_id": "mw-1"}}                  # thread
r = agent.invoke({"messages": [("user", "where is A-17? mail me at dana@example.com")]}, cfg)  # מריצים
print("tool attempts:", attempts["n"])                         # 2: ה-retry עבד
print("final:", r["messages"][-1].content)                     # תשובה סופית
print("stored user msg:", agent.get_state(cfg).values["messages"][0].content)  # ה-PII נשמר מוסתר גם ב-checkpoint
print("graph nodes:", [n for n in agent.get_graph().nodes if "." in n or n in ("model", "tools")])  # כל hook הוא node בגרף

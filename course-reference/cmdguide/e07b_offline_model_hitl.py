# מודול 07 (offline_model.py, ‏agent.py, ‏service.py, ‏demo-7): מודל מקומי מבוסס חוקים (לא AI) + עצירה לאישור אנושי
from langchain_core.language_models import BaseChatModel       # מחלקת הבסיס של כל מודל צ'אט
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # הודעות
from langchain_core.outputs import ChatGeneration, ChatResult   # מה ש-_generate חייב להחזיר
from langchain.agents import create_agent                      # הסוכן
from langchain.agents.middleware import HumanInTheLoopMiddleware  # עצירה לפני כלי כתיבה
from langchain_core.tools import tool                          # כלים
from langgraph.checkpoint.memory import InMemorySaver          # חובה בשביל עצירה והמשך
from langgraph.types import Command                            # Command(resume=...)

class RuleModel(BaseChatModel):                                # מודל "מזויף" כמו OfflineDemoModel: חוקים קבועים, לא AI
    @property
    def _llm_type(self) -> str: return "rules-demo"            # שם טכני (חובה)
    def bind_tools(self, tools, **kwargs): return self         # create_agent קורא לזה; לחוקים אין צורך בכלים
    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:  # הלב: מקבל הודעות ומחזיר תשובה
        last = messages[-1]                                    # ההודעה האחרונה
        if isinstance(last, HumanMessage):                     # בקשה חדשה מהמשתמש
            msg = AIMessage("", tool_calls=[{"name": "close_ticket", "args": {"ticket_id": "T-901"}, "id": "w1", "type": "tool_call"}])  # מציע כתיבה
        else:                                                  # חזרה מכלי (או מדחייה)
            msg = AIMessage(f"[rules] tool said: {last.content}")  # מסכם את מה שקרה
        return ChatResult(generations=[ChatGeneration(message=msg)])  # העטיפה ש-LangChain מצפה לה

@tool
def close_ticket(ticket_id: str) -> str:
    """Close a support ticket (WRITE)."""
    return f"{ticket_id} closed"                               # תופעת לוואי "אמיתית"

agent = create_agent(model=RuleModel(), tools=[close_ticket],  # הסוכן עם המודל המקומי
                     middleware=[HumanInTheLoopMiddleware(interrupt_on={"close_ticket": {"allowed_decisions": ["approve", "reject"]}})],  # עוצר לפני close_ticket
                     checkpointer=InMemorySaver())             # שומר את המצב בזמן ההמתנה
cfg = {"configurable": {"thread_id": "t-hitl"}}                # thread
r = agent.invoke({"messages": [("user", "close T-901 please")]}, cfg)  # רץ עד העצירה
req = r["__interrupt__"][0].value["action_requests"][0]        # הפעולה שמחכה להחלטה
print("waiting for:", req["name"], req["args"])                # מה הבקשה (זה מה ש-API מחזיר כ-approval_required)
print("pending (get_state.next):", agent.get_state(cfg).next)   # הגרף עצר בתוך ה-hook של HITL (אחרי המודל, לפני הכלים)
r = agent.invoke(Command(resume={"decisions": [{"type": "reject", "message": "Agent may not close tickets."}]}), cfg)  # דחייה עם נימוק
print("tool msg:", [m.content for m in r["messages"] if isinstance(m, ToolMessage)])  # הכלי לא רץ; הנימוק חזר כ-ToolMessage
print("final:", r["messages"][-1].content)                     # תשובת ה"מודל" אחרי הדחייה

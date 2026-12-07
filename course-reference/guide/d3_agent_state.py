from dataclasses import dataclass
from typing import Literal
from pydantic import BaseModel, Field
from fake import ScriptedChat, call
from langchain.agents import create_agent, AgentState          # AgentState = ה-state של create_agent (messages + שדות פנימיים)
from langchain.agents.middleware import AgentMiddleware, before_model
from langchain.agents.structured_output import ToolStrategy
from langchain.tools import tool, ToolRuntime                  # ToolRuntime: גישה ל-state/context מתוך כלי
from langchain_core.messages import AIMessage

class SupportState(AgentState):                                # מרחיבים את ה-state: messages כבר קיים
    customer_tier: str                                         # שדה שנשמר בשיחה (ב-checkpoint)

@dataclass
class RequestContext:                                          # context: ערכים לבקשה הזו בלבד, לא נשמרים בשיחה
    user_id: str                                               # (בפרויקט: deadline_at ו-run ב-app/limits.py)

@tool
def whoami(runtime: ToolRuntime[RequestContext]) -> str:       # הפרמטר runtime מוזרק; המודל לא רואה אותו בסכמה
    """Return who is asking and their tier."""
    return f"user={runtime.context.user_id}, tier={runtime.state['customer_tier']}"

class Answer(BaseModel):                                       # סכמת הפלט הסופי (כמו SupportAnswer)
    message: str = Field(description="Reply to the user")      # ה-description הוא חלק מהפרומפט!
    outcome: Literal["answered", "needs_human"]

class CountingMiddleware(AgentMiddleware):                     # middleware שמוסיף שדה state משלו
    class State(AgentState):
        model_calls_seen: int
    state_schema = State                                       # create_agent ממזג את זה ל-state של הסוכן
    def before_model(self, state, runtime):
        return {"model_calls_seen": state.get("model_calls_seen", 0) + 1}  # עדכון חלקי

model = ScriptedChat(messages=iter([
    call("whoami", {}, "w1"),                                  # "המודל" קורא לכלי בלי ארגומנטים
    call("Answer", {"message": "שלום u-42, אתה לקוח gold", "outcome": "answered"}, "f1"),  # ToolStrategy: התשובה היא tool call בשם המחלקה
]))
agent = create_agent(model=model, tools=[whoami],
                     state_schema=SupportState,                 # state מורחב
                     context_schema=RequestContext,             # טיפוס ה-context
                     response_format=ToolStrategy(Answer),      # פלט מובנה דרך tool call
                     middleware=[CountingMiddleware()])
r = agent.invoke({"messages": [("user", "מי אני?")], "customer_tier": "gold"},
                 context=RequestContext(user_id="u-42"))        # context עובר בנפרד מה-state
print("tool said:        ", [m.content for m in r["messages"] if m.type == "tool"][0])
print("structured_response:", repr(r["structured_response"]))  # אובייקט Answer מאומת
print("model_calls_seen: ", r.get("model_calls_seen"))
print("state keys:       ", sorted(r.keys()))
print("whoami schema seen by model:", whoami.tool_call_schema.model_json_schema()["properties"])  # runtime מוסתר

# מודל מזויף: מחזיר תשובות קבועות מראש. זה לא AI! רק כדי להריץ בלי מפתח OpenAI.
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

class ScriptedChat(GenericFakeChatModel):
    """GenericFakeChatModel שמסכים ל-bind_tools (המקורי לא תומך בכלים)."""
    def bind_tools(self, tools, **kwargs):
        return self  # מתעלמים מהכלים: התסריט כבר יודע מה לענות

def call(name, args, id):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": id}])

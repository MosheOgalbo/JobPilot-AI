from typing import Literal
from fake import ScriptedChat
from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.types import Command

researcher = create_agent(ScriptedChat(messages=iter([AIMessage("ממצאים: 3 מקורות על MCP")])),
                          tools=[], name="researcher")         # סוכן שלם (תת-גרף)
writer = create_agent(ScriptedChat(messages=iter([AIMessage("טיוטה: MCP הוא פרוטוקול לחיבור כלים")])),
                      tools=[], name="writer")

def supervisor(state: MessagesState) -> Command[Literal["researcher", "writer", "__end__"]]:
    n_ai = sum(1 for m in state["messages"] if m.type == "ai")  # כלל עצירה דטרמיניסטי (במציאות: LLM מחליט)
    nxt = ["researcher", "writer", END][min(n_ai, 2)]
    print("   supervisor ->", nxt)
    return Command(goto=nxt)                                   # handoff בלי edges: Command מנתב

def call_agent(agent):                                         # עוטפים סוכן כ-node
    def node(state: MessagesState) -> Command[Literal["supervisor"]]:
        out = agent.invoke({"messages": state["messages"]})    # מריצים את תת-הסוכן
        return Command(goto="supervisor", update={"messages": [out["messages"][-1]]})  # מחזירים רק את התוצר
    return node

b = StateGraph(MessagesState)
b.add_node("supervisor", supervisor)
b.add_node("researcher", call_agent(researcher))
b.add_node("writer", call_agent(writer))
b.add_edge(START, "supervisor")                                # ה-edge היחיד; השאר ב-Command(goto)
graph = b.compile()
r = graph.invoke({"messages": [("user", "כתוב פסקה על MCP")]})
print([f"{m.type}: {m.content}" for m in r["messages"]])

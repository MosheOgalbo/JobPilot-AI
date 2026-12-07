from fake import ScriptedChat, call
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.graph import StateGraph, START, END, MessagesState  # MessagesState = {"messages": [...]} עם reducer add_messages
from langgraph.prebuilt import ToolNode, tools_condition           # ToolNode מריץ כלים; tools_condition = הראוטר המוכן
from langgraph.checkpoint.memory import InMemorySaver

@tool
def get_rate(base: str, target: str) -> float:
    """Exchange rate."""
    return 3.7

llm = ScriptedChat(messages=iter([call("get_rate", {"base": "USD", "target": "ILS"}, "c1"),
                                  AIMessage("השער הוא 3.7."),
                                  AIMessage("שאלת על דולר-שקל, והשער היה 3.7.")])).bind_tools([get_rate])

def assistant(state: MessagesState):                           # node = פונקציה: מקבלת state, מחזירה *עדכון חלקי*
    return {"messages": [llm.invoke(state["messages"])]}       # add_messages מצרף להיסטוריה, לא דורס

builder = StateGraph(MessagesState)                            # 1. מגדירים את צורת ה-state
builder.add_node("assistant", assistant)                       # 2. node של המודל
builder.add_node("tools", ToolNode([get_rate]))                #    node של הכלים
builder.add_edge(START, "assistant")                           # 3. edge קבוע: תמיד מתחילים במודל
builder.add_conditional_edges("assistant", tools_condition)    #    edge מותנה: יש tool_calls -> "tools", אחרת -> END
builder.add_edge("tools", "assistant")                         #    edge קבוע: אחרי כלי חוזרים למודל (זו הלולאה!)
graph = builder.compile(checkpointer=InMemorySaver())          # 4. compile: בודק את המבנה ומחזיר Runnable

cfg = {"configurable": {"thread_id": "moshe"}}
r1 = graph.invoke({"messages": [("user", "מה שער הדולר?")]}, cfg)
print("turn1:", r1["messages"][-1].content, "| msgs:", len(r1["messages"]))
r2 = graph.invoke({"messages": [("user", "על מה שאלתי?")]}, cfg)  # שולחים רק את ההודעה החדשה: ה-checkpointer זוכר
print("turn2:", r2["messages"][-1].content, "| msgs:", len(r2["messages"]))
print(graph.get_graph().draw_mermaid())

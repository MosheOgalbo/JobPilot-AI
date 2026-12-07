import operator
from typing import Annotated, Literal, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, Send, interrupt
from langgraph.checkpoint.memory import InMemorySaver

class TicketState(TypedDict):                                  # state מותאם: רק השדות שה-workflow צריך
    text: str
    category: str
    policy_ids: list[str]
    findings: Annotated[list[str], operator.add]               # reducer: תוצאות מקבילות *מתחברות* ולא דורסות
    answer: str

class PolicyTask(TypedDict):                                   # ה-payload הקטן שכל worker מקבל דרך Send
    policy_id: str

def classify(state: TicketState):                              # node דטרמיניסטי (במציאות: LLM עם structured output)
    return {"category": "refund" if "החזר" in state["text"] else "tech"}

def route(state: TicketState):                                 # router: רק מחליט לאן, לא משנה state
    if state["category"] == "refund":
        return [Send("check_policy", {"policy_id": p}) for p in state["policy_ids"]]  # fan-out דינמי
    return "tech_flow"

def check_policy(task: PolicyTask):                            # worker: מקבל רק את ה-payload שלו
    return {"findings": [f"{task['policy_id']}: ok"]}

def refund_flow(state: TicketState) -> Command[Literal["approve", "__end__"]]:  # node שגם מעדכן וגם מנתב
    if len(state["findings"]) == len(state["policy_ids"]):
        return Command(goto="approve", update={"answer": "מומלץ החזר"})
    return Command(goto=END, update={"answer": "חסרות ראיות"})

def approve(state: TicketState):                               # שער אישור אנושי
    decision = interrupt({"question": "לאשר החזר?", "answer": state["answer"]})  # עוצר כאן; resume מחזיר ערך
    return {"answer": f"{state['answer']} | human: {decision}"}

def tech_flow(state: TicketState):
    return {"answer": "הועבר לצוות טכני"}

b = StateGraph(TicketState)
for name, fn in [("classify", classify), ("check_policy", check_policy), ("refund_flow", refund_flow),
                 ("approve", approve), ("tech_flow", tech_flow)]:
    b.add_node(name, fn)                                       # רושמים את כל ה-nodes
b.add_edge(START, "classify")                                  # edge קבוע
b.add_conditional_edges("classify", route, ["check_policy", "tech_flow"])  # עם Send חובה לתת רשימת יעדים
b.add_edge("check_policy", "refund_flow")                      # join: refund_flow רץ פעם אחת אחרי כל ה-workers
b.add_edge("approve", END)
b.add_edge("tech_flow", END)                                   # ל-refund_flow אין edge: Command מנתב
graph = b.compile(checkpointer=InMemorySaver())                # interrupt דורש checkpointer

cfg = {"configurable": {"thread_id": "w1"}}
r = graph.invoke({"text": "אני רוצה החזר", "policy_ids": ["P1", "P2", "P3"], "findings": []}, cfg, version="v2")
print("findings:", r.value["findings"])
print("interrupt:", r.interrupts[0].value)
r = graph.invoke(Command(resume="approved"), cfg, version="v2")  # אותו thread_id!
print("answer:", r.value["answer"])
r = graph.invoke({"text": "האפליקציה קורסת", "policy_ids": [], "findings": []}, {"configurable": {"thread_id": "w2"}})
print("tech answer:", r["answer"])
print(graph.get_graph().draw_mermaid())

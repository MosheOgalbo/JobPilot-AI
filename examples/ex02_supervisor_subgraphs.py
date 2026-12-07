"""Example 02 - a router/supervisor that sends each message to a compiled subgraph.

Run:  python examples/ex02_supervisor_subgraphs.py     (fake model, NOT AI)

Why not `langgraph-supervisor`? Its README now says: "We now recommend using the supervisor pattern
directly via tools rather than this library" -> we build the supervisor ourselves with StateGraph.

Sources (adapted, not copied):
- Course: guide/l5_multi_agent.py (supervisor + Command routing), cmdguide/e05a_graph_basics.py,
  cmdguide/e05e_structured_output.py, demo-9-multi-network.ipynb
- Official: https://docs.langchain.com/oss/python/langgraph/use-subgraphs   (subgraph as a node, shared keys)
- Official: https://docs.langchain.com/oss/python/langchain/multi-agent      (router / supervisor patterns)
- Official: https://github.com/langchain-ai/langgraph-supervisor-py (README note above, MIT)
Verified against langgraph 1.2.25 on 2026-12-06.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, Field, ValidationError
from typing_extensions import TypedDict

try:
    from examples.fakes import scripted
except ImportError:
    from fakes import scripted  # type: ignore[no-redef]

# סף ביטחון: מתחתיו שואלים שאלת הבהרה (לפי מסמך התכנון: 0.7)
CONFIDENCE_THRESHOLD = 0.7


class Intent(BaseModel):
    """Structured output of the supervisor."""

    # סוג הכוונה: אחד מארבעת התהליכים
    type: Literal["apply", "skills", "links", "people"]
    # רמת הביטחון בין 0 ל-1, Pydantic מוודא את הטווח
    confidence: float = Field(ge=0, le=1)


class State(TypedDict, total=False):
    """Shared state: the subgraphs read and write the same keys."""

    # היסטוריית השיחה; add_messages מצרף הודעות במקום לדרוס
    messages: Annotated[list[AnyMessage], add_messages]
    # תוצאת הסיווג של ה-supervisor
    intent: Intent | None
    # צעדים שבוצעו; operator.add מאחד רשימות מכמה צמתים
    steps: Annotated[list[str], operator.add]
    # התשובה הסופית למשתמש
    answer: str


def make_supervisor(model: BaseChatModel):
    """Build the supervisor node around an injected model (tests pass a fake one)."""

    def supervisor(state: State) -> dict:
        """Classify the last user message into an Intent; invalid output becomes a low-confidence intent."""
        # שולחים למודל את ההודעה האחרונה ומבקשים JSON לפי הסכמה
        raw = model.invoke(state["messages"]).content
        try:
            # Pydantic מאמת את הפלט; בפרויקט האמיתי: with_structured_output + עד 2 תיקונים
            intent = Intent.model_validate_json(str(raw))
        except ValidationError:
            # פלט לא תקין: ביטחון 0 => שאלת הבהרה, לא קריסה
            intent = Intent(type="links", confidence=0.0)
        # מחזירים עדכון חלקי למצב
        return {"intent": intent, "steps": ["supervisor"]}

    return supervisor


def route_by_intent(state: State) -> str:
    """Pure routing function: easy to unit-test without any model."""
    # שולפים את הכוונה מהמצב
    intent = state.get("intent")
    # אין כוונה או ביטחון נמוך => הבהרה
    if intent is None or intent.confidence < CONFIDENCE_THRESHOLD:
        return "clarify"
    # אחרת: שם התת-גרף לפי סוג הכוונה
    return f"{intent.type}_flow"


def build_apply_flow() -> CompiledStateGraph:
    """A tiny apply subgraph: collect_jobs -> fit_analyst (the real one adds HITL, writer, critic)."""
    # אותו State => המפתחות משותפים עם גרף העל
    g = StateGraph(State)
    # צומת איסוף משרות (כאן: קבוע; בפרויקט: כלי MCP לקריאה)
    g.add_node("collect_jobs", lambda s: {"steps": ["collect_jobs"]})
    # צומת ניתוח התאמה (כאן: קבוע; בפרויקט: LLM + RAG)
    g.add_node("fit_analyst", lambda s: {"steps": ["fit_analyst"], "answer": "2 jobs analysed (demo)"})
    # חיבורים בתוך התת-גרף
    g.add_edge(START, "collect_jobs")
    g.add_edge("collect_jobs", "fit_analyst")
    g.add_edge("fit_analyst", END)
    # קומפילציה בלי checkpointer: גרף העל מעביר את שלו לתת-הגרפים
    return g.compile()


def build_simple_flow(name: str, answer: str) -> CompiledStateGraph:
    """One-node subgraph used for skills/links/people in this demo."""
    # תת-גרף מינימלי עם צומת אחד
    g = StateGraph(State)
    g.add_node(name, lambda s: {"steps": [name], "answer": answer})
    g.add_edge(START, name)
    g.add_edge(name, END)
    return g.compile()


def as_node(subgraph: CompiledStateGraph):
    """Wrap a compiled subgraph so it returns only its NEW updates.

    Pitfall (seen when writing this example): adding a subgraph directly as a node returns its whole
    final state; with a list reducer like operator.add the parent's items get appended twice.
    Invoking the subgraph from a node with a fresh `steps` list avoids that (docs: "invoke a graph from a node").
    """

    def node(state: State) -> dict:
        """Run the subgraph on the messages only and pass back steps + answer."""
        # מעבירים לתת-הגרף רק את מה שהוא צריך, עם רשימת צעדים ריקה
        out = subgraph.invoke({"messages": state["messages"], "steps": []})
        # מחזירים לגרף העל רק את העדכונים החדשים
        return {"steps": out["steps"], "answer": out.get("answer", "")}

    return node


def build_graph(model: BaseChatModel) -> CompiledStateGraph:
    """Assemble the top graph: supervisor -> one subgraph (or clarify) -> respond."""
    # גרף העל
    g = StateGraph(State)
    # ה-supervisor מקבל את המודל מבחוץ (הזרקת תלות)
    g.add_node("supervisor", make_supervisor(model))
    # צומת הבהרה (בפרויקט: interrupt עם שאלה, ראו דוגמה 03)
    g.add_node("clarify", lambda s: {"steps": ["clarify"], "answer": "Could you clarify what you need?"})
    # תת-גרפים מקומפלים, עטופים כך שיחזירו רק עדכונים חדשים
    g.add_node("apply_flow", as_node(build_apply_flow()))
    g.add_node("skills_flow", as_node(build_simple_flow("skill_planner", "skill plan ready (demo)")))
    g.add_node("links_flow", as_node(build_simple_flow("link_finder", "links found (demo)")))
    g.add_node("people_flow", as_node(build_simple_flow("networking", "outreach draft ready (demo)")))
    # צומת סיום שמוסיף את התשובה כהודעה
    g.add_node("respond", lambda s: {"steps": ["respond"]})
    # הזרימה: התחלה -> supervisor -> ניתוב מותנה
    g.add_edge(START, "supervisor")
    g.add_conditional_edges(
        "supervisor", route_by_intent, ["clarify", "apply_flow", "skills_flow", "links_flow", "people_flow"]
    )
    # כל ענף מתכנס ל-respond ואז לסוף
    for node in ("clarify", "apply_flow", "skills_flow", "links_flow", "people_flow"):
        g.add_edge(node, "respond")
    g.add_edge("respond", END)
    return g.compile()


def demo() -> list[dict[str, Any]]:
    """Three messages: a clear apply request, a Hebrew skills request, and an ambiguous one."""
    # מודל מזויף שמחזיר JSON קבוע לכל הודעה, לפי הסדר (לא AI)
    model = scripted(
        '{"type": "apply", "confidence": 0.93}',
        '{"type": "skills", "confidence": 0.88}',
        '{"type": "links", "confidence": 0.41}',
    )
    # בונים את הגרף פעם אחת
    graph = build_graph(model)
    results = []
    for text in ["Find backend jobs at JFrog", "אילו פערים יש לי למשרת ML?", "hmm"]:
        # מריצים כל הודעה בנפרד
        out = graph.invoke({"messages": [HumanMessage(text)], "steps": []})
        print(f"{text!r:40} -> steps={out['steps']} answer={out['answer']!r}")
        results.append(out)
    return results


if __name__ == "__main__":
    demo()

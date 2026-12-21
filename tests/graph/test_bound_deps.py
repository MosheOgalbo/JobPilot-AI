"""Two graphs in one process keep their own ports."""

from __future__ import annotations

from langchain_core.messages import HumanMessage

from app.graph.builder import build_graph
from tests.graph.support import deps_for, fit, intent


async def test_second_graph_does_not_steal_the_first_ports() -> None:
    """Each compiled graph runs with the ports it was built with."""
    first, _writers = deps_for(intent("apply"), fit())
    second, _other = deps_for(intent("apply"), fit())
    graph_a = build_graph(first)
    graph_b = build_graph(second)
    paused_a = await graph_a.ainvoke(
        {"messages": [HumanMessage("Find a backend job")]}, {"configurable": {"thread_id": "a"}}
    )
    paused_b = await graph_b.ainvoke(
        {"messages": [HumanMessage("Find a backend job")]}, {"configurable": {"thread_id": "b"}}
    )
    # הגרף הראשון עדיין רץ עם המודל שלו אחרי שנבנה הגרף השני
    assert paused_a["__interrupt__"][0].value["type"] == "select_job"
    assert paused_b["__interrupt__"][0].value["type"] == "select_job"
    assert first.seen
    assert second.seen

"""Draft a note to a person, then save it only after approval."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.graph.nodes.approval import approved_write_call, rejection_answer
from app.graph.nodes.common import ask, language_of, last_user_text
from app.graph.state import JobPilotState
from app.i18n.catalog import t
from app.schemas.outreach_draft import OutreachDraft


def build_people_flow() -> CompiledStateGraph[Any, Any, Any, Any]:
    """Draft, then the outreach approval interrupt."""
    graph = StateGraph(JobPilotState)
    graph.add_node("draft_outreach", draft_outreach)
    graph.add_node("approve_outreach", approve_outreach)
    graph.add_edge(START, "draft_outreach")
    graph.add_conditional_edges("draft_outreach", _after_draft, {"approve_outreach": "approve_outreach", "end": END})
    graph.add_edge("approve_outreach", END)
    return graph.compile()


def draft_outreach(state: JobPilotState) -> dict[str, Any]:
    """The model must name a source. The channel is email and approval stays on."""
    if state.get("limit_hit"):
        return {}
    value, update = ask(state, "outreach_writer", OutreachDraft, "networking", last_user_text(state))
    if value is None or not isinstance(value, OutreachDraft) or not value.source:
        return {**update, "completed": ["draft_outreach"]}
    payload = value.model_dump()
    payload["channel"] = "email"
    payload["requires_approval"] = True
    return {**update, "outreach": payload, "completed": ["draft_outreach"]}


async def approve_outreach(state: JobPilotState) -> dict[str, Any]:
    """Save the draft only when the user approves or edits it."""
    outreach = state.get("outreach") or {}
    args = {
        "body": str(outreach.get("body") or ""),
        "source": str(outreach.get("source") or ""),
        "channel": "email",
    }
    outcome = await approved_write_call(state, "outreach_save_draft", args, kind="approve_outreach")
    if outcome["status"] != "executed":
        return {"approvals": [outcome], "answer": rejection_answer(state), "completed": ["approve_outreach"]}
    return {
        "approvals": [outcome],
        "answer": t("approval.outreach_draft", language_of(state)),
        "completed": ["approve_outreach"],
    }


def _after_draft(state: JobPilotState) -> str:
    """A missing draft does not open an approval card."""
    if state.get("limit_hit") or not state.get("outreach"):
        return "end"
    return "approve_outreach"

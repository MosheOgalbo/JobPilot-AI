"""Assemble the supervisor and the four flows. Subgraphs are wrapped so list fields are not doubled."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphInterrupt
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.graph.bound import BoundGraph
from app.graph.deps import GraphDeps
from app.graph.nodes.chat import chat_turn
from app.graph.nodes.common import bind_deps
from app.graph.nodes.plan import advance, compose
from app.graph.nodes.preprocess import preprocess_hebrew, route_from_start
from app.graph.nodes.review import review, rework
from app.graph.nodes.supervisor import clarify, respond, supervisor
from app.graph.routing import route_after_advance, route_after_review, route_by_intent
from app.graph.state import JobPilotState
from app.graph.subgraphs.apply_flow import build_apply_flow
from app.graph.subgraphs.links_flow import build_links_flow
from app.graph.subgraphs.people_flow import build_people_flow
from app.graph.subgraphs.skills_flow import build_skills_flow

_APPLY_KEYS = (
    "jobs",
    "job_fits",
    "selected_job_id",
    "draft",
    "critic_report",
    "rewrite_count",
    "approvals",
    "errors",
    "completed",
    "answer",
    "limit_hit",
    "model_calls",
    "cost_usd",
    "flow_notes",
    "skip_reply",
)
_SKILL_KEYS = ("skill_plan", "nlp_results", "errors", "completed", "answer", "limit_hit", "model_calls", "cost_usd")
_LINK_KEYS = ("links", "errors", "completed", "answer", "limit_hit", "model_calls", "cost_usd")
_PEOPLE_KEYS = ("outreach", "approvals", "errors", "completed", "answer", "limit_hit", "model_calls", "cost_usd")


def build_graph(
    deps: GraphDeps,
    checkpointer: Any | None = None,
) -> Any:
    """Supervisor, clarify, up to three flows, a composed reply, then one quality check."""
    bind_deps(deps)
    graph = StateGraph(JobPilotState)
    graph.add_node("preprocess_hebrew", preprocess_hebrew)
    graph.add_node("supervisor", supervisor)
    graph.add_node("clarify", clarify)
    graph.add_node("chat", chat_turn)
    graph.add_node("apply_flow", _wrap(build_apply_flow(), _APPLY_KEYS, blank=("jobs", "job_fits")))
    skills_node = _wrap(build_skills_flow(), _SKILL_KEYS, blank=("nlp_results",))
    links_node = _wrap(build_links_flow(), _LINK_KEYS, blank=("links",))
    graph.add_node("skills_flow", skills_node)
    graph.add_node("links_flow", links_node)
    graph.add_node("people_flow", _wrap(build_people_flow(), _PEOPLE_KEYS, blank=()))
    graph.add_node("parallel_flows", _parallel(skills_node, links_node))
    graph.add_node("advance", advance)
    graph.add_node("compose", compose)
    graph.add_node("review", review)
    graph.add_node("rework", rework)
    graph.add_node("respond", respond)
    graph.add_conditional_edges(START, route_from_start, ["preprocess_hebrew", "supervisor"])
    graph.add_edge("preprocess_hebrew", "supervisor")
    _NEXT = ["clarify", "chat", "apply_flow", "skills_flow", "links_flow", "people_flow", "parallel_flows", "respond"]
    graph.add_conditional_edges("supervisor", route_by_intent, _NEXT)
    graph.add_edge("chat", "review")
    graph.add_edge("clarify", "supervisor")
    for name in ("apply_flow", "skills_flow", "links_flow", "people_flow"):
        graph.add_edge(name, "advance")
    graph.add_conditional_edges(
        "advance",
        route_after_advance,
        ["apply_flow", "skills_flow", "links_flow", "people_flow", "parallel_flows", "compose"],
    )
    graph.add_conditional_edges(
        "parallel_flows",
        route_after_advance,
        ["apply_flow", "skills_flow", "links_flow", "people_flow", "parallel_flows", "compose"],
    )
    graph.add_edge("compose", "review")
    graph.add_conditional_edges(
        "review",
        route_after_review,
        ["respond", "rework", "apply_flow", "skills_flow", "links_flow", "people_flow", "parallel_flows"],
    )
    graph.add_edge("rework", "review")
    graph.add_edge("respond", END)
    # העטיפה קושרת את הפורטים בכל קריאה, גם אם נבנה גרף נוסף באותו תהליך
    return BoundGraph(graph.compile(checkpointer=checkpointer or InMemorySaver()), deps)


def _parallel(skills_node: Any, links_node: Any):
    """Run skills and links together. Neither flow waits for a job pick."""

    async def node(state: JobPilotState, config: RunnableConfig) -> dict[str, Any]:
        plan = [name for name in (state.get("plan") or []) if name in {"skills", "links", "apply", "people"}]
        pending = [name for name in (state.get("review_pending") or []) if name in {"skills", "links"}]
        step = int(state.get("plan_step") or 0)
        remaining = pending or plan[step:]
        batch = [name for name in remaining if name in {"skills", "links"}]
        # רק שני המסלולים העצמאיים רצים כאן. השאר ממשיכים אחר כך
        runners = []
        if "skills" in batch:
            runners.append(skills_node(state, _child_config(config, "skills")))
        if "links" in batch:
            runners.append(links_node(state, _child_config(config, "links")))
        results = await asyncio.gather(*runners) if runners else []
        notes = [str(item).strip() for item in (state.get("flow_notes") or []) if str(item).strip()]
        merged: dict[str, Any] = {"completed": ["parallel_flows"]}
        start_calls = int(state.get("model_calls") or 0)
        start_cost = float(state.get("cost_usd") or 0)
        extra_calls = 0
        extra_cost = 0.0
        for result in results:
            if not isinstance(result, dict):
                continue
            answer = str(result.get("answer") or "").strip()
            if answer and answer not in notes:
                notes.append(answer)
            extra_calls += max(int(result.get("model_calls") or start_calls) - start_calls, 0)
            extra_cost += max(float(result.get("cost_usd") or start_cost) - start_cost, 0)
            for key, value in result.items():
                if key in {"answer", "completed", "model_calls", "cost_usd", "flow_notes"}:
                    continue
                merged[key] = value
        merged["flow_notes"] = notes
        merged["plan_step"] = step + len(batch)
        merged["model_calls"] = start_calls + extra_calls
        merged["cost_usd"] = start_cost + extra_cost
        if notes:
            merged["answer"] = notes[-1]
        if pending:
            merged["review_pending"] = []
        return merged

    return node


def _child_config(config: RunnableConfig, namespace: str) -> RunnableConfig:
    """A separate checkpoint so two subgraphs do not overwrite each other."""
    raw = dict(config.get("configurable") or {})
    thread = str(raw.get("thread_id") or "thread")
    # מפתחות ההורה גורמים ל-aget_state לקרוא את הצ'קפוינט של הגרף הראשי
    configurable = {
        key: value
        for key, value in raw.items()
        if not str(key).startswith("__pregel") and key not in {"checkpoint_map", "checkpoint_id", "checkpoint_ns"}
    }
    configurable["thread_id"] = f"{thread}:{namespace}"
    return {"configurable": configurable}


def _wrap(subgraph: CompiledStateGraph[Any, Any, Any, Any], keys: Iterable[str], *, blank: tuple[str, ...]):
    """Run the subgraph with empty reducer inputs and return only its new keys."""

    async def node(state: JobPilotState, config: RunnableConfig) -> dict[str, Any]:
        # רשימות הרדוסר מתחילות ריקות. שדות קריאה כמו משרות קיימות מועתקים כמו שהם
        payload: dict[str, Any] = {
            "messages": state.get("messages") or [],
            "language": state.get("language") or "",
            "intent": state.get("intent"),
            "jobs": [] if "jobs" in blank else list(state.get("jobs") or []),
            "job_fits": [] if "job_fits" in blank else list(state.get("job_fits") or []),
            "selected_job_id": state.get("selected_job_id") or "",
            "nlp_results": [],
            "links": [],
            "approvals": [],
            "errors": [],
            "completed": [],
            "run_id": state.get("run_id") or "",
            "thread_id": state.get("thread_id") or "",
            "session_summary": state.get("session_summary") or "",
            "user_memory": list(state.get("user_memory") or []),
            "started_at": state.get("started_at") or 0,
            "intent_threshold": state.get("intent_threshold") or 0.7,
            "max_rewrites": state.get("max_rewrites") or 2,
            "model_calls": state.get("model_calls") or 0,
            "cost_usd": state.get("cost_usd") or 0,
            "profile_id": state.get("profile_id") or "",
        }
        # הזרמת תת-הגרף מעבירה משרות שהגיעו באמצע, בלי לחכות לסיום שני החיפושים
        interrupted: Any = None
        async for item in subgraph.astream(payload, config, stream_mode=["updates", "custom"]):
            mode, update = _stream_part(item)
            if mode == "custom":
                _forward(update)
                continue
            if isinstance(update, dict) and "__interrupt__" in update:
                interrupted = update["__interrupt__"]
                continue
            # שמות הצמתים הפנימיים נשארים בשורת המצב, גם כשהתת-גרף רץ בזרם
            if isinstance(update, dict):
                for name in update:
                    if name != "__interrupt__":
                        _forward({"type": "step", "node": name})
        if interrupted:
            raise GraphInterrupt(interrupted)
        snapshot = await subgraph.aget_state(config)
        out = snapshot.values or {}
        projected: dict[str, Any] = {}
        for key in keys:
            if key in out and out[key] not in (None, ""):
                projected[key] = out[key]
        # ביטול בתוך המסלול חייב להגיע לניתוב, אחרת המסלול הבא יתחיל בכל זאת
        if "chain_stop" in out:
            projected["chain_stop"] = bool(out["chain_stop"])
        # מחרוזת ריקה מוחקת בחירה קודמת כשהמשתמש ביטל או חידד את החיפוש
        if "selected_job_id" in out:
            projected["selected_job_id"] = str(out.get("selected_job_id") or "")
        return projected

    return node


def _forward(update: Any) -> None:
    """Send one custom chunk to the parent stream. A direct call has no writer."""
    if not isinstance(update, dict):
        return
    try:
        from langgraph.config import get_stream_writer

        get_stream_writer()(update)
    except Exception:
        return


def _stream_part(item: Any) -> tuple[str, Any]:
    """Split a mixed stream chunk into its mode and payload."""
    if isinstance(item, tuple) and len(item) == 2 and item[0] in {"updates", "custom"}:
        return str(item[0]), item[1]
    if isinstance(item, tuple) and len(item) == 3 and item[1] in {"updates", "custom"}:
        return str(item[1]), item[2]
    return "updates", item

"""Graph test doubles. No network and no API key."""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.types import Command
from pydantic import SecretStr

from app.graph.builder import build_graph
from app.graph.deps import GraphDeps, WritePort
from app.mcp.approval_token import MemoryApprovalStore, verify_and_consume_approval
from app.settings import Settings
from tests.scripted_model import scripted, tool_call_message

SECRET = "test-approval-secret-value-32bytes"


def settings(**overrides: Any) -> Settings:
    """Offline settings. The approval secret is a test value, not a real one."""
    values: dict[str, Any] = {
        "_env_file": None,
        "model_name": "offline:demo",
        "embedding_model": "offline:demo",
        "fallback_enabled": False,
        "fallback_model_names": [],
        "model_max_retries": 0,
        "model_retry_initial_delay_seconds": 0,
        "hebrew_nlp_providers": ["rules"],
        "approval_secret": SecretStr(SECRET),
        "max_model_calls": 12,
        "request_deadline_seconds": 120,
        "max_cost_per_run_usd": 1,
        "intent_confidence_threshold": 0.7,
        "max_rewrites": 2,
        "answer_review_enabled": False,
        "answer_review_plain_chat": False,
        "max_answer_reviews": 1,
        "jobs_source": "fixtures",
        "record_runs": False,
    }
    values.update(overrides)
    return Settings(**values)


class Recorder:
    """A WRITE stand-in that consumes the same token the graph just issued."""

    def __init__(self, name: str, store: MemoryApprovalStore, chosen: Settings) -> None:
        self.name = name
        self.calls: list[dict[str, Any]] = []
        self.store = store
        self.settings = chosen

    async def ainvoke(self, args: dict[str, Any]) -> str:
        """Refuse a token that was not issued for these arguments."""
        verify_and_consume_approval(
            args["approval_id"],
            self.name,
            args,
            store=self.store,
            secret=SECRET,
            settings=self.settings,
        )
        self.calls.append(dict(args))
        return "ok"


def job(description: str = "Backend role with FastAPI.", job_id: str = "1001") -> dict[str, str]:
    """One fictional opening."""
    return {
        "job_id": job_id,
        "title": "Backend engineer",
        "company": "Northwind",
        "location": "Tel Aviv",
        "description": description,
        "source": "fixture",
    }


def evidence(_query: str) -> list[dict[str, Any]]:
    """One retrieved id. Claims that cite anything else are dropped."""
    return [{"evidence_id": "ev-1", "score": 0.8}]


def deps_for(*replies: Any, **overrides: Any) -> tuple[GraphDeps, dict[str, Recorder]]:
    """A scripted model plus recorders for the three write tools."""
    chosen = settings(**{key: value for key, value in overrides.items() if key in Settings.model_fields})
    port_overrides = {key: value for key, value in overrides.items() if key not in Settings.model_fields}
    store = MemoryApprovalStore()
    model = scripted(*replies)
    recorders = {
        name: Recorder(name, store, chosen) for name in ("gmail_create_draft", "tracker_upsert", "outreach_save_draft")
    }
    ports = GraphDeps(
        settings=chosen,
        light=model,
        main=model,
        list_jobs=lambda: [job()],
        search_evidence=evidence,
        web_search=lambda _query: {"provider": "fixture", "results": [], "notice": "search unavailable"},
        validate_links=lambda urls: {"ok": list(urls), "dropped": []},
        writes={name: WritePort(name, recorder.ainvoke) for name, recorder in recorders.items()},
        store=store,
        approval_secret=SECRET,
    )
    for key, value in port_overrides.items():
        setattr(ports, key, value)
    return ports, recorders


def intent(
    name: str,
    confidence: float = 0.93,
    follow_up: str | None = None,
    reading: str = "",
    agents: list[str] | None = None,
) -> Any:
    """One supervisor tool call. follow_up is a second flow when the user asked for two tasks."""
    fields: dict[str, Any] = {"intent": name, "confidence": confidence}
    if follow_up:
        fields["follow_up"] = follow_up
    if reading:
        fields["reading"] = reading
    if agents:
        fields["agents"] = agents
    return tool_call_message("Intent", **fields)


def answer_review(*, ok: bool, missing: list[str] | None = None, note: str = "") -> Any:
    """One closing check. A failure can name flows that still have to run."""
    return tool_call_message(
        "AnswerReview",
        understood=ok,
        answers_request=ok,
        quality_ok=ok,
        send_back=not ok,
        missing_agents=missing or [],
        note=note,
    )


def fit() -> Any:
    """A covered requirement that cites the retrieved id."""
    return tool_call_message(
        "JobFit",
        job_id="1001",
        summary="FastAPI is covered.",
        requirements=[{"requirement": "FastAPI", "status": "met", "evidence_ids": ["ev-1"]}],
    )


def draft() -> Any:
    """A short letter whose claim cites the same id."""
    return tool_call_message(
        "ApplicationDraft",
        job_id="1001",
        subject="Backend engineer",
        body="I built a FastAPI service for an internal demo.",
        language="en",
        claims=[{"sentence": "I built a FastAPI service.", "evidence_ids": ["ev-1"]}],
    )


def critic(passed: bool, issue: str = "") -> Any:
    """Pass or fail. A failure names the issue."""
    return tool_call_message(
        "CriticReport",
        passed=passed,
        issues=[issue] if issue else [],
        unsupported_claims=[],
    )


def run(
    ports: GraphDeps,
    message: str,
    *resumes: Any,
    thread_id: str = "t-1",
    extra: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Start a thread and apply each resume. One event loop for the whole conversation."""
    graph = build_graph(ports)

    async def _go() -> list[dict[str, Any]]:
        config = {"configurable": {"thread_id": thread_id}}
        payload: dict[str, Any] = {"messages": [HumanMessage(message)]}
        if extra:
            payload.update(extra)
        steps = [await graph.ainvoke(payload, config)]
        for decision in resumes:
            steps.append(await graph.ainvoke(Command(resume=decision), config))
        return steps

    return asyncio.run(_go())

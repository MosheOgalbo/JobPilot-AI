"""Ports the nodes call. Tests pass fakes. The default wires the local read tools."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from app.llm.factory import is_light_agent
from app.llm.pricing import estimate_cost_usd
from app.mcp.approval_token import ApprovalStore, MemoryApprovalStore
from app.settings import Settings

ReadJobs = Callable[[], list[dict[str, Any]]]
ReadEvidence = Callable[[str], list[dict[str, Any]]]
ReadSearch = Callable[[str], dict[str, Any]]
CheckLinks = Callable[[list[str]], dict[str, list[str]]]
WriteCall = Callable[[dict[str, Any]], Awaitable[Any]]


@dataclass
class WritePort:
    """One WRITE tool. ``ainvoke`` runs only after a token was issued."""

    name: str
    ainvoke: WriteCall


@dataclass
class GraphDeps:
    """Everything a node is allowed to touch, injected once per graph."""

    settings: Settings
    light: BaseChatModel | None = None
    main: BaseChatModel | None = None
    agents: dict[str, BaseChatModel] = field(default_factory=dict)
    list_jobs: ReadJobs = field(default_factory=lambda: lambda: [])
    search_evidence: ReadEvidence = field(default_factory=lambda: lambda _query: [])
    search_jobs: ReadEvidence = field(default_factory=lambda: lambda _query: [])
    web_search: ReadSearch = field(
        default_factory=lambda: lambda _query: {"results": [], "notice": "search unavailable"}
    )
    validate_links: CheckLinks = field(default_factory=lambda: lambda urls: {"ok": list(urls), "dropped": []})
    writes: dict[str, WritePort] = field(default_factory=dict)
    store: ApprovalStore | None = None
    approval_secret: str | None = None
    clock: Callable[[], float] = time.monotonic
    cost_per_call: float | None = None
    seen: list[str] = field(default_factory=list)

    def model_for(self, agent: str) -> BaseChatModel | None:
        """The agent's own model, or the injected light/main stand-in in tests."""
        # טבלה חיה קודמת. בדיקה בלי טבלה נופלת למודל המוזרק
        chosen = self.agents.get(agent)
        if chosen is not None:
            return chosen
        if is_light_agent(agent):
            return self.light if self.light is not None else self.main
        return self.main if self.main is not None else self.light

    def call_cost(self) -> float:
        """A fixed test cost, otherwise the offline table for a short call."""
        if self.cost_per_call is not None:
            return self.cost_per_call
        name = self.settings.model_name or "offline:demo"
        return estimate_cost_usd(name, 500, 200)

    def approval_store(self) -> ApprovalStore:
        """The injected store, or a memory store when the graph is built for a test."""
        if self.store is None:
            self.store = MemoryApprovalStore()
        return self.store

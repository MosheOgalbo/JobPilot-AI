"""A new SQLite connection resumes the same thread."""

from __future__ import annotations

import asyncio
from pathlib import Path

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from app.graph.builder import build_graph
from app.graph.checkpointer import open_checkpointer
from tests.graph.support import critic, deps_for, draft, fit, intent


def test_restart_resumes_the_same_thread(tmp_path: Path) -> None:
    """Close the checkpoint file after the first pause, then approve on a new connection."""
    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True))
    path = str(tmp_path / "checkpoints.sqlite")
    config = {"configurable": {"thread_id": "thread-restart"}}

    async def _go() -> str:
        async with open_checkpointer(path) as saver:
            graph = build_graph(ports, saver)
            paused = await graph.ainvoke({"messages": [HumanMessage("Find a backend job")]}, config)
            assert paused["__interrupt__"][0].value["type"] == "select_job"
            assert writers["gmail_create_draft"].calls == []
        async with open_checkpointer(path) as saver:
            graph = build_graph(ports, saver)
            pending = await graph.ainvoke(Command(resume={"type": "select", "job_id": "1001"}), config)
            assert pending["__interrupt__"][0].value["type"] == "approve_draft"
            assert writers["gmail_create_draft"].calls == []
            done = await graph.ainvoke(Command(resume={"type": "approve"}), config)
            return str(done["answer"])

    answer = asyncio.run(_go())
    assert "Draft created for Northwind (not sent)" in answer
    assert "recipient is empty" in answer
    assert len(writers["gmail_create_draft"].calls) == 1
    assert len(writers["tracker_upsert"].calls) == 1

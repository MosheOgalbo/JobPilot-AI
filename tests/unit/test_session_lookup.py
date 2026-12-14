"""A repeated question in this thread does not call the model."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from app.graph.builder import build_graph
from app.graph.nodes.common import bind_deps
from app.graph.nodes.supervisor import supervisor_request
from app.graph.session_lookup import earlier_user_lines, repeated_answer
from app.graph.subgraphs.apply_flow import fit_analyst
from app.service import JobPilotService
from tests.graph.support import deps_for, job


def test_earlier_lines_drop_the_current_question() -> None:
    """The request stays the latest line. Older user lines are the session."""
    messages = [HumanMessage("חפש משרות backend"), AIMessage("יש רשימה"), HumanMessage("ומה איתם")]
    assert earlier_user_lines(messages) == ["חפש משרות backend"]
    assert repeated_answer(messages, "חפש משרות backend") == "יש רשימה"
    assert repeated_answer(messages, "ומה איתם") == ""


def test_a_vague_follow_up_keeps_the_earlier_question() -> None:
    """A short follow-up carries the question already asked in this chat."""
    text = supervisor_request(
        {"messages": [HumanMessage("חפש משרות backend"), AIMessage("יש רשימה"), HumanMessage("ומה איתם")]}
    )
    assert text.startswith("ומה איתם")
    assert "earlier_questions=" in text
    assert "חפש משרות backend" in text


def test_a_scored_job_is_not_sent_to_the_model_again() -> None:
    """A fit already stored for this thread is reused."""
    ports, _writers = deps_for()
    bind_deps(ports)
    result = fit_analyst(
        {
            "language": "he",
            "messages": [HumanMessage("חפש משרות backend")],
            "jobs": [job()],
            "job_fits": [{"job_id": "1001", "score": 2, "requirements": []}],
        }
    )
    assert result.get("job_fits") == []
    assert ports.main is not None
    assert ports.main.calls == 0  # type: ignore[attr-defined]


async def test_a_cv_offer_names_the_file_and_chat_answers_without_tools() -> None:
    """A document offers the next steps. A non-task line is answered in chat, with no write."""
    from app.llm.offline_model import OfflineDemoModel
    from app.service import _local_reply

    offer = _local_reply("צירפתי את המסמך קוח.pdf. הוא בבנק הראיות.", "he")
    assert "קוח.pdf" in offer
    assert "משרות" in offer
    ports, writers = deps_for()
    demo = OfflineDemoModel()
    ports.light = demo
    ports.main = demo
    graph = build_graph(ports)
    service = JobPilotService(graph, settings=ports.settings)
    payload = service.chat_payload("מה מזג האוויר היום", "off-topic", "run", "he")
    events = [item async for item in service.stream(payload, "off-topic", lang="he", run_id="run")]
    done = next(item for item in events if item["event"] == "done")
    assert "מיומנות" in done["data"]["answer"]
    assert "לא חיברתי" not in done["data"]["answer"]
    assert not any(item["event"] == "interrupt" for item in events)
    assert all(not recorder.calls for recorder in writers.values())


async def test_the_same_question_skips_the_model() -> None:
    """The second identical request returns the answer already in this thread."""
    ports, _writers = deps_for()
    graph = build_graph(ports)
    service = JobPilotService(graph, settings=ports.settings)
    thread = "same-question"
    await graph.aupdate_state(
        {"configurable": {"thread_id": thread}},
        {
            "messages": [HumanMessage("חפש משרות backend"), AIMessage("יש שש משרות")],
            "answer": "יש שש משרות",
        },
        as_node="respond",
    )
    payload = service.chat_payload("חפש משרות backend", thread, "run", "he")
    events = [item async for item in service.stream(payload, thread, lang="he", run_id="run")]
    done = next(item for item in events if item["event"] == "done")
    assert done["data"]["answer"] == "יש שש משרות"
    assert any(item["data"].get("node") == "session" for item in events)
    assert ports.main is not None
    assert ports.main.calls == 0  # type: ignore[attr-defined]

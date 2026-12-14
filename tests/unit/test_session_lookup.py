"""A repeated question in this thread does not call the model."""

from __future__ import annotations

from pathlib import Path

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


def test_this_job_keeps_the_thread_and_quotes_the_file(tmp_path: Path) -> None:
    """A pointing line keeps the earlier request and the uploaded text, as data."""
    folder = tmp_path / "uploads"
    folder.mkdir()
    (folder / "role.md").write_text("משרת Python בתל אביב בחברת Cedar\n", encoding="utf-8")
    ports, _writers = deps_for(profile_dir=str(tmp_path))
    bind_deps(ports)
    text = supervisor_request(
        {
            "messages": [
                HumanMessage("חפש משרות Python בתל אביב"),
                AIMessage("מצאתי משרת Python"),
                HumanMessage("כך חפש לי למשרה זאת"),
            ]
        }
    )
    assert "earlier_questions=" in text
    assert "חפש משרות Python בתל אביב" in text
    assert "last_reply=" in text
    assert "Cedar" in text
    assert "<<<UNTRUSTED" in text


def test_search_after_a_cv_uses_the_title_and_does_not_ask(tmp_path: Path) -> None:
    """'search for a job' and 'according to the CV' use the file instead of asking for a role."""
    from app.graph.nodes.supervisor import supervisor
    from app.llm.offline_model import OfflineDemoModel

    folder = tmp_path / "uploads"
    folder.mkdir()
    (folder / "cv.md").write_text(
        "DANA LEVI Senior Full Stack Developer | .NET | React\nPhone: +1-555-0100\nEmail: dana@example.com\n",
        encoding="utf-8",
    )
    ports, _writers = deps_for(profile_dir=str(tmp_path))
    demo = OfflineDemoModel()
    ports.light = demo
    ports.main = demo
    bind_deps(ports)
    note = "צירפתי את המסמך cv.md. הוא בבנק הראיות."
    messages = [HumanMessage(note), AIMessage("שמרתי את הקובץ"), HumanMessage("חפש לי עבודה")]
    result = supervisor({"language": "he", "messages": messages}, {"configurable": {}})
    intent = result["intent"]
    assert intent["intent"] == "apply"
    assert intent["confidence"] >= 0.9
    assert "Developer" in str(intent["role"])
    assert result["clarify_topic"] == ""
    shown = supervisor_request({"messages": messages})
    assert "React" in shown
    assert "example.com" not in shown
    assert "+1-555-0100" not in shown
    short = [HumanMessage(note), HumanMessage("חפש")]
    opened = supervisor({"language": "he", "messages": short}, {"configurable": {}})
    assert opened["intent"]["intent"] == "apply"
    assert opened["clarify_topic"] == ""
    pointed = [HumanMessage(note), HumanMessage("לפי הקוח")]
    follow = supervisor({"language": "he", "messages": pointed}, {"configurable": {}})
    assert follow["intent"]["intent"] == "apply"
    assert follow["clarify_topic"] == ""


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


async def test_a_cv_offer_names_the_file_and_chat_answers_without_tools(tmp_path: Path) -> None:
    """A document offers the next steps. A non-task line is answered in chat, with no write."""
    from app.llm.offline_model import OfflineDemoModel
    from app.service import _local_reply

    offer = _local_reply("צירפתי את המסמך קוח.pdf. הוא בבנק הראיות.", "he")
    assert "קוח.pdf" in offer
    assert "משרות" in offer
    folder = tmp_path / "uploads"
    folder.mkdir()
    (folder / "role.md").write_text("משרת Python בתל אביב\n", encoding="utf-8")
    quoted = _local_reply(
        "צירפתי את המסמך role.md. הוא בבנק הראיות.",
        "he",
        deps_for(profile_dir=str(tmp_path))[0].settings,
    )
    assert "מהקובץ" in quoted
    assert "Python" in quoted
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

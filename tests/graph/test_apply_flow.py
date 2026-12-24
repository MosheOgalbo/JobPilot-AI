"""Apply flow interrupts: select, critic cap, approve once, reject never writes."""

from __future__ import annotations

from tests.graph.support import critic, deps_for, draft, fit, intent, run


def _card(step: dict[str, object]) -> dict[str, object]:
    """The value the graph paused with."""
    interrupts = step["__interrupt__"]
    return interrupts[0].value  # type: ignore[index]


def test_apply_pauses_before_any_write_and_approve_writes_once() -> None:
    """No write tool runs before the card. Approve runs each write one time."""
    import asyncio

    from langchain_core.messages import HumanMessage
    from langgraph.types import Command

    from app.graph.builder import build_graph

    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True))
    graph = build_graph(ports)
    config = {"configurable": {"thread_id": "apply-once"}}

    async def _go() -> None:
        paused = await graph.ainvoke({"messages": [HumanMessage("Find a backend job")]}, config)
        assert _card(paused)["type"] == "select_job"
        assert writers["gmail_create_draft"].calls == []
        pending = await graph.ainvoke(Command(resume={"type": "select", "job_id": "1001"}), config)
        assert _card(pending)["type"] == "approve_draft"
        assert [item["tool"] for item in _card(pending)["writes"]] == ["gmail_create_draft", "tracker_upsert"]
        assert writers["gmail_create_draft"].calls == []
        assert writers["tracker_upsert"].calls == []
        done = await graph.ainvoke(Command(resume={"type": "approve"}), config)
        assert "Draft created for Northwind (not sent)" in done["answer"]
        assert "recipient is empty" in done["answer"]
        assert writers["gmail_create_draft"].calls[0]["to"] == ""
        assert len(writers["gmail_create_draft"].calls) == 1
        assert len(writers["tracker_upsert"].calls) == 1
        assert "approval_id" in writers["gmail_create_draft"].calls[0]

    asyncio.run(_go())


def test_reject_writes_nothing() -> None:
    """A rejection is audited and neither write tool is called."""
    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True))
    _paused, _picked, done = run(
        ports,
        "Find a backend job",
        {"type": "select", "job_id": "1001"},
        {"type": "reject"},
    )
    assert writers["gmail_create_draft"].calls == []
    assert writers["tracker_upsert"].calls == []
    assert done["answer"] == "The action was rejected. Nothing was written."
    assert [event.outcome for event in ports.approval_store().events] == ["refused", "refused"]


def test_edit_is_revalidated_before_the_token() -> None:
    """The edited subject is what the tool receives, not the original draft."""
    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True))
    edited = {
        "gmail_create_draft": {
            "subject": "Edited subject",
            "body": "Edited body text.",
            "to": "",
        },
        "tracker_upsert": {
            "job_id": "1001",
            "company": "Northwind",
            "title": "Backend engineer",
            "status": "draft_created",
            "draft_ref": "",
        },
    }
    run(
        ports,
        "Find a backend job",
        {"type": "select", "job_id": "1001"},
        {"type": "edit", "args": edited},
    )
    assert writers["gmail_create_draft"].calls[0]["subject"] == "Edited subject"
    assert len(writers["gmail_create_draft"].calls) == 1


def test_critic_escalates_after_two_rewrites() -> None:
    """Three failed reviews stop the loop. Cancel still writes nothing."""
    ports, writers = deps_for(
        intent("apply"),
        fit(),
        draft(),
        critic(False, "unsupported"),
        draft(),
        critic(False, "unsupported"),
        draft(),
        critic(False, "unsupported"),
    )
    steps = run(ports, "Find a backend job", {"type": "select", "job_id": "1001"}, {"type": "cancel"})
    assert _card(steps[1])["type"] == "escalate"
    assert steps[2]["rewrite_count"] == 2
    assert writers["gmail_create_draft"].calls == []
    assert steps[2]["answer"] == "Stopped. Nothing was saved."


def test_a_job_request_without_a_role_asks_before_search() -> None:
    """A bare job request asks which role. It does not open the board yet."""
    ports, writers = deps_for(intent("apply", 0.95))
    paused = run(ports, "מצא לי משרה")[0]
    card = _card(paused)
    assert card["type"] == "clarify"
    assert card["question"] == "איזה תפקיד לחפש?"
    assert writers["gmail_create_draft"].calls == []


def test_low_confidence_asks_before_a_flow() -> None:
    """The first pause is a question. The second intent is what gets routed."""
    ports, writers = deps_for(
        intent("apply", 0.2),
        intent("links", 0.9),
        search_evidence=lambda _query: [],
    )
    paused, done = run(ports, "hmm", "find links about FastAPI")
    assert _card(paused)["type"] == "clarify"
    assert writers["gmail_create_draft"].calls == []
    assert "Search did not return links" in done["answer"]


def test_every_opening_is_scored_and_the_model_sees_evidence_text() -> None:
    """Fit runs per job, and the prompt includes the retrieved sentence."""
    from tests.graph.support import job as opening
    from tests.scripted_model import tool_call_message

    missing = tool_call_message(
        "JobFit",
        job_id="low",
        summary="No overlap.",
        requirements=[{"requirement": "Kubernetes", "status": "missing", "evidence_ids": []}],
    )
    openings = [opening("Needs Kubernetes only.", "low"), opening("Backend role with FastAPI.", "high")]

    def search(_query: str) -> list[dict[str, object]]:
        return [{"evidence_id": "ev-1", "text": "Built a FastAPI service in 2024.", "score": 0.9}]

    ports, _writers = deps_for(
        intent("apply"),
        missing,
        fit(),
        draft(),
        critic(True),
        list_jobs=lambda: openings,
        search_evidence=search,
    )
    paused = run(ports, "Find a backend job")[0]
    seen = "\n".join(ports.seen)
    assert "<evidence>" in seen
    assert "Built a FastAPI service in 2024." in seen
    assert [item["job_id"] for item in _card(paused)["jobs"]] == ["high", "low"]


def test_job_search_shows_the_index_and_tavily() -> None:
    """Index rows stay first. Tavily rows are added beside them and labeled."""
    from langchain_core.messages import HumanMessage

    from app.graph.nodes.common import bind_deps
    from app.graph.subgraphs.apply_flow import collect_jobs

    openings = [
        {"job_id": "2002", "title": "מהנדסת נתונים", "company": "Cedar", "description": "חיפה"},
        {"job_id": "be", "title": "Backend engineer", "description": "Python"},
    ]
    web_calls: list[str] = []

    def web(query: str) -> dict[str, object]:
        web_calls.append(query)
        return {
            "provider": "tavily",
            "results": [{"title": "Remote backend", "url": "https://example.com/backend", "snippet": "Python"}],
        }

    ports, _writers = deps_for(
        list_jobs=lambda: openings,
        search_jobs=lambda _query: [{"source": "civil-service#2002", "text": "חיפה", "evidence_id": "abc"}],
        web_search=web,
    )
    bind_deps(ports)
    ranked = collect_jobs({"messages": [HumanMessage(content="מצא משרת נתונים")]})
    assert ranked["jobs"][0]["job_id"] == "2002"
    assert [item["origin"] for item in ranked["jobs"]] == ["rag", "tavily"]
    assert ranked["jobs"][1]["url"] == "https://example.com/backend"
    assert web_calls == ["מצא משרת נתונים"]

    ports.search_jobs = lambda _query: []
    bind_deps(ports)
    fallback = collect_jobs({"messages": [HumanMessage(content="מצא משרת נתונים")]})
    assert web_calls == ["מצא משרת נתונים", "מצא משרת נתונים"]
    assert fallback["jobs"][0]["source"] == "tavily"
    assert fallback["jobs"][0]["origin"] == "tavily"
    assert fallback["jobs"][0]["url"] == "https://example.com/backend"


def test_the_faster_source_is_streamed_before_the_slower_one() -> None:
    """RAG can reach the stream while Tavily is still running."""
    import asyncio
    import time

    from langchain_core.messages import HumanMessage

    from app.graph.builder import build_graph

    def web(_query: str) -> dict[str, object]:
        time.sleep(0.45)
        return {
            "provider": "tavily",
            "results": [{"title": "Remote backend", "url": "https://example.com/backend", "snippet": "Python"}],
        }

    ports, _writers = deps_for(
        intent("apply"),
        fit(),
        fit(),
        list_jobs=lambda: [{"job_id": "9", "title": "רופא", "description": "מחלקה"}],
        search_jobs=lambda _query: [
            {
                "source": "dev-roles#dev101",
                "text": "Python React",
                "evidence_id": "abc",
                "section": "Full Stack",
                "company": "Studio",
            }
        ],
        web_search=web,
    )
    graph = build_graph(ports)

    async def _go() -> float:
        started = time.perf_counter()
        async for item in graph.astream(
            {"messages": [HumanMessage(content="מצא משרת backend")]},
            {"configurable": {"thread_id": "race-sources"}},
            stream_mode=["updates", "custom"],
        ):
            mode, payload = _stream_item(item)
            if mode != "custom" or not isinstance(payload, dict) or payload.get("type") != "jobs":
                continue
            origins = [row.get("origin") for row in payload.get("jobs") or [] if isinstance(row, dict)]
            if "rag" in origins:
                return time.perf_counter() - started
        return -1.0

    elapsed = asyncio.run(_go())
    assert 0 < elapsed < 0.35


def _stream_item(item: object) -> tuple[str, object]:
    """The same shapes the service accepts from a mixed stream."""
    if isinstance(item, tuple) and len(item) == 2 and item[0] in {"updates", "custom"}:
        return str(item[0]), item[1]
    if isinstance(item, tuple) and len(item) == 3 and item[1] in {"updates", "custom"}:
        return str(item[1]), item[2]
    return "updates", item


def test_a_rag_opening_keeps_the_indexed_title() -> None:
    """A development role that is not on the board still shows its title and company."""
    from langchain_core.messages import HumanMessage

    from app.graph.nodes.common import bind_deps
    from app.graph.subgraphs.apply_flow import collect_jobs

    openings = [{"job_id": "9", "title": "רופא", "company": "לוח", "description": "מחלקה"}]
    ports, _writers = deps_for(
        list_jobs=lambda: openings,
        search_jobs=lambda _query: [
            {
                "source": "dev-roles#dev101",
                "text": "Full Stack Python React",
                "evidence_id": "abc",
                "section": "מפתח/ת Full Stack",
                "company": "סטודיו דוגמה",
            }
        ],
    )
    bind_deps(ports)
    result = collect_jobs({"messages": [HumanMessage(content="מצא משרת backend")]})
    assert result["jobs"][0]["origin"] == "rag"
    assert result["jobs"][0]["title"] == "מפתח/ת Full Stack"
    assert result["jobs"][0]["company"] == "סטודיו דוגמה"
    assert result["jobs"][0]["job_id"] == "dev101"
    assert result["jobs"][0]["apply_email"] == "apply@studio.example"


def test_a_short_board_drops_openings_that_share_no_words() -> None:
    """Five openings are already under the old cap. Only the matching one is kept."""
    from langchain_core.messages import HumanMessage

    from app.graph.nodes.common import bind_deps
    from app.graph.subgraphs.apply_flow import collect_jobs

    openings = [
        {"job_id": f"n{index}", "title": f"רופא {index}", "description": "פסיכיאטריה ומחלקה"} for index in range(4)
    ]
    openings.append({"job_id": "be", "title": "Backend engineer", "description": "Python and FastAPI"})
    ports, _writers = deps_for(list_jobs=lambda: openings, search_evidence=lambda _query: [])
    bind_deps(ports)
    result = collect_jobs({"messages": [HumanMessage(content="מצא משרת backend")]})
    assert [item["job_id"] for item in result["jobs"]] == ["be"]
    assert result["jobs"][0]["origin"] == "board"


def test_no_shared_words_skips_the_fit_model() -> None:
    """Unrelated openings are not scored. The supervisor is the only model call."""
    openings = [
        {"job_id": "a", "title": "רופא", "description": "פסיכיאטריה"},
        {"job_id": "b", "title": "אחות", "description": "מחלקה"},
    ]
    ports, writers = deps_for(intent("apply"), list_jobs=lambda: openings, search_evidence=lambda _query: [])
    done = run(ports, "Find a pottery kiln")[0]
    assert "none were sent for analysis" in done["answer"]
    assert writers["gmail_create_draft"].calls == []
    assert ports.main.calls == 1  # type: ignore[attr-defined]


def test_parallel_map_keeps_input_order() -> None:
    """A slow first item still comes back first. Cards stay tied to the right opening."""
    import time

    from app.graph.subgraphs.apply_flow import _map_ordered

    def work(item: int) -> int:
        if item == 0:
            time.sleep(0.05)
        return item

    assert _map_ordered([0, 1, 2], work, 3) == [0, 1, 2]


def test_a_long_board_is_cut_to_jobs_that_match_the_profile() -> None:
    """Unrelated tenders stay out of the model. The profile match stays first."""
    from langchain_core.messages import HumanMessage

    from app.graph.nodes.common import bind_deps
    from app.graph.subgraphs.apply_flow import collect_jobs

    openings = [
        {"job_id": f"n{index}", "title": f"רופא {index}", "description": "פסיכיאטריה ומחלקה"} for index in range(8)
    ]
    openings.append({"job_id": "be", "title": "Backend engineer", "description": "Python and FastAPI"})
    ports, _writers = deps_for(
        intent("apply"),
        list_jobs=lambda: openings,
        search_evidence=lambda _query: [{"evidence_id": "ev-1", "text": "Built FastAPI services.", "score": 0.9}],
    )
    bind_deps(ports)
    result = collect_jobs({"messages": [HumanMessage(content="מצא משרת backend")]})
    ids = [item["job_id"] for item in result["jobs"]]
    assert ids[0] == "be"
    assert len(ids) <= 6


def test_flat_edit_updates_the_draft_only() -> None:
    """A subject edit must not be sent to the tracker as if it were tracker fields."""
    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True))
    run(
        ports,
        "Find a backend job",
        {"type": "select", "job_id": "1001"},
        {"type": "edit", "args": {"subject": "Edited subject", "body": "Edited body text."}},
    )
    assert writers["gmail_create_draft"].calls[0]["subject"] == "Edited subject"
    assert writers["gmail_create_draft"].calls[0]["to"] == ""
    assert writers["tracker_upsert"].calls[0]["status"] == "draft_created"
    assert writers["tracker_upsert"].calls[0]["job_id"] == "1001"


def test_compare_stays_on_the_selected_opening_and_writes_nothing() -> None:
    """A comparison uses the job already picked. No draft is created."""
    ports, writers = deps_for(intent("apply"), fit())
    done = run(
        ports,
        "תשווה אותה לקורות החיים שלי",
        thread_id="compare",
        extra={"selected_job_id": "1001", "language": "he"},
    )
    assert writers["gmail_create_draft"].calls == []
    assert "Northwind" in str(done[-1].get("answer") or "")
    assert "__interrupt__" not in done[-1]


def test_scripted_apply_transcript(capsys: object) -> None:
    """Print one apply conversation, including both interrupts."""
    ports, _writers = deps_for(intent("apply"), fit(), draft(), critic(True))
    paused, picked, done = run(
        ports,
        "Find a backend job",
        {"type": "select", "job_id": "1001"},
        {"type": "approve"},
    )
    print("user: Find a backend job")
    print("interrupt:", _card(paused))
    print("resume: select 1001")
    print("interrupt:", _card(picked))
    print("resume: approve")
    print("answer:", done["answer"])
    assert "Draft created for Northwind" in done["answer"]


def test_a_claim_without_retrieved_evidence_leaves_the_body() -> None:
    """A sentence whose id was not retrieved is removed, and the critic is told."""
    from app.graph.subgraphs.apply_flow import _draft_with_known_ids, _unsupported_claims
    from app.schemas.application_draft import ApplicationDraft

    draft_in = ApplicationDraft(
        job_id="1001",
        subject="Backend",
        body="I built Python services. I would like the role.",
        claims=[{"sentence": "I built Python services.", "evidence_ids": ["missing-id"]}],
        language="en",
    )
    stored = _draft_with_known_ids(draft_in, set(), "1001")
    assert stored["claims"] == []
    assert "I built Python services." not in stored["body"]
    assert "I would like the role." in stored["body"]
    assert "unsupported sentence removed" in _unsupported_claims(stored, set())


def test_a_letter_that_is_only_an_unsupported_fact_stays_empty() -> None:
    """Removing the only fact does not put the original letter back."""
    from app.graph.subgraphs.apply_flow import _draft_with_known_ids
    from app.schemas.application_draft import ApplicationDraft

    draft_in = ApplicationDraft(
        job_id="1001",
        subject="Backend",
        body="I built Python services.",
        claims=[{"sentence": "I built Python services.", "evidence_ids": ["missing-id"]}],
        language="en",
    )
    stored = _draft_with_known_ids(draft_in, set(), "1001")
    assert stored["body"] == ""
    assert stored["claims"] == []


def test_a_longer_fact_keeps_only_the_cited_sentence() -> None:
    """Years added after a supported claim do not stay in the letter."""
    from app.graph.subgraphs.apply_flow import _draft_with_known_ids
    from app.schemas.application_draft import ApplicationDraft

    draft_in = ApplicationDraft(
        job_id="1001",
        subject="Backend",
        body="I built Python services for 5 years. I would like the role.",
        claims=[{"sentence": "I built Python services.", "evidence_ids": ["ev-1"]}],
        language="en",
    )
    stored = _draft_with_known_ids(draft_in, {"ev-1"}, "1001")
    assert stored["body"] == "I built Python services. I would like the role."
    assert "5 years" not in stored["body"]
    assert stored["claims"][0]["evidence_ids"] == ["ev-1"]


def test_labeled_sentences_ignore_a_fact_that_is_only_in_the_body() -> None:
    """The letter is the labeled lines. A fact hidden in body is not copied."""
    from app.graph.subgraphs.apply_flow import _draft_with_known_ids
    from app.schemas.application_draft import ApplicationDraft

    draft_in = ApplicationDraft(
        job_id="1001",
        subject="Backend",
        body="I led a team of 12 at a company that was never retrieved.",
        claims=[],
        sentences=[
            {"text": "I built Python services.", "kind": "fact", "evidence_ids": ["ev-1"]},
            {"text": "I would like the role.", "kind": "framing"},
        ],
        language="en",
    )
    stored = _draft_with_known_ids(draft_in, {"ev-1"}, "1001")
    assert stored["body"] == "I built Python services. I would like the role."
    assert "team of 12" not in stored["body"]
    assert stored["claims"] == [{"sentence": "I built Python services.", "evidence_ids": ["ev-1"]}]


def test_approve_puts_the_job_email_on_the_draft() -> None:
    """The approved draft is addressed to the job. The tool still only creates a draft."""
    opening = {
        "job_id": "1001",
        "title": "Backend engineer",
        "company": "Northwind",
        "location": "Tel Aviv",
        "description": "Backend role with FastAPI.",
        "apply_email": "jobs@northwind.example",
        "source": "fixture",
    }
    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True), list_jobs=lambda: [opening])
    _paused, pending, done = run(
        ports,
        "Find a backend job",
        {"type": "select", "job_id": "1001"},
        {"type": "approve"},
    )
    writes = pending["__interrupt__"][0].value["writes"]
    gmail = next(item for item in writes if item["tool"] == "gmail_create_draft")
    assert gmail["args"]["to"] == "jobs@northwind.example"
    assert writers["gmail_create_draft"].calls[0]["to"] == "jobs@northwind.example"
    assert "jobs@northwind.example" in done["answer"]
    assert "not sent" in done["answer"].lower()
    assert all("send" not in name for name in writers)


def test_rag_opening_uses_the_fixture_email_when_the_board_lacks_it() -> None:
    """A sample role from the index still drafts to the address stored on that job file."""
    board = {
        "job_id": "9",
        "title": "Physician",
        "company": "Board",
        "location": "Haifa",
        "description": "Ward role.",
        "source": "greenhouse",
    }
    ports, writers = deps_for(
        intent("apply"),
        fit(),
        draft(),
        critic(True),
        list_jobs=lambda: [board],
        search_jobs=lambda _query: [
            {
                "source": "dev-roles#dev102",
                "text": "Backend engineer. Python.",
                "evidence_id": "abc",
                "section": "Backend engineer",
                "company": "Sample lab",
            }
        ],
    )
    # הלוח החי לא מחזיק את משרת הדוגמה. הכתובת מגיעה מקובץ המשרה
    _paused, pending, done = run(
        ports,
        "Find a backend job",
        {"type": "select", "job_id": "dev102"},
        {"type": "approve"},
    )
    writes = pending["__interrupt__"][0].value["writes"]
    gmail = next(item for item in writes if item["tool"] == "gmail_create_draft")
    assert gmail["args"]["to"] == "apply@lab.example"
    assert writers["gmail_create_draft"].calls[0]["to"] == "apply@lab.example"
    assert "apply@lab.example" in done["answer"]
    assert "not sent" in done["answer"].lower()
    assert all("send" not in name for name in writers)


def test_edit_keeps_the_job_email_when_only_the_letter_changes() -> None:
    """A subject edit does not wipe the recipient taken from the job."""
    opening = {
        "job_id": "1001",
        "title": "Backend engineer",
        "company": "Northwind",
        "location": "Tel Aviv",
        "description": "Backend role with FastAPI.",
        "apply_email": "jobs@northwind.example",
        "source": "fixture",
    }
    ports, writers = deps_for(intent("apply"), fit(), draft(), critic(True), list_jobs=lambda: [opening])
    run(
        ports,
        "Find a backend job",
        {"type": "select", "job_id": "1001"},
        {"type": "edit", "args": {"subject": "Edited subject", "body": "Edited body text."}},
    )
    assert writers["gmail_create_draft"].calls[0]["to"] == "jobs@northwind.example"


def test_fit_slots_leave_calls_for_the_draft() -> None:
    """Scoring stops early so the writer and the critic still have calls left."""
    from app.graph.nodes.common import bind_deps
    from app.graph.subgraphs.apply_flow import _fit_slots

    ports, _writers = deps_for(max_model_calls=8, draft_call_reserve=6)
    ports.cost_per_call = 0
    bind_deps(ports)
    slots, blocked = _fit_slots({"model_calls": 1, "cost_usd": 0}, 3)
    assert blocked is False
    assert slots == 1
    none, stopped = _fit_slots({"model_calls": 8, "cost_usd": 0}, 3)
    assert stopped is True
    assert none == 0

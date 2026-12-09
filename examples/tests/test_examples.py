"""Tests for the examples - the course way: scripted fake models, no API key, no network.

Run from the kit root:  python -m pytest -q examples/tests

Sources:
- Course: project/support_app_solution/tests/test_hitl.py, test_reliability.py, test_service.py, conftest.py
- Official: https://docs.langchain.com/oss/python/langchain/test/unit-testing
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from langchain.agents import create_agent

from examples import approval_token as at
from examples import ex01_model_factory_fallback as ex01
from examples import ex02_supervisor_subgraphs as ex02
from examples import ex03_hitl_interrupt as ex03
from examples import ex05_rag_chroma as ex05
from examples import ex06_fastapi_sse as ex06
from examples import ex07_i18n_hebrew as ex07
from examples import ex08_evals_offline as ex08
from examples.fakes import FailingChatModel, scripted


# ---------- 01: retry + fallback ----------
def _agent(primary, fallbacks, retries=2, enabled=True):
    """Build an agent with the resilience middleware and return (agent, telemetry events)."""
    # הגדרות בלי השהיה כדי שהבדיקות יהיו מהירות
    settings = ex01.LLMSettings(
        model_max_retries=retries, model_retry_initial_delay_seconds=0, fallback_enabled=enabled
    )
    events: list[dict] = []
    # הסוכן האמיתי של LangChain עם המודלים המזויפים
    agent = create_agent(
        model=primary, tools=[], middleware=ex01.build_model_middleware(settings, fallbacks, "p", events)
    )
    return agent, events


def test_transient_errors_are_retried_then_primary_answers():
    # הראשי נכשל פעמיים ב-timeout ואז עונה
    primary = FailingChatModel(messages=iter(["primary ok"]), fail_times=2, status_code=408, name="p")
    agent, events = _agent(primary, [scripted("fallback")])
    out = agent.invoke({"messages": [{"role": "user", "content": "hi"}]})
    # הראשי ענה בניסיון השלישי, בלי מעבר לחלופי
    assert out["messages"][-1].content == "primary ok"
    assert primary.calls == 3
    assert events[-1]["fallback_used"] is False


def test_rate_limit_exhausts_retries_then_fallback_answers():
    # הראשי תמיד מחזיר 429
    primary = FailingChatModel(messages=iter([]), status_code=429, name="p")
    fallback = scripted("from fallback")
    fallback.name = "fb"
    agent, events = _agent(primary, [fallback])
    out = agent.invoke({"messages": [{"role": "user", "content": "hi"}]})
    # ניסיון ראשון + 2 חוזרים, ואז החלופי
    assert out["messages"][-1].content == "from fallback"
    assert primary.calls == 3
    assert events[-1] == {**events[-1], "model": "fb", "ok": True, "fallback_used": True}


def test_auth_error_is_not_retried():
    # 401 לא אמור להשתפר בניסיון חוזר
    primary = FailingChatModel(messages=iter([]), status_code=401, name="p")
    agent, _ = _agent(primary, [], retries=2)
    with pytest.raises(Exception, match="401"):
        agent.invoke({"messages": [{"role": "user", "content": "hi"}]})
    # נקרא פעם אחת בלבד
    assert primary.calls == 1


def test_fallback_disabled_raises_after_retries():
    # כשהמנגנון כבוי, אין חלופי גם אם הוגדר
    primary = FailingChatModel(messages=iter([]), status_code=503, name="p")
    agent, _ = _agent(primary, [scripted("never")], retries=1, enabled=False)
    with pytest.raises(Exception, match="503"):
        agent.invoke({"messages": [{"role": "user", "content": "hi"}]})
    assert primary.calls == 2


def test_resilient_runnable_falls_back():
    # אותו רעיון לקריאה ישירה מתוך צומת
    primary = FailingChatModel(messages=iter([]), status_code=500)
    settings = ex01.LLMSettings(model_max_retries=1, fallback_enabled=True)
    runnable = ex01.build_resilient_runnable(settings, primary, [scripted("fb answer")])
    assert runnable.invoke("x").content == "fb answer"
    assert primary.calls == 2


def test_offline_model_needs_no_key():
    # מצב offline:demo עובד בלי מפתח
    model = ex01.create_model(ex01.LLMSettings(model_name="offline:demo"))
    assert "not AI" in model.invoke("hi").content


def test_missing_openai_key_is_a_clear_error(monkeypatch):
    # מפתח חסר => שגיאה ברורה לפני כל קריאת רשת
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        ex01.create_model(ex01.LLMSettings(model_name="openai:gpt-5-mini", openai_api_key=None))


# ---------- 02: supervisor + subgraphs ----------
@pytest.mark.parametrize(
    ("conf", "kind", "route"),
    [(0.9, "apply", "apply_flow"), (0.69, "apply", "clarify"), (0.8, "people", "people_flow")],
)
def test_route_by_intent_is_pure(conf, kind, route):
    # פונקציית ניתוב נבדקת בלי מודל בכלל
    assert ex02.route_by_intent({"intent": ex02.Intent(type=kind, confidence=conf)}) == route


def test_graph_routes_and_handles_invalid_json():
    # תשובה תקינה ואז פלט שבור מהמודל
    graph = ex02.build_graph(scripted('{"type": "skills", "confidence": 0.9}', "not json"))
    ok = graph.invoke({"messages": [("user", "gaps?")], "steps": []})
    bad = graph.invoke({"messages": [("user", "??")], "steps": []})
    assert ok["steps"] == ["supervisor", "skill_planner", "respond"]
    # פלט לא תקין => הבהרה, לא קריסה
    assert bad["steps"] == ["supervisor", "clarify", "respond"]


# ---------- 03: HITL ----------
@pytest.fixture
def clean_hitl():
    # כל בדיקה מתחילה בלי טיוטות ובלי יומן
    ex03.DRAFTS.clear()
    ex03.AUDIT.clear()
    yield
    ex03.DRAFTS.clear()


def test_nothing_is_written_before_approval_and_approve_writes_once(tmp_path: Path, clean_hitl):
    out = ex03.run_case(tmp_path / "c.sqlite", "t1", {"type": "approve"})
    # לפני האישור: אפס טיוטות; אחרי: בדיוק אחת
    assert out["written_before"] == 0
    assert len(ex03.DRAFTS) == 1


def test_reject_never_writes(tmp_path: Path, clean_hitl):
    out = ex03.run_case(tmp_path / "c.sqlite", "t2", {"type": "reject"})
    assert out["result"].startswith("rejected")
    assert ex03.DRAFTS == {}


def test_edit_is_revalidated(tmp_path: Path, clean_hitl):
    # עריכה עם נושא קצר מדי נכשלת בוולידציה של Pydantic
    with pytest.raises(Exception, match="subject"):
        ex03.run_case(
            tmp_path / "c.sqlite", "t3", {"type": "edit", "args": {"subject": "x", "body": "long enough body"}}
        )
    assert ex03.DRAFTS == {}


def test_write_tool_is_idempotent(clean_hitl):
    # אותה כתיבה פעמיים => טיוטה אחת
    args = {"subject": "Same", "body": "Same body text"}
    ex03.gmail_create_draft(args)
    assert "already exists" in ex03.gmail_create_draft(args)
    assert len(ex03.DRAFTS) == 1


# ---------- 04: approval tokens + MCP ----------
def test_approval_token_rules():
    used: set[str] = set()
    args = {"subject": "s", "body": "b"}
    token = at.issue_approval("gmail_create_draft", args)
    # תקין בפעם הראשונה, נדחה בפעם השנייה
    assert at.verify_approval(token, "gmail_create_draft", args, used) is None
    assert "already used" in str(at.verify_approval(token, "gmail_create_draft", args, used))
    # ארגומנטים ששונו או כלי אחר => חתימה לא תואמת
    t2 = at.issue_approval("gmail_create_draft", args)
    assert "signature" in str(at.verify_approval(t2, "gmail_create_draft", {**args, "body": "x"}, used))
    # פג תוקף
    t3 = at.issue_approval("gmail_create_draft", args, ttl_seconds=-1)
    assert "expired" in str(at.verify_approval(t3, "gmail_create_draft", args, used))


def test_mcp_stdio_read_free_write_gated():
    # שרת MCP אמיתי כתהליך נפרד (stdio)
    from examples import ex04_mcp_read_write as ex04

    res = asyncio.run(ex04.demo())
    assert "JFrog" in res["read"]
    assert "refused" in res["no_approval"]
    assert "created" in res["approved"]
    assert "already used" in res["replay"]
    assert "signature mismatch" in res["tampered"]


def test_mcp_in_memory_and_no_send_tool():
    # אותו שרת בתוך התהליך (בלי subprocess) - מהיר לבדיקות
    from examples import ex04_mcp_read_write as ex04
    from examples import ex04_mcp_server as server

    async def names():
        from langchain.mcp import MCPAdapter

        async with MCPAdapter(server.mcp) as adapter:
            return [t.name for t in await adapter.list_tools()]

    tool_names = asyncio.run(names())
    # כל כלי מסווג, ואין כלי שליחה
    assert set(tool_names) == ex04.READ_ONLY_TOOLS | ex04.WRITE_TOOLS
    assert not any("send" in n for n in tool_names)


# ---------- 05: RAG ----------
def test_rag_ingest_is_idempotent_and_threshold_marks_missing(tmp_path: Path):
    store = ex05.open_store(str(tmp_path))
    # אינדוקס שני לא מוסיף כלום
    assert ex05.ingest(store, ex05.PROFILE) == 3
    assert ex05.ingest(store, ex05.PROFILE) == 0
    # דרישה רלוונטית מקבלת ראיה; לא רלוונטית מסומנת missing
    assert ex05.find_evidence(store, "FastAPI Docker backend")
    assert ex05.find_evidence(store, "Kubernetes operator in Go") == []


def test_evidence_id_is_stable():
    assert ex05.evidence_id("a", "b") == ex05.evidence_id("a", "b") != ex05.evidence_id("a", "c")


# ---------- 06: FastAPI SSE ----------
def test_sse_interrupt_409_and_resume():
    from fastapi.testclient import TestClient

    client = TestClient(ex06.app)
    events = ex06.parse_sse(client.post("/chat", json={"message": "hi"}).text)
    # סדר האירועים: start, step, interrupt
    assert [e for e, _ in events] == ["start", "step", "interrupt"]
    tid = events[0][1]["thread_id"]
    # הודעה חדשה בזמן המתנה => 409
    assert client.post("/chat", json={"message": "again", "thread_id": tid}).status_code == 409
    done = ex06.parse_sse(client.post(f"/threads/{tid}/resume", json={"decision": "reject"}).text)
    assert done[-1][0] == "done"
    assert done[-2][1]["update"]["answer"] == "rejected, nothing written"
    # אין מה להמשיך יותר
    assert client.post(f"/threads/{tid}/resume", json={"decision": "approve"}).status_code == 409


def test_health():
    from fastapi.testclient import TestClient

    assert TestClient(ex06.app).get("/health").json() == {"status": "ok"}


# ---------- 07: i18n ----------
@pytest.mark.parametrize(
    ("text", "lang"), [("hello", "en"), ("שלום עולם", "he"), ("", "en"), ("I know Python and Docker well ב", "mixed")]
)
def test_detect_language(text, lang):
    assert ex07.detect_language(text) == lang


def test_i18n_keys_in_sync_and_translation():
    # אותם מפתחות בשתי השפות
    assert ex07.missing_keys() == {"missing_in_he": set(), "missing_in_en": set()}
    assert "JFrog" in ex07.t("draft.created", "he", company="JFrog")
    assert ex07.html_dir("he") == "rtl"


def test_resolve_language_precedence():
    # בקשה מפורשת גוברת על זיהוי
    assert ex07.resolve_language("en", "שלום") == "en"
    assert ex07.resolve_language(None, "שלום") == "he"
    assert ex07.resolve_language(None, "", default="en") == "en"


def test_hebrew_prefix_rules():
    assert ex07.normalize_hebrew("בפיתוח ב-Python") == ["פיתוח", "python"]
    # מילים מוגנות לא נפגעות
    assert ex07.normalize_hebrew("משרות") == ["משרות"]


# ---------- 08: evals ----------
def test_offline_eval_accuracy():
    assert ex08.demo() == 1.0


# ---------- Skills: valid front-matter, same content for every AI tool ----------
def test_skills_valid_and_in_sync():
    import re

    import yaml

    # שורש ה-kit (שתי תיקיות מעל קובץ הבדיקה)
    root = Path(__file__).resolve().parents[2]
    # Cursor טוען Skills מ-.agents/skills/ (docs: cursor.com/docs/context/skills). בגרסה הרזה אין עותק כפול ב-.claude/
    generic = root / ".agents" / "skills"
    names = sorted(p.name for p in generic.iterdir() if p.is_dir())
    # שבעת ה-Skills שהוגדרו לפרויקט
    assert len(names) == 7
    for name in names:
        text = (generic / name / "SKILL.md").read_text(encoding="utf-8")
        # front-matter לפי agentskills.io: name זהה לשם התיקייה, description עד 1024 תווים
        meta = yaml.safe_load(text.split("---")[1])
        assert meta["name"] == name and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)
        assert 0 < len(meta["description"]) <= 1024

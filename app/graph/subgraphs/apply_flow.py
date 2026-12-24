"""Apply: collect jobs, score fit, let the user pick, then draft, critic, and approval."""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast
from urllib.parse import urlparse

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from app.errors import JobPilotError
from app.graph.conversation import (
    is_constraint,
    is_fit_question,
    keeps_current_opening,
    ordinal_job_id,
    read_uploaded_file,
    search_text,
)
from app.graph.limits import limit_reason, limit_update, remaining_calls
from app.graph.nodes.approval import approved_write_call, build_preview, rejection_answer
from app.graph.nodes.common import (
    ask,
    classified_text,
    deps,
    invoke_prepared,
    language_of,
    last_user_text,
    model_messages,
)
from app.graph.routing import route_after_critic, route_after_escalate, route_after_select
from app.graph.scoring import fit_score
from app.graph.session_lookup import clip_for_reply, earlier_user_lines, last_assistant_line
from app.graph.state import JobPilotState
from app.guardrails.evidence_validator import experience_citations
from app.guardrails.untrusted import wrap_untrusted
from app.i18n.catalog import t
from app.rag.documents import latest_upload_excerpt
from app.schemas.application_draft import ApplicationDraft
from app.schemas.critic_report import CriticReport
from app.schemas.job_fit import JobFit
from app.tools.greenhouse import fixture_apply_email
from app.tools.job_email import posting_apply_email


def build_apply_flow() -> CompiledStateGraph[Any, Any, Any, Any]:
    """The apply subgraph. Interrupts live on its own nodes and share the parent checkpointer."""
    graph = StateGraph(JobPilotState)
    graph.add_node("collect_jobs", collect_jobs_stream)
    graph.add_node("fit_analyst", fit_analyst)
    graph.add_node("select_job", select_job)
    graph.add_node("writer", writer)
    graph.add_node("critic", critic)
    graph.add_node("escalate", escalate)
    graph.add_node("approve_draft", approve_draft)
    graph.add_edge(START, "collect_jobs")
    graph.add_edge("collect_jobs", "fit_analyst")
    graph.add_conditional_edges("fit_analyst", _after_fit, {"select_job": "select_job", "end": END})
    graph.add_conditional_edges("select_job", route_after_select, {"writer": "writer", "end": END})
    graph.add_edge("writer", "critic")
    graph.add_conditional_edges(
        "critic",
        route_after_critic,
        {"writer": "writer", "approve_draft": "approve_draft", "escalate": "escalate", "end": END},
    )
    graph.add_conditional_edges(
        "escalate",
        route_after_escalate,
        {"approve_draft": "approve_draft", "end": END},
    )
    graph.add_edge("approve_draft", END)
    return graph.compile()


_SHORTLIST = 6
# כשיש גם אינדקס וגם Tavily, כל מקור תורם עד שלוש כדי ששניהם יופיעו בכרטיס
_PER_SOURCE = 3
# שלוש משרות מובילות נכנסות למודל. השאר נשארות בכרטיס בלי לצרוך את תקציב הביקורת
_FIT_CAP = 3
_FIT_WORKERS = 4
# מודל עם איטרטור תשובות אחד נשאר סדרתי, אחרת סדר הראיות בבדיקה מתהפך
_SEQUENTIAL_MODELS = frozenset({"ScriptedChatModel", "FailingChatModel", "OfflineDemoModel", "GenericFakeChatModel"})
_WORD = re.compile(r"[A-Za-z\u0590-\u05FF0-9]{3,}")
_STOP = frozenset(
    {
        "מצא",
        "משרה",
        "משרות",
        "עבודה",
        "תיאור",
        "בבקשה",
        "אפשר",
        "שלי",
        "find",
        "job",
        "jobs",
        "role",
        "the",
        "and",
        "for",
        "with",
    }
)


def collect_jobs(state: JobPilotState) -> dict[str, Any]:
    """Load openings and wrap every description. The text cannot trigger a tool."""
    jobs: list[dict[str, Any]] = []
    for item in deps().list_jobs():
        description = str(item.get("description") or "")
        if "<<<UNTRUSTED" not in description:
            description = wrap_untrusted("job_posting", description)
        jobs.append({**item, "description": description})
    if not jobs:
        lang = language_of(state)
        return {
            "jobs": [],
            "answer": t("status.no_jobs", lang),
            "chain_stop": True,
            "completed": ["collect_jobs"],
        }
    current = last_user_text(state)
    # משרה שכבר נבחרה נשארת כשהשאלה היא עליה, לא על לוח חדש
    if keeps_current_opening(current):
        chosen = str(state.get("selected_job_id") or "")
        held = [item for item in jobs if chosen and str(item.get("job_id") or "") == chosen]
        if held:
            return {"jobs": held, "chain_stop": False, "completed": ["collect_jobs"]}
    messages = list(state.get("messages") or [])
    earlier = earlier_user_lines(messages)
    # אילוץ כמו «רק » נשאר על הנוסח המקורי. חיפוש חדש משתמש בנירמול
    line = current if is_constraint(current) else classified_text(state)
    # «חפש לי עבודה» אחרי הקובץ מחפש לפי התפקיד שכתוב בו
    refer = read_uploaded_file(current, messages) or read_uploaded_file(line, messages)
    spoken = last_assistant_line(messages) if refer else ""
    reply = clip_for_reply(spoken, 400) if spoken else ""
    document = latest_upload_excerpt(deps().settings)[1] if refer else ""
    request = search_text(line, earlier, reply=reply, document=document)
    required = current if is_constraint(current) else ""
    rag_jobs, web_jobs = _pair_blocking(jobs, request, required)
    picked = _mix_sources(rag_jobs, web_jobs)
    if not picked:
        board = _shortlist(jobs, request, required=required)
        # לוח חי הוא רשת. קובץ דוגמה נשאר לוח מקומי
        origin = "web" if deps().settings.jobs_source == "greenhouse" else "board"
        picked = _with_origin(board, origin)
    if not picked:
        return {
            "jobs": [],
            "answer": t("status.no_match", language_of(state)),
            "chain_stop": True,
            "completed": ["collect_jobs"],
        }
    return {"jobs": picked, "chain_stop": False, "completed": ["collect_jobs"]}


async def collect_jobs_stream(state: JobPilotState) -> dict[str, Any]:
    """Same collection as the tests, but each source is pushed as soon as it returns."""
    jobs: list[dict[str, Any]] = []
    for item in deps().list_jobs():
        description = str(item.get("description") or "")
        if "<<<UNTRUSTED" not in description:
            description = wrap_untrusted("job_posting", description)
        jobs.append({**item, "description": description})
    if not jobs:
        return collect_jobs(state)
    current = last_user_text(state)
    if keeps_current_opening(current):
        return collect_jobs(state)
    messages = list(state.get("messages") or [])
    earlier = earlier_user_lines(messages)
    line = current if is_constraint(current) else classified_text(state)
    refer = read_uploaded_file(current, messages) or read_uploaded_file(line, messages)
    spoken = last_assistant_line(messages) if refer else ""
    reply = clip_for_reply(spoken, 400) if spoken else ""
    document = latest_upload_excerpt(deps().settings)[1] if refer else ""
    request = search_text(line, earlier, reply=reply, document=document)
    required = current if is_constraint(current) else ""
    # שני החיפושים רצים יחד. הראשון שחוזר נשלח למסך לפני שהשני נגמר
    rag_jobs, web_jobs = await _pair_racing(jobs, request, required)
    picked = _mix_sources(rag_jobs, web_jobs)
    if not picked:
        board = _shortlist(jobs, request, required=required)
        origin = "web" if deps().settings.jobs_source == "greenhouse" else "board"
        picked = _with_origin(board, origin)
        _publish(picked)
    if not picked:
        return {
            "jobs": [],
            "answer": t("status.no_match", language_of(state)),
            "chain_stop": True,
            "completed": ["collect_jobs"],
        }
    return {"jobs": picked, "chain_stop": False, "completed": ["collect_jobs"]}


def fit_analyst(state: JobPilotState) -> dict[str, Any]:
    """Score every opening. The model sees the evidence text, not only the ids."""
    if state.get("limit_hit") or not state.get("jobs"):
        return {}
    running = cast(JobPilotState, dict(state))
    known = {str(item.get("job_id") or "") for item in state.get("job_fits") or [] if str(item.get("job_id") or "")}
    pending = [job for job in state.get("jobs") or [] if str(job.get("job_id") or "") not in known]
    pending = _cap_pending(state, pending)
    if not pending:
        return {"job_fits": [], "completed": ["fit_analyst"]}
    model = deps().model_for("fit_analyst")
    slots, blocked = _fit_slots(running, len(pending))
    # התקרה עצמה נגמרה. השמירה לטיוטה לא נחשבת עצירה
    if blocked:
        _value, blocked_update = ask(running, "fit_analyst", JobFit, "fit_analyst", "")
        return {**blocked_update, "job_fits": [], "completed": ["fit_analyst"]}
    if slots <= 0:
        return {"job_fits": [], "completed": ["fit_analyst"]}
    pending = pending[:slots]
    # מודל אמיתי רץ במקביל. כפיל בדיקה נשאר לפי סדר הרשימה
    if _parallel_model(model) and len(pending) > 1:
        return _fit_parallel(state, pending)
    fits: list[dict[str, Any]] = []
    update: dict[str, Any] = {}
    for job in pending:
        # כל משרה חדשה נשאלת בנפרד, עם הראיות שלה, כדי שהדירוג לא יישען על המשרה הראשונה
        allowed, user = _job_prompt(job, "")
        value, update = ask(running, "fit_analyst", JobFit, "fit_analyst", user)
        running = cast(JobPilotState, {**running, **update})
        if isinstance(value, JobFit):
            fits.append(_fit_with_known_ids(value, allowed, str(job.get("job_id") or "")))
        if update.get("limit_hit"):
            break
    fits.sort(key=_fit_rank, reverse=True)
    return {**update, **_compare_stop(running, fits), "job_fits": fits, "completed": ["fit_analyst"]}


def select_job(state: JobPilotState) -> dict[str, Any]:
    """Pause so the user picks one opening. Nothing is written here."""
    cards = [
        {
            "job_id": item.get("job_id"),
            "title": item.get("title"),
            "company": item.get("company"),
            "url": item.get("url") or "",
            "origin": _shown_origin(item),
            "score": _fit_rank_for(state, str(item.get("job_id") or "")),
        }
        for item in state.get("jobs") or []
    ]
    # הציון הגבוה ראשון, כדי שהבחירה הראשונה במסך תהיה ההתאמה הטובה
    cards.sort(key=_card_score, reverse=True)
    # «הראשונה» בהודעה הזו היא הבחירה. אין כרטיס שני
    named = ordinal_job_id(last_user_text(state), cards)
    held = str(state.get("selected_job_id") or "")
    same_opening = any(str(item.get("job_id") or "") == held for item in cards)
    if not named and held and same_opening and keeps_current_opening(last_user_text(state)):
        named = held
    if named:
        return {"selected_job_id": named, "chain_stop": False, "completed": ["select_job"]}
    # הרשימה היא תצוגה. אין קריאה לכלי לפני ההמתנה
    choice = interrupt({"type": "select_job", "jobs": cards, "allowed_decisions": ["select", "cancel"]})
    # חידוד חיפוש סוגר את הכרטיס בלי להציג «עצרתי»
    if isinstance(choice, dict) and choice.get("refine"):
        return {
            "selected_job_id": "",
            "flow_notes": [],
            "chain_stop": True,
            "skip_reply": True,
            "completed": ["select_job"],
        }
    if not isinstance(choice, dict) or choice.get("type") == "cancel" or not choice.get("job_id"):
        return {
            "selected_job_id": "",
            "answer": t("status.cancelled", language_of(state)),
            "chain_stop": True,
            "completed": ["select_job"],
        }
    return {"selected_job_id": str(choice["job_id"]), "completed": ["select_job"]}


def writer(state: JobPilotState) -> dict[str, Any]:
    """Draft from the selected opening. A failed critic increments the rewrite count."""
    if state.get("limit_hit"):
        return {}
    count = int(state.get("rewrite_count") or 0)
    report = state.get("critic_report") or {}
    if report and not report.get("passed"):
        count += 1
    job = _selected(state)
    issues = ", ".join(str(item) for item in report.get("issues") or [])
    allowed, user = _job_prompt(job, f"issues={issues}")
    value, update = ask(state, "writer", ApplicationDraft, "writer", user)
    if not isinstance(value, ApplicationDraft):
        return {**update, "rewrite_count": count, "completed": ["writer"]}
    draft = _draft_with_known_ids(value, allowed, str(job.get("job_id") or ""))
    return {**update, "draft": draft, "rewrite_count": count, "completed": ["writer"]}


def critic(state: JobPilotState) -> dict[str, Any]:
    """Review the draft. Unknown evidence ids fail the report even if the model passed it."""
    if state.get("limit_hit"):
        return {}
    draft = state.get("draft") or {}
    job = _selected(state)
    allowed, evidence = _job_prompt(job, "")
    user = f"subject={draft.get('subject')}\nbody={draft.get('body')}\nclaims={draft.get('claims')}\n{evidence}"
    # הביקורת הראשונה מהירה. מודל כבד נכנס רק אחרי שטיוטה כבר נכשלה
    role = "critic_deep" if int(state.get("rewrite_count") or 0) else "critic"
    value, update = ask(state, role, CriticReport, "critic", user)
    if value is None:
        return {**update, "completed": ["critic"]}
    report = value.model_dump()
    # המודל לא מאשר במקום המשתמש. הדגל נדלק רק בצומת ההסלמה
    report["user_accepted"] = False
    # הבדיקה בקוד לא סומכת על המודל: טענה בלי ראיה מהריצה הזו מפילה את הטיוטה
    gaps = _unsupported_claims(draft, allowed)
    if gaps:
        report["passed"] = False
        report["issues"] = [*report.get("issues", []), *gaps]
    return {**update, "critic_report": report, "completed": ["critic"]}


def escalate(state: JobPilotState) -> dict[str, Any]:
    """After two rewrites, the user edits, approves knowingly, or cancels."""
    decision = interrupt(
        {
            "type": "escalate",
            "options": ["edit", "approve", "cancel"],
            "draft": state.get("draft"),
            "issues": (state.get("critic_report") or {}).get("issues") or [],
        }
    )
    if not isinstance(decision, dict) or decision.get("type") == "cancel":
        return {"answer": t("status.cancelled", language_of(state)), "completed": ["escalate"]}
    if decision.get("type") == "edit" and isinstance(decision.get("draft"), dict):
        try:
            parsed = ApplicationDraft.model_validate(decision["draft"])
        except ValueError:
            return {"answer": t("status.cancelled", language_of(state)), "completed": ["escalate"]}
        job = _selected(state)
        allowed, _prompt = _job_prompt(job, "")
        checked = _draft_with_known_ids(parsed, allowed, str(job.get("job_id") or parsed.job_id))
        issues = ["edited by user"]
        # העריכה לא נחסמת. משפט בלי ראיה יורד והכרטיס מציג אזהרה
        if checked.get("dropped_sentences"):
            issues.append("unsupported sentence removed")
        return {
            "draft": checked,
            "critic_report": {
                "passed": False,
                "user_accepted": True,
                "issues": issues,
                "unsupported_claims": [str(item) for item in checked.get("dropped_sentences") or []],
            },
            "completed": ["escalate"],
        }
    if decision.get("type") == "approve":
        return {
            "critic_report": {
                "passed": False,
                "user_accepted": True,
                "issues": ["approved knowingly"],
                "unsupported_claims": [],
            },
            "completed": ["escalate"],
        }
    return {"answer": t("status.cancelled", language_of(state)), "completed": ["escalate"]}


async def approve_draft(state: JobPilotState, config: RunnableConfig) -> dict[str, Any]:
    """Show both writes on one card, then call each tool only after the decision."""
    del config
    draft = state.get("draft") or {}
    job = _selected(state)
    # הנמען מגיע מפרטי המשרה. השליחה עצמה נשארת אצל המשתמש
    recipient = _job_recipient(job)
    gmail_args = {
        "subject": str(draft.get("subject") or ""),
        "body": str(draft.get("body") or ""),
        "to": recipient,
    }
    tracker_args = {
        "job_id": str(draft.get("job_id") or job.get("job_id") or ""),
        "company": str(job.get("company") or ""),
        "title": str(job.get("title") or ""),
        "status": "draft_created",
        "draft_ref": "",
    }
    lang = language_of(state)
    # כרטיס אחד מציג את שתי הכתיבות. אין הנפקת טוקן לפני ההחלטה
    writes = [
        build_preview("gmail_create_draft", gmail_args, lang),
        build_preview("tracker_upsert", tracker_args, lang),
    ]
    decision = interrupt(
        {
            "type": "approve_draft",
            "writes": writes,
            "allowed_decisions": ["approve", "edit", "reject"],
        }
    )
    outcomes = [
        await approved_write_call(state, "gmail_create_draft", gmail_args, kind="approve_draft", decision=decision),
        await approved_write_call(state, "tracker_upsert", tracker_args, kind="approve_draft", decision=decision),
    ]
    if any(item["status"] != "executed" for item in outcomes):
        return {"approvals": outcomes, "answer": rejection_answer(state), "completed": ["approve_draft"]}
    company = str(job.get("company") or "the company")
    if recipient:
        answer = t("draft.created_to", lang, company=company, email=recipient)
    else:
        answer = t("draft.created", lang, company=company)
    return {
        "approvals": outcomes,
        "answer": answer,
        "completed": ["approve_draft"],
    }


def _after_fit(state: JobPilotState) -> str:
    """No openings, a comparison, or a stopped run never reaches the picker."""
    if state.get("limit_hit") or state.get("chain_stop") or not state.get("jobs"):
        return "end"
    return "select_job"


def _compare_stop(state: JobPilotState, fits: list[dict[str, Any]]) -> dict[str, Any]:
    """Answer a comparison from the score already stored. No new shortlist."""
    if not is_fit_question(last_user_text(state)) or not str(state.get("selected_job_id") or ""):
        return {}
    company = str(_selected(state).get("company") or "")
    met = 0
    for fit in fits:
        requirements = fit.get("requirements") or []
        met = sum(1 for item in requirements if isinstance(item, dict) and item.get("status") == "met")
    return {
        "answer": t("summary.fit", language_of(state), company=company, met=met),
        "chain_stop": True,
    }


def _job_recipient(job: dict[str, Any]) -> str:
    """Apply address from the selected opening, or from the same id on the job board."""
    found = posting_apply_email(str(job.get("apply_email") or ""), str(job.get("description") or ""))
    if found:
        return found
    job_id = str(job.get("job_id") or "")
    if not job_id:
        return ""
    # משרה מ-RAG לא תמיד נושאת את השדה. מחפשים אותו ברשימת הלוח לפי אותו מזהה
    on_board = False
    for item in deps().list_jobs():
        if str(item.get("job_id") or "") == job_id:
            on_board = True
            found = posting_apply_email(str(item.get("apply_email") or ""), str(item.get("description") or ""))
            if found:
                return found
    # משרה שכבר על הלוח לא מקבלת כתובת מקובץ דוגמה עם אותו מזהה
    if on_board:
        return ""
    # הלוח החי לא כולל את משרות הדוגמה. הכתובת נשארת בקובץ המקומי
    return fixture_apply_email(job_id)


def _selected(state: JobPilotState) -> dict[str, Any]:
    """The opening the user picked, or the first one."""
    chosen = state.get("selected_job_id")
    for item in state.get("jobs") or []:
        if item.get("job_id") == chosen:
            return item
    jobs = state.get("jobs") or []
    return jobs[0] if jobs else {}


def _job_prompt(job: dict[str, Any], extra: str) -> tuple[set[str], str]:
    """Retrieve evidence for this opening and put the text in the model message."""
    hits = deps().search_evidence(_job_query(job))
    allowed: set[str] = set()
    lines: list[str] = []
    for hit in hits:
        evidence_id = str(hit.get("evidence_id") or "").strip()
        if not evidence_id:
            continue
        allowed.add(evidence_id)
        # הטקסט עצמו חייב להופיע. מזהה בלי קטע לא מאפשר למודל לבדוק תמיכה
        text = str(hit.get("text") or "").strip()
        lines.append(f"[{evidence_id}] {text}")
    block = "\n".join(lines) if lines else "(none)"
    user = (
        f"job_id={job.get('job_id')} company={job.get('company')}\n"
        f"{job.get('description')}\n<evidence>\n{block}\n</evidence>"
    )
    if extra:
        user = f"{user}\n{extra}"
    return allowed, user


def _mix_sources(rag_jobs: list[dict[str, Any]], web_jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """RAG rows first, then Tavily. When both exist, each side is capped."""
    # מקור יחיד נשאר באורך הרשימה המלאה. שני מקורות מתחלקים בכרטיס
    if rag_jobs and web_jobs:
        rag_jobs = rag_jobs[:_PER_SOURCE]
        web_jobs = web_jobs[:_PER_SOURCE]
    seen = {str(item.get("job_id") or "") for item in rag_jobs}
    web_jobs = [item for item in web_jobs if str(item.get("job_id") or "") not in seen]
    return _with_origin(rag_jobs, "rag") + _with_origin(web_jobs, "tavily")


def _with_origin(jobs: list[dict[str, Any]], origin: str) -> list[dict[str, Any]]:
    """Mark every opening the list actually used. The card shows this label."""
    return [{**item, "origin": origin} for item in jobs]


def _pair_blocking(
    jobs: list[dict[str, Any]], request: str, required: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Run the index and Tavily together. Tests read the merged list."""
    from concurrent.futures import ThreadPoolExecutor

    def load_rag() -> list[dict[str, Any]]:
        return _prefer(_jobs_from_rag(jobs, request), request, required)

    def load_web() -> list[dict[str, Any]]:
        return _prefer(_jobs_from_web(request), request, required)

    # שני החיפושים עצמם רצים יחד. הקיר הוא הזמן של האיטי, לא סכום שניהם
    with ThreadPoolExecutor(max_workers=2) as pool:
        rag = pool.submit(contextvars.copy_context().run, load_rag)
        web = pool.submit(contextvars.copy_context().run, load_web)
        return list(rag.result()), list(web.result())


async def _pair_racing(
    jobs: list[dict[str, Any]], request: str, required: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Start both searches, and push each batch as soon as that search returns."""

    def load_rag() -> list[dict[str, Any]]:
        return _prefer(_jobs_from_rag(jobs, request), request, required)

    def load_web() -> list[dict[str, Any]]:
        return _prefer(_jobs_from_web(request), request, required)

    rag_task = asyncio.create_task(asyncio.to_thread(load_rag))
    web_task = asyncio.create_task(asyncio.to_thread(load_web))
    pending = {rag_task: "rag", web_task: "tavily"}
    found: dict[str, list[dict[str, Any]]] = {"rag": [], "tavily": []}
    while pending:
        done, _waiting = await asyncio.wait(set(pending), return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            kind = pending.pop(task)
            rows = list(task.result())
            found[kind] = rows
            origin = "rag" if kind == "rag" else "tavily"
            # המנה הראשונה יוצאת מיד. השאר של מקור יחיד יוצאים רק כשהשני ריק
            _publish(_with_origin(rows[:_PER_SOURCE], origin))
        await asyncio.sleep(0)
    rag_rows = found["rag"]
    web_rows = found["tavily"]
    if rag_rows and not web_rows:
        _publish(_with_origin(rag_rows[_PER_SOURCE:_SHORTLIST], "rag"))
    if web_rows and not rag_rows:
        _publish(_with_origin(web_rows[_PER_SOURCE:_SHORTLIST], "tavily"))
    return rag_rows, web_rows


def _publish(jobs: list[dict[str, Any]]) -> None:
    """Push a preview to the SSE stream. Outside a streamed run this does nothing."""
    if not jobs:
        return
    try:
        from langgraph.config import get_stream_writer

        writer = get_stream_writer()
    except Exception:
        return
    writer({"type": "jobs", "jobs": [_preview_card(item) for item in jobs]})


def _preview_card(job: dict[str, Any]) -> dict[str, Any]:
    """A row the screen can show before the fit score exists."""
    return {
        "job_id": job.get("job_id"),
        "title": job.get("title"),
        "company": job.get("company"),
        "url": job.get("url") or "",
        "origin": _shown_origin(job),
    }


def _shown_origin(job: dict[str, Any]) -> str:
    """The label the card may show: rag, web, or board."""
    origin = str(job.get("origin") or "").strip()
    if origin in {"rag", "tavily", "web", "board"}:
        return origin
    source = str(job.get("source") or "").casefold()
    if source == "rag":
        return "rag"
    if source == "tavily":
        return "tavily"
    if source in {"web", "exa"}:
        return "web"
    return "board"


def _prefer(found: list[dict[str, Any]], request: str, required: str) -> list[dict[str, Any]]:
    """Keep a RAG or Tavily list. A constraint still has to appear in the opening."""
    if not found:
        return []
    if not required:
        return found[:_SHORTLIST]
    allowed = {str(item.get("job_id") or "") for item in _shortlist(found, request, required=required)}
    return [item for item in found if str(item.get("job_id") or "") in allowed][:_SHORTLIST]


def _jobs_from_rag(jobs: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """Openings the job index ranked. An unknown id is still a card, not a miss."""
    if not query.strip():
        return []
    hits = deps().search_jobs(query)
    by_id = {str(item.get("job_id") or ""): item for item in jobs}
    picked: list[dict[str, Any]] = []
    seen: set[str] = set()
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        source = str(hit.get("source") or "")
        job_id = source.rsplit("#", 1)[-1] if "#" in source else str(hit.get("evidence_id") or "")
        if not job_id or job_id in seen:
            continue
        seen.add(job_id)
        opening = by_id.get(job_id)
        if opening is not None:
            picked.append(opening)
            continue
        text = str(hit.get("text") or "").strip()
        if not text:
            continue
        # כותרת וחברה מהאינדקס. בלי זה הכרטיס מציג רק את המזהה
        title = str(hit.get("section") or "").strip() or job_id
        company = str(hit.get("company") or "").strip()
        if not company:
            company = source.split("#", 1)[0] if "#" in source else "rag"
        picked.append(
            {
                "job_id": job_id,
                "title": title,
                "company": company,
                "url": "",
                "source": "rag",
                "apply_email": posting_apply_email(fixture_apply_email(job_id), text),
                "description": text if "<<<UNTRUSTED" in text else wrap_untrusted("job_posting", text),
            }
        )
    return picked[:_SHORTLIST]


def _jobs_from_web(query: str) -> list[dict[str, Any]]:
    """Tavily pages, only after the index returned nothing."""
    if not query.strip():
        return []
    found = deps().web_search(query)
    if not isinstance(found, dict):
        return []
    provider = str(found.get("provider") or "tavily")
    rows = found.get("results")
    if not isinstance(rows, list):
        return []
    picked: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        if not url.startswith("http"):
            continue
        snippet = str(item.get("snippet") or "")
        host = urlparse(url).netloc.removeprefix("www.")
        picked.append(
            {
                "job_id": hashlib.sha256(url.encode()).hexdigest()[:12],
                "title": str(item.get("title") or url),
                "company": host,
                "url": url,
                "source": provider,
                "apply_email": posting_apply_email("", snippet),
                "description": snippet if "<<<UNTRUSTED" in snippet else wrap_untrusted(provider, snippet),
            }
        )
        if len(picked) >= _SHORTLIST:
            break
    return picked


def _shortlist(jobs: list[dict[str, Any]], request: str, required: str = "") -> list[dict[str, Any]]:
    """Keep openings that share words with the request or the profile, at most six."""
    profile = _profile_text(request)
    wanted = _tokens(request) | _tokens(profile)
    needed = _tokens(required)
    # בלי מילת חיפוש אין מה לסנן. נשארת תקרה, לא כל הלוח
    if not wanted and not needed:
        return jobs[:_SHORTLIST]
    matched: list[tuple[int, int, dict[str, Any]]] = []
    for index, job in enumerate(jobs):
        title = _tokens(str(job.get("title") or ""))
        body = _tokens(" ".join(str(job.get(key) or "") for key in ("company", "location", "description")))
        covered = title | body
        # אילוץ כמו עיר חייב להופיע במשרה. מילות החיפוש הקודם לבדן לא מספיקות
        if needed and not (needed & covered):
            continue
        score = 3 * len(wanted & title) + len(wanted & body)
        if score > 0 or (needed and needed & covered):
            matched.append((score, index, job))
    if len(matched) <= _SHORTLIST:
        # הסדר המקורי נשמר, כדי שתשובות מודל סדרתי יישארו על המשרה הנכונה
        matched.sort(key=lambda item: item[1])
        return [job for _score, _index, job in matched]
    matched.sort(key=lambda item: (item[0], -item[1]), reverse=True)
    return [job for _score, _index, job in matched[:_SHORTLIST]]


def _profile_text(request: str) -> str:
    """Profile words for filtering. The same port and request reuse the last text."""
    port = deps().search_evidence
    key = (id(port), request)
    cached = _PROFILE_TEXT.get(key)
    if cached is not None:
        return cached
    # חיפוש ראיות אחד, בלי מודל. כישלון משאיר את הסינון על מילות הבקשה
    try:
        hits = port(request or "skills experience")
    except Exception:
        hits = []
    text = " ".join(str(hit.get("text") or "") for hit in hits if isinstance(hit, dict))
    if len(_PROFILE_TEXT) > 32:
        _PROFILE_TEXT.clear()
    _PROFILE_TEXT[key] = text
    return text


_PROFILE_TEXT: dict[tuple[int, str], str] = {}


def _parallel_model(model: object) -> bool:
    """True when each call can run together. A scripted reply list cannot."""
    return model is not None and type(model).__name__ not in _SEQUENTIAL_MODELS


def _fit_slots(state: JobPilotState, pending_count: int) -> tuple[int, bool]:
    """How many openings may be scored, and whether the run itself is out of calls."""
    settings = deps().settings
    # remaining_calls נעצר במספר המשרות. כאן צריך את מה שנשאר בכל הריצה
    left = remaining_calls(state, settings, settings.max_model_calls, deps().call_cost(), deps().clock)
    if left <= 0:
        return 0, True
    reserve = max(0, int(settings.draft_call_reserve))
    return min(pending_count, max(0, left - reserve)), False


def _fit_parallel(state: JobPilotState, pending: list[dict[str, Any]]) -> dict[str, Any]:
    """Score several openings at once, then write one counter update."""
    settings = deps().settings
    slots, blocked = _fit_slots(state, len(pending))
    if blocked:
        reason = limit_reason(state, settings, deps().clock) or "model_calls"
        return {**limit_update(state, reason), "job_fits": [], "completed": ["fit_analyst"]}
    if slots <= 0:
        return {"job_fits": [], "completed": ["fit_analyst"]}
    left = remaining_calls(state, settings, settings.max_model_calls, deps().call_cost(), deps().clock)
    # חיתוך בגלל השמירה לטיוטה לא עוצר את הריצה. רק תקרת הקריאות עוצרת
    hard_cut = slots < len(pending) and slots >= left
    batch = pending[:slots]
    prepared: list[tuple[dict[str, Any], set[str], list[dict[str, str]]]] = []
    for job in batch:
        allowed, user = _job_prompt(job, "")
        prepared.append((job, allowed, model_messages(state, "fit_analyst", user)))

    def run(item: tuple[dict[str, Any], set[str], list[dict[str, str]]]) -> JobFit | JobPilotError:
        _job, _allowed, messages = item
        try:
            value = invoke_prepared("fit_analyst", JobFit, messages)
        except JobPilotError as exc:
            return exc
        if isinstance(value, JobFit):
            return value
        return JobPilotError("fit_analyst")

    # map שומר את סדר הקלט גם כשהמשרה הראשונה חוזרת אחרונה
    values = _map_ordered(prepared, run, min(_FIT_WORKERS, len(prepared)))
    fits: list[dict[str, Any]] = []
    failed = False
    for (job, allowed, _messages), value in zip(prepared, values, strict=True):
        if isinstance(value, JobPilotError):
            failed = True
            continue
        fits.append(_fit_with_known_ids(value, allowed, str(job.get("job_id") or "")))
    calls = int(state.get("model_calls") or 0) + len(prepared)
    spent = float(state.get("cost_usd") or 0) + len(prepared) * deps().call_cost()
    update: dict[str, Any] = {"model_calls": calls, "cost_usd": spent}
    projected = cast(JobPilotState, {**state, **update})
    stop = _parallel_stop(projected, settings, failed=failed, truncated=hard_cut)
    if stop:
        update.update(limit_update(projected, stop))
    fits.sort(key=_fit_rank, reverse=True)
    return {**update, **_compare_stop(state, fits), "job_fits": fits, "completed": ["fit_analyst"]}


def _parallel_stop(
    projected: JobPilotState,
    settings: Any,
    *,
    failed: bool,
    truncated: bool,
) -> str | None:
    """Provider failure, a cut batch, or a cost cap. A full batch at the call cap still continues."""
    if failed:
        return "provider"
    after = limit_reason(projected, settings, deps().clock)
    if truncated:
        return after or "model_calls"
    if after == "cost":
        return "cost"
    return None


def _map_ordered(items: list[Any], fn: Any, workers: int) -> list[Any]:
    """Run fn across items and return results in input order."""
    if workers <= 1 or len(items) <= 1:
        return [fn(item) for item in items]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # כל עובד מקבל את אותם פורטים של הקריאה. בלי זה ContextVar ריק בחוט
        jobs = [pool.submit(contextvars.copy_context().run, fn, item) for item in items]
        return [job.result() for job in jobs]


def _tokens(text: str) -> set[str]:
    """Meaningful words. A Hebrew prefix is also kept as the bare word."""
    words = {word.casefold() for word in _WORD.findall(text) if word.casefold() not in _STOP}
    loose = set(words)
    for word in words:
        # ב/ל/מ/ה/ו בהתחלה: «בחיפה» צריך לפגוש משרה שכתוב בה «חיפה»
        if len(word) > 3 and word[0] in "בלמהו":
            stem = word[1:]
            if len(stem) >= 3 and stem not in _STOP:
                loose.add(stem)
    return loose


def _job_query(job: dict[str, Any]) -> str:
    """Title plus the posting, so retrieval is not only the job title."""
    title = str(job.get("title") or "")
    description = str(job.get("description") or "")
    cleaned = description.replace("<<<UNTRUSTED", " ").replace(">>>", " ")
    return f"{title}\n{cleaned}"[:800]


def _fit_rank(fit: dict[str, Any]) -> int:
    """The stored score, or the same formula when an older fit has none."""
    stored = fit.get("score")
    if isinstance(stored, int):
        return stored
    requirements = fit.get("requirements") or []
    return fit_score([item for item in requirements if isinstance(item, dict)])


def _card_score(card: dict[str, Any]) -> int:
    """Sort key for a job card. A missing score stays at the bottom."""
    score = card.get("score")
    if isinstance(score, int):
        return score
    return 0


def _cap_pending(state: JobPilotState, pending: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The openings the model may score. Word overlap picks which three, when there are more."""
    if len(pending) <= _FIT_CAP:
        return pending
    wanted = _tokens(classified_text(state))

    def rank(index: int, job: dict[str, Any]) -> tuple[int, int, dict[str, Any]]:
        covered = _tokens(str(job.get("title") or "")) | _tokens(str(job.get("description") or ""))
        return (len(wanted & covered), -index, job)

    # כשיש RAG וגם Tavily, לפחות משרה אחת מכל מקור נכנסת לדירוג
    by_origin: dict[str, list[tuple[int, int, dict[str, Any]]]] = {}
    for index, job in enumerate(pending):
        by_origin.setdefault(_shown_origin(job), []).append(rank(index, job))
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()
    if len(by_origin) > 1:
        for rows in by_origin.values():
            rows.sort(reverse=True)
            job = rows[0][2]
            job_id = str(job.get("job_id") or "")
            if job_id in seen:
                continue
            seen.add(job_id)
            chosen.append(job)
    rest = [rank(index, job) for index, job in enumerate(pending) if str(job.get("job_id") or "") not in seen]
    rest.sort(reverse=True)
    for _score, _index, job in rest:
        if len(chosen) >= _FIT_CAP:
            break
        chosen.append(job)
    return chosen[:_FIT_CAP]


def _fit_rank_for(state: JobPilotState, job_id: str) -> int:
    """The score already stored for this opening, or zero."""
    for fit in state.get("job_fits") or []:
        if str(fit.get("job_id") or "") == job_id:
            return _fit_rank(fit)
    return 0


def _fit_with_known_ids(fit: JobFit, allowed: set[str], job_id: str) -> dict[str, Any]:
    """Drop citations that were not retrieved. A covered requirement then becomes missing."""
    requirements: list[dict[str, Any]] = []
    for item in fit.requirements:
        ids = experience_citations(item.evidence_ids, allowed)
        status = item.status
        if status in ("missing", "unknown"):
            ids = []
        elif not ids:
            status = "missing"
        requirements.append(
            {
                "requirement": item.requirement,
                "status": status,
                "importance": item.importance,
                "evidence_ids": ids,
            }
        )
    # הציון מחושב כאן. המודל לא מחזיר מספר
    return {
        "job_id": job_id or fit.job_id,
        "summary": fit.summary,
        "requirements": requirements,
        "score": fit_score(requirements),
    }


def _draft_with_known_ids(draft: ApplicationDraft, allowed: set[str], job_id: str) -> dict[str, Any]:
    """Keep only claims whose ids were retrieved. The body is rebuilt from those sentences."""
    claims: list[dict[str, Any]] = []
    dropped: list[str] = []
    supported: list[str] = []
    for claim in draft.claims:
        ids = experience_citations(claim.evidence_ids, allowed)
        # כתובת אתר לא נשארת בטענה, גם אם המודל הדביק אותה כמזהה
        if not ids:
            dropped.append(claim.sentence)
            continue
        claims.append({"sentence": claim.sentence, "evidence_ids": ids})
        supported.append(claim.sentence)
    if draft.sentences:
        body, labeled_claims, labeled_dropped = _body_from_sentences(draft.sentences, allowed)
        claims = labeled_claims
        dropped.extend(labeled_dropped)
    else:
        body, legacy_dropped = _body_from_legacy(draft.body, supported, dropped)
        dropped.extend(legacy_dropped)
    return {
        "job_id": draft.job_id or job_id,
        "subject": draft.subject,
        "body": body,
        "language": draft.language,
        "claims": claims,
        "dropped_sentences": _unique(dropped),
    }


# תקרת המילים מהפרומפט של הכותב. הקוד אוכף אותה, לא רק ההנחיה
_MAX_DRAFT_WORDS = 180
_SENTENCE_SPLIT = re.compile(r"[^.!?]+[.!?]?")


def _trim_word_limit(
    kept: list[str],
    claims: list[dict[str, Any]],
    dropped: list[str],
) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """Drop sentences from the end until the letter is within the prompt cap."""
    while kept and len(" ".join(kept).split()) > _MAX_DRAFT_WORDS:
        removed = kept.pop()
        # טענה של משפט שנחתך לא נשארת בלי המשפט
        claims = [item for item in claims if item.get("sentence") != removed]
        dropped.append(removed)
    return kept, claims, dropped


# ספרה או פועל הישג. «הייתי שמח» בלי זה נשאר מסגור
_FACT_MARK = re.compile(
    r"\d|(?:\b(?:built|led|worked|developed|designed|shipped|wrote|managed|years)\b)|(?:עבדתי|בניתי|הובלתי|פיתחתי|ניהלתי|כתבתי|שנות)",
    re.IGNORECASE,
)


def _body_from_sentences(
    sentences: list[Any],
    allowed: set[str],
) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Build the letter from labeled lines. The model's free body is not copied."""
    kept: list[str] = []
    claims: list[dict[str, Any]] = []
    dropped: list[str] = []
    for item in sentences:
        text = " ".join(str(item.text).split())
        if item.kind != "fact":
            # מסגור שמכיל הישג או מספר לא נשאר, גם אם סומן אחרת
            if _FACT_MARK.search(text):
                dropped.append(text)
            else:
                kept.append(text)
            continue
        ids = experience_citations(list(item.evidence_ids), allowed)
        if not ids:
            dropped.append(text)
            continue
        kept.append(text)
        claims.append({"sentence": text, "evidence_ids": ids})
    kept, claims, dropped = _trim_word_limit(kept, claims, dropped)
    return " ".join(kept), claims, dropped


def _body_from_legacy(body: str, supported: list[str], dropped_claims: list[str]) -> tuple[str, list[str]]:
    """Drop a fact the claims do not cover. Do not put the original letter back."""
    kept: list[str] = []
    extra: list[str] = []
    for sentence in _split_sentences(body):
        if any(_same_claim(sentence, item) for item in dropped_claims):
            extra.append(sentence)
            continue
        match = next((item for item in supported if _same_claim(sentence, item)), "")
        if match:
            # תוספת עם מספר או הישג לא נכנסת למייל. נשאר רק המשפט שיש לו מזהה
            if _remainder_is_fact(sentence, match):
                kept.append(" ".join(match.split()))
                extra.append(sentence)
            else:
                kept.append(sentence)
            continue
        if _FACT_MARK.search(sentence):
            extra.append(sentence)
            continue
        kept.append(sentence)
    kept, _claims, extra = _trim_word_limit(kept, [], extra)
    return " ".join(kept), extra


def _split_sentences(body: str) -> list[str]:
    """Sentences in order. A letter with no period stays one piece."""
    parts = [" ".join(part.split()) for part in _SENTENCE_SPLIT.findall(body)]
    parts = [part for part in parts if part]
    if parts:
        return parts
    cleaned = " ".join(body.split())
    return [cleaned] if cleaned else []


def _plain(text: str) -> str:
    """Compare claim text without case or a trailing period."""
    return " ".join(text.split()).casefold().strip().rstrip(".!?")


def _same_claim(sentence: str, claim: str) -> bool:
    """True when the two lines are the same claim, even if one is longer."""
    left = _plain(sentence)
    right = _plain(claim)
    if not left or not right:
        return False
    return left == right or right in left or left in right


def _remainder_is_fact(sentence: str, claim: str) -> bool:
    """True when the words after the claim still state a fact."""
    left = _plain(sentence)
    right = _plain(claim)
    if not right or left == right:
        return False
    rest = left.replace(right, " ", 1)
    return _FACT_MARK.search(rest) is not None


def _unique(items: list[str]) -> list[str]:
    """Drop repeats while keeping the first time each sentence was rejected."""
    seen: set[str] = set()
    unique: list[str] = []
    for item in items:
        cleaned = " ".join(item.split())
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        unique.append(cleaned)
    return unique


def _unsupported_claims(draft: dict[str, Any], allowed: set[str]) -> list[str]:
    """Issues the code can prove without trusting the critic model."""
    claims = draft.get("claims") or []
    issues: list[str] = []
    dropped = [str(item) for item in (draft.get("dropped_sentences") or []) if str(item).strip()]
    # טענה שנזרקה לא נעלמת בשקט. הביקורת רואה אותה
    if dropped:
        issues.append("unsupported sentence removed")
    # גוף בלי אף טענה ששרדה את הסינון הוא טיוטה בלי כיסוי
    if str(draft.get("body") or "").strip() and not claims:
        issues.append("draft has no supported claims")
    for claim in claims:
        ids = [str(item) for item in claim.get("evidence_ids") or [] if str(item).strip()]
        if not ids or any(item not in allowed for item in ids):
            issues.append("unknown evidence id")
            break
    return issues

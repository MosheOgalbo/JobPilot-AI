"""Apply: collect jobs, score fit, let the user pick, then draft, critic, and approval."""

from __future__ import annotations

import re
from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from app.graph.nodes.approval import approved_write_call, build_preview, rejection_answer
from app.graph.nodes.common import ask, deps, language_of, last_user_text
from app.graph.routing import route_after_critic, route_after_escalate, route_after_select
from app.graph.scoring import fit_score
from app.graph.state import JobPilotState
from app.guardrails.evidence_validator import experience_citations
from app.guardrails.untrusted import wrap_untrusted
from app.i18n.catalog import t
from app.schemas.application_draft import ApplicationDraft
from app.schemas.critic_report import CriticReport
from app.schemas.job_fit import JobFit


def build_apply_flow() -> CompiledStateGraph[Any, Any, Any, Any]:
    """The apply subgraph. Interrupts live on its own nodes and share the parent checkpointer."""
    graph = StateGraph(JobPilotState)
    graph.add_node("collect_jobs", collect_jobs)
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
    # הרשימה המלאה כוללת מכרזים לא קשורים. משאירים קצרה לפי הבקשה והפרופיל
    return {"jobs": _shortlist(jobs, last_user_text(state)), "completed": ["collect_jobs"]}


def fit_analyst(state: JobPilotState) -> dict[str, Any]:
    """Score every opening. The model sees the evidence text, not only the ids."""
    if state.get("limit_hit") or not state.get("jobs"):
        return {}
    running = cast(JobPilotState, dict(state))
    fits: list[dict[str, Any]] = []
    update: dict[str, Any] = {}
    for job in state.get("jobs") or []:
        # כל משרה נשאלת בנפרד, עם הראיות שלה, כדי שהדירוג לא יישען על המשרה הראשונה
        allowed, user = _job_prompt(job, "")
        value, update = ask(running, "main", JobFit, "fit_analyst", user)
        running = cast(JobPilotState, {**running, **update})
        if isinstance(value, JobFit):
            fits.append(_fit_with_known_ids(value, allowed, str(job.get("job_id") or "")))
        if update.get("limit_hit"):
            break
    fits.sort(key=_fit_rank, reverse=True)
    return {**update, "job_fits": fits, "completed": ["fit_analyst"]}


def select_job(state: JobPilotState) -> dict[str, Any]:
    """Pause so the user picks one opening. Nothing is written here."""
    cards = [
        {
            "job_id": item.get("job_id"),
            "title": item.get("title"),
            "company": item.get("company"),
            "score": _fit_rank_for(state, str(item.get("job_id") or "")),
        }
        for item in state.get("jobs") or []
    ]
    # הציון הגבוה ראשון, כדי שהבחירה הראשונה במסך תהיה ההתאמה הטובה
    cards.sort(key=_card_score, reverse=True)
    # הרשימה היא תצוגה. אין קריאה לכלי לפני ההמתנה
    choice = interrupt({"type": "select_job", "jobs": cards, "allowed_decisions": ["select", "cancel"]})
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
    value, update = ask(state, "main", ApplicationDraft, "writer", user)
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
    value, update = ask(state, "light", CriticReport, "critic", user)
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
            edited = ApplicationDraft.model_validate(decision["draft"]).model_dump()
        except ValueError:
            return {"answer": t("status.cancelled", language_of(state)), "completed": ["escalate"]}
        return {
            "draft": edited,
            "critic_report": {
                "passed": False,
                "user_accepted": True,
                "issues": ["edited by user"],
                "unsupported_claims": [],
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
    gmail_args = {
        "subject": str(draft.get("subject") or ""),
        "body": str(draft.get("body") or ""),
        "to": "",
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
    return {
        "approvals": outcomes,
        "answer": t("draft.created", lang, company=company),
        "completed": ["approve_draft"],
    }


def _after_fit(state: JobPilotState) -> str:
    """No openings or a stopped run never reaches the picker."""
    if state.get("limit_hit") or not state.get("jobs"):
        return "end"
    return "select_job"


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


def _shortlist(jobs: list[dict[str, Any]], request: str) -> list[dict[str, Any]]:
    """Keep a handful of openings that share words with the request or the profile."""
    if len(jobs) <= _SHORTLIST:
        return jobs
    # חיפוש ראיות אחד, בלי מודל. כישלון משאיר את הדירוג על מילות הבקשה
    profile = ""
    try:
        hits = deps().search_evidence(request or "skills experience")
    except Exception:
        hits = []
    for hit in hits:
        profile = f"{profile} {hit.get('text') or ''}"
    wanted = _tokens(request) | _tokens(profile)
    ranked: list[tuple[int, int, dict[str, Any]]] = []
    for index, job in enumerate(jobs):
        title = _tokens(str(job.get("title") or ""))
        body = _tokens(str(job.get("description") or ""))
        score = 3 * len(wanted & title) + len(wanted & body)
        ranked.append((score, -index, job))
    ranked.sort(reverse=True)
    return [job for _score, _index, job in ranked[:_SHORTLIST]]


def _tokens(text: str) -> set[str]:
    """Meaningful words. Short words and search filler are dropped."""
    return {word.casefold() for word in _WORD.findall(text) if word.casefold() not in _STOP}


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
    """Keep only claims whose ids were retrieved in this run."""
    claims: list[dict[str, Any]] = []
    for claim in draft.claims:
        ids = experience_citations(claim.evidence_ids, allowed)
        # כתובת אתר לא נשארת בטענה, גם אם המודל הדביק אותה כמזהה
        if not ids:
            continue
        claims.append({"sentence": claim.sentence, "evidence_ids": ids})
    return {
        "job_id": draft.job_id or job_id,
        "subject": draft.subject,
        "body": draft.body,
        "language": draft.language,
        "claims": claims,
    }


def _unsupported_claims(draft: dict[str, Any], allowed: set[str]) -> list[str]:
    """Issues the code can prove without trusting the critic model."""
    claims = draft.get("claims") or []
    issues: list[str] = []
    # גוף בלי אף טענה ששרדה את הסינון הוא טיוטה בלי כיסוי
    if str(draft.get("body") or "").strip() and not claims:
        issues.append("draft has no supported claims")
    for claim in claims:
        ids = [str(item) for item in claim.get("evidence_ids") or [] if str(item).strip()]
        if not ids or any(item not in allowed for item in ids):
            issues.append("unknown evidence id")
            break
    return issues

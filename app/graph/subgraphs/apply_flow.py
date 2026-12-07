"""Apply: collect jobs, score fit, let the user pick, then draft, critic, and approval."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from app.graph.nodes.approval import approved_write_call, build_preview, rejection_answer
from app.graph.nodes.common import ask, deps, language_of
from app.graph.routing import route_after_critic, route_after_escalate, route_after_select
from app.graph.state import JobPilotState
from app.guardrails.evidence_validator import UnknownEvidenceError, require_retrieved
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
        return {"jobs": [], "answer": t("status.no_jobs", lang), "completed": ["collect_jobs"]}
    return {"jobs": jobs, "completed": ["collect_jobs"]}


def fit_analyst(state: JobPilotState) -> dict[str, Any]:
    """Score the first opening against evidence ids from this run."""
    if state.get("limit_hit") or not state.get("jobs"):
        return {}
    job = state["jobs"][0]
    hits = deps().search_evidence(str(job.get("title") or ""))
    allowed = {str(hit.get("evidence_id") or "") for hit in hits if hit.get("evidence_id")}
    user = f"job_id={job.get('job_id')}\n{job.get('description')}\nevidence_ids={sorted(allowed)}"
    value, update = ask(state, "main", JobFit, "fit_analyst", user)
    if not isinstance(value, JobFit):
        return {**update, "completed": ["fit_analyst"]}
    fit = _fit_with_known_ids(value, allowed)
    return {**update, "job_fits": [fit], "completed": ["fit_analyst"]}


def select_job(state: JobPilotState) -> dict[str, Any]:
    """Pause so the user picks one opening. Nothing is written here."""
    cards = [
        {"job_id": item.get("job_id"), "title": item.get("title"), "company": item.get("company")}
        for item in state.get("jobs") or []
    ]
    # הרשימה היא תצוגה. אין קריאה לכלי לפני ההמתנה
    choice = interrupt({"type": "select_job", "jobs": cards, "allowed_decisions": ["select", "cancel"]})
    if not isinstance(choice, dict) or choice.get("type") == "cancel" or not choice.get("job_id"):
        return {"selected_job_id": "", "answer": t("status.cancelled", language_of(state)), "completed": ["select_job"]}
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
    hits = deps().search_evidence(str(job.get("title") or ""))
    allowed = {str(hit.get("evidence_id") or "") for hit in hits if hit.get("evidence_id")}
    issues = ", ".join(str(item) for item in report.get("issues") or [])
    user = (
        f"job_id={job.get('job_id')} company={job.get('company')}\n"
        f"{job.get('description')}\nevidence_ids={sorted(allowed)}\nissues={issues}"
    )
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
    user = f"subject={draft.get('subject')}\nbody={draft.get('body')}\nclaims={draft.get('claims')}"
    value, update = ask(state, "light", CriticReport, "critic", user)
    if value is None:
        return {**update, "completed": ["critic"]}
    report = value.model_dump()
    if _unknown_claims(draft):
        report["passed"] = False
        report["issues"] = [*report.get("issues", []), "unknown evidence id"]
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
            "critic_report": {"passed": True, "issues": ["edited by user"], "unsupported_claims": []},
            "completed": ["escalate"],
        }
    if decision.get("type") == "approve":
        return {
            "critic_report": {"passed": True, "issues": ["approved knowingly"], "unsupported_claims": []},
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


def _fit_with_known_ids(fit: JobFit, allowed: set[str]) -> dict[str, Any]:
    """Drop citations that were not retrieved. A covered requirement then becomes missing."""
    requirements: list[dict[str, Any]] = []
    for item in fit.requirements:
        ids = [evidence_id for evidence_id in item.evidence_ids if evidence_id in allowed]
        status = item.status
        if status in ("met", "partial") and not ids:
            status = "missing"
        requirements.append({"requirement": item.requirement, "status": status, "evidence_ids": ids})
    return {"job_id": fit.job_id, "summary": fit.summary, "requirements": requirements}


def _draft_with_known_ids(draft: ApplicationDraft, allowed: set[str], job_id: str) -> dict[str, Any]:
    """Keep only claims whose ids were retrieved in this run."""
    claims: list[dict[str, Any]] = []
    for claim in draft.claims:
        try:
            require_retrieved(claim.evidence_ids, allowed)
        except UnknownEvidenceError:
            continue
        claims.append({"sentence": claim.sentence, "evidence_ids": claim.evidence_ids})
    return {
        "job_id": draft.job_id or job_id,
        "subject": draft.subject,
        "body": draft.body,
        "language": draft.language,
        "claims": claims,
    }


def _unknown_claims(draft: dict[str, Any]) -> bool:
    """True when a claim survived with an id that is not in its own list."""
    return any(not claim.get("evidence_ids") for claim in draft.get("claims") or [])

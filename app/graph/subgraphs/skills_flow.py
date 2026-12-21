"""Skill gaps from lemmas, then only links that answered a check."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.graph.nodes.common import ask, deps, language_of
from app.graph.state import JobPilotState
from app.i18n.catalog import t
from app.nlp.hebrew_nlp import analyze
from app.rag.lookup import evidence_first
from app.schemas.skill_gap_plan import SkillGap, SkillGapPlan, SkillResource


def build_skills_flow() -> CompiledStateGraph[Any, Any, Any, Any]:
    """One planner node. It reads fits that the parent already stored."""
    graph = StateGraph(JobPilotState)
    graph.add_node("skill_planner", skill_planner)
    graph.add_edge(START, "skill_planner")
    graph.add_edge("skill_planner", END)
    # צומת מקבילי קורא לתת-הגרף ישירות, ולכן הוא צריך checkpointer משלו
    return graph.compile(checkpointer=InMemorySaver())


def skill_planner(state: JobPilotState) -> dict[str, Any]:
    """Compare requirement lemmas with the evidence bank, then keep validated URLs."""
    if state.get("limit_hit"):
        return {}
    # הפער נמדד מול הבנק, לא מול משפט הצ'אט. «אני יודע Python» אינו פרופיל
    profile = analyze(_bank_text(), settings=deps().settings)
    known = {entity.lemma for entity in profile.entities}
    missing = _missing_lemmas(state, known)
    user = f"known_lemmas={sorted(known)}\nmissing_lemmas={missing}\nfits={state.get('job_fits') or []}"
    value, update = ask(state, "skills_planner", SkillGapPlan, "skill_planner", user)
    if value is None or not isinstance(value, SkillGapPlan):
        return {**update, "nlp_results": [profile.model_dump()], "completed": ["skill_planner"]}
    plan = _bank_then_web(value)
    if plan is None:
        return {
            **update,
            "nlp_results": [profile.model_dump()],
            "answer": t("status.covered_by_evidence", language_of(state)),
            "completed": ["skill_planner"],
        }
    if plan.est_hours <= 0:
        return {**update, "answer": t("status.needs_evidence", language_of(state)), "completed": ["skill_planner"]}
    lang = language_of(state)
    lines = [t("summary.gaps", lang, count=len(plan.gaps), hours=plan.est_hours)]
    resources = [resource for gap in plan.gaps for resource in gap.resources]
    if resources:
        lines.append(t("status.learning_only", lang))
    for resource in resources:
        # כותרת מהמודל או מהרשת. הכתובת עצמה מוצגת מתחתיה
        title = " ".join(resource.title.split()).replace("{", "(").replace("}", ")")
        if title and title != resource.url:
            lines.append(t("status.link_line", lang, title=title, url=resource.url))
        else:
            lines.append(resource.url)
    answer = "\n".join(lines)
    return {
        **update,
        "skill_plan": plan.model_dump(),
        "nlp_results": [profile.model_dump()],
        "answer": answer,
        "completed": ["skill_planner"],
    }


def _bank_text() -> str:
    """Profile chunks already in the bank. An empty bank is not the user's sentence."""
    try:
        hits = deps().search_evidence("skills experience")
    except Exception:
        return ""
    parts = [str(hit.get("text") or "").strip() for hit in hits if isinstance(hit, dict)]
    return "\n".join(part for part in parts if part)


def _missing_lemmas(state: JobPilotState, known: set[str]) -> list[str]:
    """Requirement text that the profile lemmas do not cover."""
    missing: list[str] = []
    for fit in state.get("job_fits") or []:
        for requirement in fit.get("requirements") or []:
            text = str(requirement.get("requirement") or "")
            result = analyze(text, settings=deps().settings)
            lemmas = {entity.lemma for entity in result.entities} or {text}
            if not lemmas & known and text and text not in missing:
                missing.append(text)
    return missing


def _bank_then_web(plan: SkillGapPlan) -> SkillGapPlan | None:
    """Drop a gap the bank already covers. Search the web only for the rest."""
    gaps: list[SkillGap] = []
    for gap in plan.gaps:
        looked = evidence_first(gap.skill, deps().search_evidence, deps().web_search)
        # הכיסוי כבר בבנק: אין פער ואין חיפוש נוסף
        if looked["origin"] == "evidence":
            continue
        web = looked["web"] if isinstance(looked["web"], dict) else {}
        raw_rows = web.get("results")
        rows: list[Any] = raw_rows if isinstance(raw_rows, list) else []
        from_web = [
            SkillResource(url=str(item.get("url")), title=str(item.get("title") or ""))
            for item in rows
            if isinstance(item, dict) and item.get("url")
        ]
        candidates = from_web or list(gap.resources)
        urls = [resource.url for resource in candidates]
        checked = deps().validate_links(urls)
        kept = set(checked.get("ok") or [])
        resources = [resource for resource in candidates if resource.url in kept]
        gaps.append(gap.model_copy(update={"resources": resources}))
    if not gaps:
        return None
    hours = sum(gap.est_hours for gap in gaps)
    return plan.model_copy(update={"gaps": gaps, "est_hours": hours})

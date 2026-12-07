"""Skill gaps from lemmas, then only links that answered a check."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.graph.nodes.common import ask, deps, language_of, last_user_text
from app.graph.state import JobPilotState
from app.i18n.catalog import t
from app.nlp.hebrew_nlp import analyze
from app.schemas.skill_gap_plan import SkillGapPlan


def build_skills_flow() -> CompiledStateGraph[Any, Any, Any, Any]:
    """One planner node. It reads fits that the parent already stored."""
    graph = StateGraph(JobPilotState)
    graph.add_node("skill_planner", skill_planner)
    graph.add_edge(START, "skill_planner")
    graph.add_edge("skill_planner", END)
    return graph.compile()


def skill_planner(state: JobPilotState) -> dict[str, Any]:
    """Compare requirement lemmas with the profile text, then keep validated URLs."""
    if state.get("limit_hit"):
        return {}
    profile = analyze(last_user_text(state), settings=deps().settings)
    known = {entity.lemma for entity in profile.entities}
    missing = _missing_lemmas(state, known)
    user = f"known_lemmas={sorted(known)}\nmissing_lemmas={missing}\nfits={state.get('job_fits') or []}"
    value, update = ask(state, "main", SkillGapPlan, "skill_planner", user)
    if value is None or not isinstance(value, SkillGapPlan):
        return {**update, "nlp_results": [profile.model_dump()], "completed": ["skill_planner"]}
    plan = _validated(value)
    if plan.est_hours <= 0:
        return {**update, "answer": t("status.needs_evidence", language_of(state)), "completed": ["skill_planner"]}
    lang = language_of(state)
    return {
        **update,
        "skill_plan": plan.model_dump(),
        "nlp_results": [profile.model_dump()],
        "answer": t("summary.gaps", lang, count=len(plan.gaps), hours=plan.est_hours),
        "completed": ["skill_planner"],
    }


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


def _validated(plan: SkillGapPlan) -> SkillGapPlan:
    """Drop resource URLs that did not answer. Hours stay above zero."""
    urls = [resource.url for gap in plan.gaps for resource in gap.resources]
    checked = deps().validate_links(urls)
    kept = set(checked.get("ok") or [])
    gaps = []
    for gap in plan.gaps:
        resources = [resource for resource in gap.resources if resource.url in kept]
        gaps.append(gap.model_copy(update={"resources": resources}))
    return plan.model_copy(update={"gaps": gaps})

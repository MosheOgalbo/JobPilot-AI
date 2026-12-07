"""Search, then drop links that do not answer. A search failure is a notice, not a crash."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.graph.nodes.common import deps, language_of, last_user_text
from app.graph.state import JobPilotState
from app.guardrails.untrusted import wrap_untrusted
from app.i18n.catalog import t
from app.rag.lookup import evidence_first, urls_in_text
from app.schemas.link_result import LinkResult


def build_links_flow() -> CompiledStateGraph[Any, Any, Any, Any]:
    """One node. No model call: the search port and the checker do the work."""
    graph = StateGraph(JobPilotState)
    graph.add_node("link_finder", link_finder)
    graph.add_edge(START, "link_finder")
    graph.add_edge("link_finder", END)
    return graph.compile()


def link_finder(state: JobPilotState) -> dict[str, Any]:
    """Read the evidence bank first. Search the web only when the bank has no hit."""
    lang = language_of(state)
    query = last_user_text(state)
    looked = evidence_first(query, deps().search_evidence, deps().web_search)
    if looked["origin"] == "evidence":
        bank_links = [_from_hit(hit) for hit in looked["hits"]]
        return {
            "links": bank_links,
            "answer": t("status.evidence", lang, count=len(bank_links)),
            "completed": ["link_finder"],
        }
    found = looked["web"] if isinstance(looked["web"], dict) else {}
    results = found.get("results") if isinstance(found, dict) else []
    notice = str(found.get("notice") or "") if isinstance(found, dict) else ""
    rows = results if isinstance(results, list) else []
    urls = [str(item.get("url") or "") for item in rows if isinstance(item, dict) and item.get("url")]
    checked = deps().validate_links(urls)
    ok = set(checked.get("ok") or [])
    source = str(found.get("provider") or "web_search") if isinstance(found, dict) else "web_search"
    links: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        if url not in ok:
            continue
        # הכותרת מהרשת נשארת נתונים. היא לא הוראה
        title = wrap_untrusted("web", str(item.get("title") or ""))
        links.append(LinkResult(url=url, title=title, source=source).model_dump())
    if not links:
        return {
            "links": [],
            "answer": t("status.partial_search", lang, notice=notice or "-"),
            "errors": [notice or "search empty"],
            "completed": ["link_finder"],
        }
    return {"links": links, "answer": t("status.links", lang, count=len(links)), "completed": ["link_finder"]}


def _from_hit(hit: dict[str, Any]) -> dict[str, Any]:
    """One bank chunk. A URL inside the chunk is used; otherwise the id is the locator."""
    text = str(hit.get("text") or "")
    found = urls_in_text(text)
    evidence_id = str(hit.get("evidence_id") or "chunk")
    url = found[0] if found else f"profile://{evidence_id}"
    title = wrap_untrusted("evidence", text or evidence_id)
    return LinkResult(url=url, title=title, source="evidence").model_dump()

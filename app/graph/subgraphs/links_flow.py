"""Search the evidence bank, then Tavily only when the bank has no link."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.graph.nodes.common import deps, language_of, last_user_text
from app.graph.state import JobPilotState
from app.i18n.catalog import Lang, t
from app.rag.lookup import urls_in_text
from app.schemas.link_result import LinkResult


def build_links_flow() -> CompiledStateGraph[Any, Any, Any, Any]:
    """One node. No model call: the search port and the checker do the work."""
    graph = StateGraph(JobPilotState)
    graph.add_node("link_finder", link_finder)
    graph.add_edge(START, "link_finder")
    graph.add_edge("link_finder", END)
    # צומת מקבילי קורא לתת-הגרף ישירות, ולכן הוא צריך checkpointer משלו
    return graph.compile(checkpointer=InMemorySaver())


def link_finder(state: JobPilotState) -> dict[str, Any]:
    """Use a URL already in the bank. Call the web only when the bank has none."""
    lang = language_of(state)
    query = last_user_text(state)
    rows = _bank_urls(deps().search_evidence(query))
    notice = ""
    # יש קישור בבנק: לא קוראים ל-Tavily
    if not rows:
        found = deps().web_search(query)
        notice = str(found.get("notice") or "") if isinstance(found, dict) else ""
        source = str(found.get("provider") or "web_search") if isinstance(found, dict) else "web_search"
        web_rows = found.get("results") if isinstance(found, dict) else []
        seen = {row["url"] for row in rows}
        if isinstance(web_rows, list):
            for item in web_rows:
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "")
                if not url.startswith("http") or url in seen:
                    continue
                seen.add(url)
                # הכותרת מוצגת למשתמש כפי שהגיעה. היא לא נשלחת למודל
                rows.append({"url": url, "title": str(item.get("title") or ""), "source": source})
    checked = deps().validate_links([row["url"] for row in rows])
    ok = set(checked.get("ok") or [])
    links = [
        LinkResult(url=row["url"], title=row["title"], source=row["source"]).model_dump()
        for row in rows
        if row["url"] in ok
    ]
    if not links:
        return {
            "links": [],
            "answer": t("status.partial_search", lang, notice=notice or "-"),
            "errors": [notice or "search empty"],
            "completed": ["link_finder"],
        }
    return {"links": links, "answer": _answer(lang, links), "completed": ["link_finder"]}


def _bank_urls(hits: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Http URLs written inside bank chunks. A chunk with no URL adds nothing."""
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        for url in urls_in_text(str(hit.get("text") or "")):
            if url in seen:
                continue
            seen.add(url)
            rows.append({"url": url, "title": "", "source": "evidence"})
    return rows


def _answer(lang: Lang, links: list[dict[str, Any]]) -> str:
    """The count, then each title and URL on their own lines."""
    lines = [t("status.links", lang, count=len(links))]
    for link in links:
        url = str(link.get("url") or "")
        title = " ".join(str(link.get("title") or "").split())
        # סוגריים רגילים, כדי שסוגריים מסולסלים בכותרת לא ישברו את התבנית
        safe = title.replace("{", "(").replace("}", ")")
        if safe and safe != url:
            lines.append(t("status.link_line", lang, title=safe, url=url))
        else:
            lines.append(url)
    return "\n".join(lines)

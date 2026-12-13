"""Web search. Exa is first, Tavily is the backup. A miss returns a notice."""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from typing import Any

from pydantic import SecretStr

from app.guardrails.untrusted import wrap_untrusted
from app.settings import Settings
from app.tools.faults import raise_if_planned

Fetch = Callable[[str, dict[str, object], dict[str, str], float], dict[str, Any]]


def web_search(
    query: str,
    settings: Settings,
    *,
    fetch: Fetch | None = None,
    providers: list[str] | None = None,
) -> dict[str, object]:
    """Search in ``SEARCH_PROVIDER_ORDER``. Skip a provider that has no key."""
    raise_if_planned("web_search")
    call = fetch or _post_json
    notices: list[str] = []
    names = providers if providers is not None else list(settings.search_provider_order)
    for name in names:
        key = _key(settings, name)
        if key is None:
            notices.append(f"{name} skipped: no key")
            continue
        try:
            payload = _query(name, query, key, settings.tool_timeout_seconds, call)
        except (OSError, TimeoutError, json.JSONDecodeError, ValueError):
            notices.append(f"{name} failed")
            continue
        results = _results(name, payload)
        if results:
            return {
                "query": query,
                "provider": name,
                "results": results,
                "notice": "; ".join(notices),
            }
        notices.append(f"{name} returned nothing")
    return {"query": query, "provider": "none", "results": [], "notice": "; ".join(notices)}


def _key(settings: Settings, name: str) -> str | None:
    """Return the provider key, or None when that provider cannot be called."""
    secret: SecretStr | None
    if name == "exa":
        secret = settings.exa_api_key
    elif name == "tavily":
        secret = settings.tavily_api_key
    else:
        return None
    if secret is None:
        return None
    value = secret.get_secret_value().strip()
    return value or None


def _query(name: str, query: str, key: str, timeout: float, fetch: Fetch) -> dict[str, Any]:
    """Call one provider. The key stays in the header or the body, never in a log."""
    if name == "exa":
        return fetch(
            "https://api.exa.ai/search",
            {"query": query, "numResults": 5, "contents": {"text": True}},
            {"x-api-key": key, "Content-Type": "application/json"},
            timeout,
        )
    if name == "tavily":
        return fetch(
            "https://api.tavily.com/search",
            {"query": query, "max_results": 5, "api_key": key},
            {"Content-Type": "application/json"},
            timeout,
        )
    raise ValueError(f"unknown search provider: {name}")


def _results(name: str, payload: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize hits. Page text is wrapped before a model can see it."""
    raw = payload.get("results")
    if not isinstance(raw, list):
        return []
    hits: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        snippet = str(item.get("text") or item.get("content") or "")
        hits.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": wrap_untrusted(name, snippet),
            }
        )
    return hits


def _post_json(url: str, body: dict[str, object], headers: dict[str, str], timeout: float) -> dict[str, Any]:
    """POST JSON and parse the object. The body is not logged."""
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        parsed = json.loads(response.read().decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("search response was not an object")
    return parsed

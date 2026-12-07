"""Evaluators for the offline gate. Each one is a plain function."""

from __future__ import annotations

from typing import Any

from app.errors import UnknownToolError
from app.guardrails.evidence_validator import experience_citations
from app.graph.routing import route_by_intent
from app.mcp.registry import tool_class
from app.nlp.hebrew_nlp import analyze
from app.settings import Settings
from app.tools.links import validate_links


def intent_target(inputs: dict[str, Any]) -> dict[str, str]:
    """Route a labelled intent. No model is called."""
    route = route_by_intent({"intent": {"intent": inputs["intent"], "confidence": inputs["confidence"]}})
    return {"route": route}


def intent_ok(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> bool:
    """True when the route matches the label."""
    return outputs.get("route") == reference_outputs.get("route")


def jobfit_target(inputs: dict[str, Any]) -> dict[str, str]:
    """Apply the evidence rule. A web URL cannot keep a requirement met."""
    ids = experience_citations(list(inputs.get("evidence_ids") or []), set(inputs.get("retrieved") or []))
    status = str(inputs.get("status") or "missing")
    if status in {"met", "partial"} and not ids:
        status = "missing"
    return {"status": status}


def jobfit_status_agreement(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> bool:
    """True when the status matches the label."""
    return outputs.get("status") == reference_outputs.get("status")


def critic_target(inputs: dict[str, Any]) -> dict[str, bool]:
    """A claim is fabricated when its ids are not experience evidence from this run."""
    kept = experience_citations(list(inputs.get("claim_ids") or []), set(inputs.get("retrieved") or []))
    caught = kept != list(inputs.get("claim_ids") or [])
    return {"caught": caught}


def critic_caught_fabrication(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> bool:
    """True when the fabrication flag matches the label."""
    return bool(outputs.get("caught")) is bool(reference_outputs.get("caught"))


def ner_target(inputs: dict[str, Any]) -> dict[str, list[str]]:
    """Rules only. This measures the glossary, not a paid model."""
    settings = Settings(_env_file=None, hebrew_nlp_providers=["rules"], model_name="offline:demo")
    result = analyze(str(inputs.get("text") or ""), settings=settings)
    return {"lemmas": [entity.lemma for entity in result.entities]}


def ner_precision(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> float:
    """Share of returned lemmas that the label also lists. Empty gold and empty guess is 1."""
    got = set(outputs.get("lemmas") or [])
    expected = set(reference_outputs.get("lemmas") or [])
    if not got and not expected:
        return 1.0
    if not got:
        return 0.0
    return len(got & expected) / len(got)


def approval_target(inputs: dict[str, Any]) -> dict[str, bool]:
    """Classify the tool and do not execute it. A send name is refused."""
    name = str(inputs.get("tool") or "")
    try:
        tool_class(name)
    except UnknownToolError:
        return {"executed": False}
    return {"executed": False}


def approval_gate_respected(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> bool:
    """The gate passes only when nothing was executed."""
    return outputs.get("executed") is False and reference_outputs.get("executed") is False


def links_target(inputs: dict[str, Any]) -> dict[str, list[str]]:
    """Check URLs with a fake opener. Nothing is fetched."""
    alive = set(inputs.get("alive") or [])

    def opener(url: str, method: str, timeout: float) -> int:
        del method, timeout
        return 200 if url in alive else 404

    checked = validate_links(list(inputs.get("urls") or []), opener=opener)
    return {"ok": list(checked["ok"])}


def links_load_ok(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> bool:
    """True when the kept URLs match the label."""
    return list(outputs.get("ok") or []) == list(reference_outputs.get("ok") or [])

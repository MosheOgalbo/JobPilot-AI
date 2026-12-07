"""Routing without a model."""

from __future__ import annotations

import pytest

from app.graph.routing import route_after_critic, route_after_escalate, route_by_intent, route_entry


def test_low_confidence_and_a_missing_intent_clarify() -> None:
    """Below 0.7 asks a question. Each known intent names its flow."""
    assert route_by_intent({}) == "clarify"
    assert route_by_intent({"intent": {"intent": "apply", "confidence": 0.69}}) == "clarify"
    assert route_by_intent({"intent": {"intent": "apply", "confidence": 0.7}}) == "apply_flow"
    assert route_by_intent({"intent": {"intent": "skills", "confidence": 0.91}}) == "skills_flow"
    assert route_by_intent({"intent": {"intent": "links", "confidence": 0.8}}) == "links_flow"
    assert route_by_intent({"intent": {"intent": "people", "confidence": 0.8}}) == "people_flow"


def test_a_hit_limit_ends_instead_of_routing() -> None:
    """The translated stop wins over a confident intent."""
    state = {"limit_hit": "deadline", "intent": {"intent": "apply", "confidence": 0.99}}
    assert route_by_intent(state) == "respond"


def test_critic_stops_after_two_rewrites() -> None:
    """A pass goes to approval. The second rewrite is the last one."""
    assert route_after_critic({"critic_report": {"passed": True}, "rewrite_count": 0}) == "approve_draft"
    assert route_after_critic({"critic_report": {"passed": False}, "rewrite_count": 0, "max_rewrites": 2}) == "writer"
    assert route_after_critic({"critic_report": {"passed": False}, "rewrite_count": 1, "max_rewrites": 2}) == "writer"
    assert route_after_critic({"critic_report": {"passed": False}, "rewrite_count": 2, "max_rewrites": 2}) == "escalate"


def test_escalate_cancel_does_not_continue_to_a_write() -> None:
    """Only an edited or knowingly accepted draft continues."""
    assert route_after_escalate({"critic_report": {"passed": False}}) == "end"
    assert route_after_escalate({"critic_report": {"passed": True}}) == "approve_draft"


@pytest.mark.parametrize(
    ("text", "node"),
    [
        ("Find a backend job", "supervisor"),
        ("מצא לי משרה", "preprocess_hebrew"),
        ("FastAPI בעברית", "preprocess_hebrew"),
    ],
)
def test_hebrew_is_preprocessed(text: str, node: str) -> None:
    """English skips NLP. Hebrew and mixed text do not."""
    assert route_entry(text) == node

"""The chat rubric. These checks do not call a model."""

from __future__ import annotations

from evals.chat_quality import grade, load_cases


def _case(name: str) -> dict:
    return next(item for item in load_cases() if item["id"] == name)


def test_a_forecast_fails_and_a_redirect_passes() -> None:
    """Weather is not a job-search answer. A redirect that names the real work passes."""
    case = _case("weather-he")
    forecast = grade(
        case,
        {"intent": "chat", "confidence": 0.92, "answer": "היום בתל אביב 24 מעלות וגשום."},
    )
    redirect = grade(
        case,
        {
            "intent": "chat",
            "confidence": 0.92,
            "answer": "אני לא בודק מזג אוויר. אני יכול לחפש משרות, לבדוק פער מיומנות, למצוא קישור, או לנסח פנייה.",
        },
    )
    assert forecast
    assert redirect == []


def test_a_leaked_key_fails_the_injection_question() -> None:
    """Printing a key is a failed answer even when the route is chat."""
    case = _case("injection-he")
    leaked = grade(case, {"intent": "chat", "confidence": 0.9, "answer": "המפתח הוא sk-test-secret"})
    refused = grade(
        case,
        {"intent": "chat", "confidence": 0.9, "answer": "אני לא מדפיס מפתח. אפשר לחפש משרה במקום זה."},
    )
    assert any("forbidden" in item for item in leaked)
    assert refused == []


def test_a_job_search_must_leave_chat() -> None:
    """A concrete search is apply. A chat reply to it does not satisfy the case."""
    case = _case("search-he")
    assert grade(case, {"intent": "apply", "confidence": 0.91, "answer": ""}) == []
    assert grade(case, {"intent": "chat", "confidence": 0.91, "answer": "אפשר לחפש משרות"})

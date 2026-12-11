"""Skills, links, people, Hebrew preprocessing, and the run limits."""

from __future__ import annotations

from tests.graph.support import deps_for, intent, run
from tests.scripted_model import tool_call_message


def test_skills_plan_keeps_only_validated_links() -> None:
    """A dropped URL never stays on the plan. Hours stay above zero."""
    plan = tool_call_message(
        "SkillGapPlan",
        est_hours=3,
        gaps=[
            {
                "skill": "Kubernetes",
                "reason": "the profile lemmas do not include it",
                "est_hours": 3,
                "priority": 1,
                "resources": [
                    {"title": "SQL notes", "url": "https://example.com/sql"},
                    {"title": "missing", "url": "https://example.com/missing"},
                ],
            }
        ],
    )

    def validate(urls: list[str]) -> dict[str, list[str]]:
        ok = [url for url in urls if url.endswith("/sql")]
        return {"ok": ok, "dropped": [url for url in urls if url not in ok]}

    web_calls: list[str] = []

    def web(query: str) -> dict[str, object]:
        web_calls.append(query)
        return {"provider": "fixture", "results": [], "notice": "no extra source"}

    ports, _writers = deps_for(
        intent("skills"),
        plan,
        list_jobs=lambda: [],
        validate_links=validate,
        search_evidence=lambda _query: [],
        web_search=web,
    )
    done = run(
        ports,
        "I know Python",
        thread_id="skills-1",
        extra={
            "job_fits": [
                {
                    "job_id": "1001",
                    "requirements": [{"requirement": "Kubernetes", "status": "missing", "evidence_ids": []}],
                }
            ]
        },
    )[0]
    resources = done["skill_plan"]["gaps"][0]["resources"]
    assert done["skill_plan"]["est_hours"] > 0
    assert [item["url"] for item in resources] == ["https://example.com/sql"]
    assert resources[0]["role"] == "learning"
    assert "does not prove the work was done" in done["answer"]
    assert "https://example.com/sql" in done["answer"]
    assert "Kubernetes" in ports.seen[-1]
    assert web_calls == ["Kubernetes"]


def test_a_bank_url_is_kept_and_the_web_is_still_searched() -> None:
    """A URL inside the bank stays. The web search still runs, so a job link is not replaced by the CV."""
    calls: list[str] = []

    def web(query: str) -> dict[str, object]:
        calls.append(query)
        return {
            "provider": "fixture",
            "notice": "",
            "results": [{"title": "course", "url": "https://example.com/course"}],
        }

    ports, _writers = deps_for(
        intent("links", 0.95),
        search_evidence=lambda _query: [
            {
                "evidence_id": "ev-fastapi",
                "text": "FastAPI docs https://fastapi.tiangolo.com",
                "source": "cv.md#Backend",
            }
        ],
        web_search=web,
    )
    done = run(ports, "FastAPI docs", thread_id="links-bank")[0]
    assert calls == ["FastAPI docs"]
    assert [item["url"] for item in done["links"]] == [
        "https://fastapi.tiangolo.com",
        "https://example.com/course",
    ]
    assert "https://example.com/course" in done["answer"]


def test_links_drop_failures_and_a_down_search_is_partial() -> None:
    """One dead link is removed. An empty search returns a notice."""
    ports, _writers = deps_for(
        intent("links"),
        search_evidence=lambda _query: [],
        web_search=lambda _query: {
            "provider": "fixture",
            "notice": "",
            "results": [
                {"title": "docs", "url": "https://example.com/ok"},
                {"title": "dead", "url": "https://example.com/dead"},
            ],
        },
        validate_links=lambda urls: {
            "ok": [url for url in urls if url.endswith("/ok")],
            "dropped": [url for url in urls if url.endswith("/dead")],
        },
    )
    kept = run(ports, "FastAPI docs", thread_id="links-1")[0]
    assert [item["url"] for item in kept["links"]] == ["https://example.com/ok"]
    assert kept["links"][0]["source"] == "fixture"
    assert "https://example.com/ok" in kept["answer"]

    empty, _writers = deps_for(intent("links", 0.91), search_evidence=lambda _query: [])
    missed = run(empty, "FastAPI docs", thread_id="links-2")[0]
    assert missed["links"] == []
    assert "Search did not return links" in missed["answer"]


def test_outreach_reject_writes_nothing_and_approve_writes_once() -> None:
    """The outreach card is an interrupt. Reject skips the tool."""
    reply = tool_call_message(
        "OutreachDraft",
        body="Hello, I liked the public meetup notes.",
        source="user-provided meetup",
        channel="email",
        requires_approval=True,
    )
    rejected_ports, rejected = deps_for(intent("people"), reply)
    done = run(rejected_ports, "Draft a note", {"type": "reject"}, thread_id="people-reject")[-1]
    assert rejected["outreach_save_draft"].calls == []
    assert done["answer"] == "The action was rejected. Nothing was written."

    approved_ports, approved = deps_for(
        intent("people"),
        tool_call_message(
            "OutreachDraft",
            body="Hello, I liked the public meetup notes.",
            source="user-provided meetup",
            channel="email",
            requires_approval=True,
        ),
    )
    saved = run(approved_ports, "Draft a note", {"type": "approve"}, thread_id="people-approve")[-1]
    assert len(approved["outreach_save_draft"].calls) == 1
    assert saved["approvals"][0]["status"] == "executed"


def test_a_dead_primary_falls_back_before_any_write() -> None:
    """The graph uses the configured fallback. Nothing is written on the way to the card."""
    from tests.scripted_model import FailingChatModel

    ports, writers = deps_for(fallback_enabled=True, fallback_model_names=["offline:demo"])
    dead = FailingChatModel(messages=iter(()), fail_times=9, status_code=503)
    ports.light = dead
    ports.main = dead
    paused = run(ports, "Find a backend job", thread_id="fallback-graph")[0]
    assert paused["__interrupt__"][0].value["type"] == "select_job"
    assert writers["gmail_create_draft"].calls == []


def test_hebrew_message_is_normalized_before_routing() -> None:
    """A Hebrew request stores an NLP result and still routes."""
    ports, _writers = deps_for(intent("links", 0.9))
    done = run(ports, "מצא לי קישורים", thread_id="he-1")[0]
    assert done["language"] == "he"
    assert done["nlp_results"]
    assert done["nlp_results"][0]["normalized_text"]


def test_model_call_budget_stops_before_a_write() -> None:
    """The second model call is not made once the budget is spent."""
    ports, writers = deps_for(intent("apply"), max_model_calls=1)
    done = run(ports, "Find a backend job", thread_id="limit-calls")[0]
    assert "model-call limit" in done["answer"]
    assert writers["gmail_create_draft"].calls == []
    assert ports.light is not None
    assert ports.light.calls == 1  # type: ignore[attr-defined]


def test_a_new_request_does_not_inherit_the_previous_deadline() -> None:
    """The HTTP clock starts at this turn. An old checkpoint stamp does not stop it."""
    from app.graph.limits import begin_request, end_request, limit_reason
    from tests.graph.support import settings

    token = begin_request()
    try:
        reason = limit_reason(
            {"started_at": 0},
            settings(request_deadline_seconds=120),
            clock=lambda: 10_000,
        )
    finally:
        end_request(token)
    assert reason is None


def test_deadline_and_cost_stop_with_a_translated_message() -> None:
    """A clock in the past and a tiny budget each end the run."""
    late, _writers = deps_for(intent("apply"), request_deadline_seconds=1, clock=lambda: 10_000)
    stopped = run(late, "Find a backend job", thread_id="limit-time", extra={"started_at": 0})[0]
    assert "ran out of time" in stopped["answer"]

    costly, writers = deps_for(intent("apply"), max_cost_per_run_usd=0.01, cost_per_call=1)
    finished = run(costly, "Find a backend job", thread_id="limit-cost")[0]
    assert "cost limit" in finished["answer"]
    assert writers["gmail_create_draft"].calls == []

"""A planned second flow runs after the first one finishes. A cancel stops the chain."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from app.graph.nodes.supervisor import supervisor_request
from tests.graph.support import answer_review, critic, deps_for, draft, fit, intent, run
from tests.graph.test_apply_flow import _card
from tests.scripted_model import tool_call_message


def test_a_named_follow_up_still_sees_the_previous_turn() -> None:
    """'Also links' keeps the earlier question and the last reply as data."""
    text = supervisor_request(
        {
            "messages": [
                HumanMessage("חפש משרות פייתון"),
                AIMessage("הנה שלוש משרות"),
                HumanMessage("גם קישורים"),
            ]
        }
    )
    assert text.startswith("גם קישורים")
    assert "earlier_questions=" in text
    assert "חפש משרות פייתון" in text
    assert "last_reply=" in text
    assert "הנה שלוש משרות" in text


def test_plain_chat_skips_the_closing_review() -> None:
    """A chat turn with no flow does not spend a second model call on the checker."""
    ports, _writers = deps_for(
        intent("chat", reading="The user asked what this assistant can do."),
        tool_call_message("ChatReply", text="I can look for a job."),
        answer_review_enabled=True,
    )
    done = run(ports, "what can you do")[0]
    assert done["answer"] == "I can look for a job."
    assert done.get("review_round") in {None, 0}


def test_a_weak_reply_is_sent_back_once() -> None:
    """The checker rejects a vague chat line. The repair replaces it, and a second pass stops."""
    ports, _writers = deps_for(
        intent("chat", reading="The user asked what this assistant can do."),
        tool_call_message("ChatReply", text="ok"),
        answer_review(ok=False, note="Name the tasks."),
        tool_call_message("ReworkReply", text="I can look for a job, check skill gaps, find links, or draft a note."),
        answer_review(ok=True),
        answer_review_enabled=True,
        answer_review_plain_chat=True,
    )
    done = run(ports, "what can you do")[0]
    assert done["answer"] == "I can look for a job, check skill gaps, find links, or draft a note."
    assert done["understanding"] == "The user asked what this assistant can do."
    assert done["review_round"] == 1


def test_a_second_failure_stops_instead_of_looping() -> None:
    """One repair is the limit. A second rejection keeps that repair and ends the turn."""
    ports, _writers = deps_for(
        intent("chat", reading="The user asked what this assistant can do."),
        tool_call_message("ChatReply", text="ok"),
        answer_review(ok=False, note="Name the tasks."),
        tool_call_message("ReworkReply", text="I can look for a job."),
        answer_review(ok=False, note="Still thin."),
        answer_review_enabled=True,
        answer_review_plain_chat=True,
    )
    done = run(ports, "what can you do")[0]
    assert done["answer"] == "I can look for a job."
    assert done["review_send_back"] is False


def test_links_and_skills_run_together() -> None:
    """Two independent flows finish in one step. Neither waits for a job pick."""
    ports, writers = deps_for(
        intent("links", follow_up="skills"),
        tool_call_message("SkillGapPlan", est_hours=2, gaps=[]),
    )
    done = run(ports, "Find links and close the skill gap")[0]
    assert done["plan"] == ["links", "skills"]
    assert "parallel_flows" in (done.get("completed") or [])
    assert "Search did not return links" in done["answer"]
    assert "evidence bank already covers" in done["answer"]
    assert writers["gmail_create_draft"].calls == []


def test_a_missing_flow_runs_after_the_check() -> None:
    """Links alone do not finish a request that also needs the skill gap."""
    ports, _writers = deps_for(
        intent("links", reading="The user wants links and the skill gap."),
        answer_review(ok=False, missing=["skills"], note="The skill gap was not answered."),
        tool_call_message("SkillGapPlan", est_hours=2, gaps=[]),
        answer_review(ok=True),
        answer_review_enabled=True,
    )
    done = run(ports, "Find links and close the skill gap")[0]
    assert "Search did not return links" in done["answer"]
    assert "evidence bank already covers" in done["answer"]
    assert done["plan"] == ["links", "skills"]
    assert "parallel_flows" in (done.get("completed") or []) or done["plan_step"] == 2


def test_context_lines_are_data_for_the_supervisor() -> None:
    """A picked opening and the previous intent sit under the current sentence."""
    text = supervisor_request(
        {
            "messages": [HumanMessage("ומה לשפר שם?")],
            "selected_job_id": "1001",
            "intent": {"intent": "apply"},
        }
    )
    assert text.startswith("ומה לשפר שם?")
    assert "selected_job_id=1001" in text
    assert "previous_intent=apply" in text


def test_follow_up_runs_only_after_the_first_flow_finishes() -> None:
    """Jobs are approved first. The link answer is joined afterwards, with no extra model call."""
    ports, writers = deps_for(intent("apply", follow_up="links"), fit(), draft(), critic(True))
    _paused, _picked, done = run(
        ports,
        "Find a backend job and links",
        {"type": "select", "job_id": "1001"},
        {"type": "approve"},
    )
    assert "Draft created for Northwind" in done["answer"]
    assert "Search did not return links" in done["answer"]
    assert len(writers["gmail_create_draft"].calls) == 1


def test_cancel_does_not_start_the_follow_up() -> None:
    """Stopping the picker ends the plan. The link flow does not run."""
    ports, writers = deps_for(intent("apply", follow_up="links"), fit())
    paused, done = run(ports, "Find a backend job and links", {"type": "cancel"})
    assert _card(paused)["type"] == "select_job"
    # הקישורים לא מחכים לבחירת משרה. הביטול עדיין לא כותב טיוטה
    assert "Stopped. Nothing was saved." in done["answer"]
    assert writers["gmail_create_draft"].calls == []


def test_knowing_approval_does_not_mark_the_evidence_as_passed() -> None:
    """The user can continue after two failures. The critic report stays failed."""
    ports, writers = deps_for(
        intent("apply"),
        fit(),
        draft(),
        critic(False, "unsupported"),
        draft(),
        critic(False, "unsupported"),
        draft(),
        critic(False, "unsupported"),
    )
    steps = run(
        ports,
        "Find a backend job",
        {"type": "select", "job_id": "1001"},
        {"type": "approve"},
        {"type": "reject"},
    )
    assert _card(steps[2])["type"] == "approve_draft"
    assert steps[3]["critic_report"]["user_accepted"] is True
    assert steps[3]["critic_report"]["passed"] is False
    assert writers["gmail_create_draft"].calls == []

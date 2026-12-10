"""Schema validators. Unsupported claims and unknown enums are rejected."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import (
    ApplicationDraft,
    DraftClaim,
    Intent,
    JobFit,
    OutreachDraft,
    PendingWrite,
    RequirementFit,
    SkillGapPlan,
)


def test_met_without_evidence_is_rejected() -> None:
    """A covered requirement with no evidence id is invalid."""
    with pytest.raises(ValidationError, match="evidence_id"):
        RequirementFit(requirement="FastAPI", status="met")


def test_missing_without_evidence_is_valid() -> None:
    """A gap does not need a citation."""
    fit = RequirementFit(requirement="Kubernetes", status="missing")
    assert fit.evidence_ids == []
    job = JobFit(job_id="hp-1", requirements=[fit])
    assert job.requirements[0].status == "missing"


def test_unknown_drops_citations_and_is_not_missing() -> None:
    """Not enough information is unknown. A stray id does not become proof."""
    fit = RequirementFit(requirement="Kubernetes", status="unknown", evidence_ids=["ev-1"])
    assert fit.status == "unknown"
    assert fit.evidence_ids == []
    assert fit.importance == "required"


def test_partial_with_evidence_is_valid() -> None:
    """One real id is enough for a partial match."""
    fit = RequirementFit(requirement="Python", status="partial", evidence_ids=["ev-1"])
    assert fit.evidence_ids == ["ev-1"]


def test_claim_without_evidence_is_rejected() -> None:
    """A draft sentence cannot assert something with a blank citation."""
    with pytest.raises(ValidationError, match="evidence_id"):
        DraftClaim(sentence="I built the API.", evidence_ids=["  "])
    draft = ApplicationDraft(
        job_id="hp-1",
        subject="Application",
        body="Short letter.",
        language="en",
        claims=[DraftClaim(sentence="I built the API.", evidence_ids=["ev-1"])],
    )
    assert draft.claims[0].evidence_ids == ["ev-1"]


def test_a_web_page_is_not_experience() -> None:
    """A URL is dropped. A bank id from this run stays. A resource cannot pose as proof."""
    from app.guardrails.evidence_validator import experience_citations
    from app.schemas.skill_gap_plan import SkillResource

    kept = experience_citations(
        ["ev-1", "https://example.com/docs", "www.example.com"],
        {"ev-1", "https://example.com/docs"},
    )
    assert kept == ["ev-1"]
    resource = SkillResource(url="https://example.com/sql")
    assert resource.role == "learning"
    with pytest.raises(ValidationError):
        SkillResource(url="https://example.com/sql", role="experience")  # type: ignore[arg-type]


def test_skill_plan_rejects_zero_hours() -> None:
    """The plan and each gap need a positive hour estimate."""
    with pytest.raises(ValidationError):
        SkillGapPlan(est_hours=0, gaps=[])


def test_outreach_always_requires_approval_and_a_source() -> None:
    """Approval cannot be switched off, and a missing source is invalid."""
    draft = OutreachDraft(body="Hello", source="meetup")
    assert draft.requires_approval is True
    with pytest.raises(ValidationError):
        OutreachDraft(body="Hello", source="meetup", requires_approval=False)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        OutreachDraft(body="Hello", source="")


def test_unknown_enum_is_rejected() -> None:
    """Intent labels and write-tool names are closed sets."""
    with pytest.raises(ValidationError):
        Intent(intent="dance", confidence=0.9)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        PendingWrite(tool_name="gmail_send", summary="send it")  # type: ignore[arg-type]

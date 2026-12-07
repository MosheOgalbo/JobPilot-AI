"""Pydantic contracts for the graph, the NLP chain, and the API."""

from app.schemas.api import ChatRequest, ErrorBody
from app.schemas.application_draft import ApplicationDraft, DraftClaim
from app.schemas.approval import ApprovalDecision, DecisionRequest, PendingWrite
from app.schemas.critic_report import CriticReport
from app.schemas.hebrew_nlp import HebrewNlpResult, NlpEntity
from app.schemas.intent import Intent
from app.schemas.job_fit import JobFit, RequirementFit
from app.schemas.job_posting import JobPosting
from app.schemas.outreach_draft import OutreachDraft
from app.schemas.skill_gap_plan import SkillGap, SkillGapPlan

__all__ = [
    "ApplicationDraft",
    "ApprovalDecision",
    "ChatRequest",
    "CriticReport",
    "DecisionRequest",
    "DraftClaim",
    "ErrorBody",
    "HebrewNlpResult",
    "Intent",
    "JobFit",
    "JobPosting",
    "NlpEntity",
    "OutreachDraft",
    "PendingWrite",
    "RequirementFit",
    "SkillGap",
    "SkillGapPlan",
]

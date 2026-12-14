"""Pydantic contracts for the graph, the NLP chain, and the API."""

from app.schemas.api import ChatRequest, ErrorBody
from app.schemas.application_draft import ApplicationDraft, DraftClaim
from app.schemas.approval import ApprovalDecision, DecisionRequest, PendingWrite
from app.schemas.chat_reply import ChatReply
from app.schemas.critic_report import CriticReport
from app.schemas.hebrew_nlp import HebrewNlpResult, NlpEntity
from app.schemas.intent import Intent
from app.schemas.job_fit import JobFit, RequirementFit
from app.schemas.job_posting import JobPosting
from app.schemas.link_result import LinkResult
from app.schemas.outreach_draft import OutreachDraft
from app.schemas.skill_gap_plan import SkillGap, SkillGapPlan, SkillResource

__all__ = [
    "ApplicationDraft",
    "ApprovalDecision",
    "ChatReply",
    "ChatRequest",
    "CriticReport",
    "DecisionRequest",
    "DraftClaim",
    "ErrorBody",
    "HebrewNlpResult",
    "Intent",
    "JobFit",
    "JobPosting",
    "LinkResult",
    "NlpEntity",
    "OutreachDraft",
    "PendingWrite",
    "RequirementFit",
    "SkillGap",
    "SkillGapPlan",
    "SkillResource",
]

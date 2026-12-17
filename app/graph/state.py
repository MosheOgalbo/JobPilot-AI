"""Shared graph state. List fields that several nodes append use a reducer."""

from __future__ import annotations

import operator
from typing import Annotated, Any

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


class JobPilotState(TypedDict, total=False):
    """One conversation. A node returns only the keys it changes."""

    # היסטוריה. add_messages מצרף הודעות במקום לדרוס
    messages: Annotated[list[AnyMessage], add_messages]
    language: str
    intent: dict[str, Any] | None
    # role, location, או skill כשחסר פרט לפני מסלול. ריק אומר שאפשר להמשיך
    clarify_topic: str
    # עד שלושה מסלולים בתור הזה. plan_step הוא כמה מהם כבר הסתיימו
    plan: list[str]
    plan_step: int
    # משפט אחד: מה הבינו מהמשתמש בתור הזה
    understanding: str
    # כמה פעמים הבודק כבר החזיר את התשובה. התור הבא מתאפס
    review_round: int
    review_note: str
    review_send_back: bool
    review_pending: list[str]
    # תשובות מאומתות לפי סדר המסלולים. הרשימה מוחלפת, לא מתווספת ברדוסר
    flow_notes: list[str]
    # ביטול או מקור ריק עוצרים את המסלול הבא באותו תור
    chain_stop: bool
    # סגירת כרטיס כדי לחדד חיפוש. התור הזה לא מוסיף הודעה למשתמש
    skip_reply: bool
    profile_id: str
    # סיכום השיחה הזו. הצ'קפוינט שומר את ההודעות, והשדה הזה הוא התקציר למודל
    session_summary: str
    # עובדות שנשמרות בין שיחות. כל תור מחליף את הרשימה, לא מוסיף עליה
    user_memory: list[str]
    # רשימות שכמה צמתים כותבים. תת-גרף מוחזר עטוף כדי שלא יוכפלו
    jobs: Annotated[list[dict[str, Any]], operator.add]
    job_fits: Annotated[list[dict[str, Any]], operator.add]
    selected_job_id: str
    draft: dict[str, Any] | None
    critic_report: dict[str, Any] | None
    rewrite_count: int
    skill_plan: dict[str, Any] | None
    links: Annotated[list[dict[str, Any]], operator.add]
    outreach: dict[str, Any] | None
    nlp_results: Annotated[list[dict[str, Any]], operator.add]
    approvals: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[str], operator.add]
    run_id: str
    thread_id: str
    answer: str
    limit_hit: str
    completed: Annotated[list[str], operator.add]
    model_calls: int
    cost_usd: float
    started_at: float
    intent_threshold: float
    max_rewrites: int

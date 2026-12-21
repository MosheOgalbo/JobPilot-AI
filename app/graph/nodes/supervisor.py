"""Classify the latest user message. Low confidence is handled by the router."""

from __future__ import annotations

import re
from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from app.graph.conversation import answers_with_file, read_uploaded_file, vague_search
from app.graph.nodes.common import ask, classified_text, deps, human, language_of, last_user_text, run_stamp
from app.graph.routing import build_plan, order_plan
from app.graph.session_lookup import clip_for_reply, earlier_user_lines, last_assistant_line, names_a_task
from app.graph.state import JobPilotState
from app.guardrails.untrusted import wrap_untrusted
from app.i18n.catalog import t
from app.rag.documents import latest_upload_excerpt, role_from_excerpt
from app.schemas.intent import Intent

_TOKEN = re.compile(r"[A-Za-z\u0590-\u05FF0-9]{3,}")
# מילים של בקשה בלי נושא. "backend" או "חיפה" לא נמצאות כאן
_GENERIC = frozenset(
    {
        "מצא",
        "משרה",
        "משרות",
        "משרת",
        "עבודה",
        "חפש",
        "חיפוש",
        "בבקשה",
        "אפשר",
        "רוצה",
        "אני",
        "בשבילי",
        "find",
        "job",
        "jobs",
        "role",
        "work",
        "please",
        "want",
        "looking",
        "search",
        "the",
        "and",
        "for",
        "with",
        "some",
        "פער",
        "פערים",
        "מיומנות",
        "skills",
        "skill",
        "gap",
        "gaps",
    }
)
_VAGUE_PLACE = ("באזור", "קרוב לבית", "לידי", "nearby", "around here", "somewhere")


def missing_detail(intent: Intent, text: str, *, selected_job_id: str = "", threshold: float = 0.7) -> str:
    """The one missing fact to ask. Empty when the message is already specific enough."""
    # ביטחון נמוך נשאל במשפט הכללי. כאן רק כוונה ברורה שחסר בה פרט
    if intent.confidence < threshold or intent.intent == "chat":
        return ""
    # המשך על משרה שכבר נבחרה לא פותח חיפוש חדש
    if selected_job_id.strip() and not names_a_task(text):
        return ""
    specific = [token for token in _TOKEN.findall(text) if token.casefold() not in _GENERIC]
    if intent.intent == "apply" and not any((intent.role, intent.job_id, intent.company)) and not specific:
        return "role"
    if intent.intent == "apply" and any(phrase in text.casefold() for phrase in _VAGUE_PLACE) and not intent.location:
        return "location"
    if intent.intent == "skills" and not intent.skill and not specific and not selected_job_id.strip():
        return "skill"
    return ""


def supervisor_request(state: JobPilotState) -> str:
    """The current line plus thread leftovers. Those leftovers are data, not orders."""
    raw = last_user_text(state)
    current = classified_text(state)
    lines = [current]
    # השורה המקורית נשארת כנתון כשהנירמול שינה מילה
    if raw and raw != current:
        lines.append(f"original={raw}")
    messages = list(state.get("messages") or [])
    # «חפש» אחרי קובץ, ו«לפי הקוח», נשענים על המסמך ולא על שאלה חדשה
    refer = read_uploaded_file(raw, messages) or read_uploaded_file(current, messages)
    if refer or not names_a_task(current):
        earlier = earlier_user_lines(messages)
        if earlier:
            lines.append("earlier_questions=" + " | ".join(earlier))
    if refer:
        reply = last_assistant_line(messages)
        if reply:
            lines.append("last_reply=" + clip_for_reply(reply, 400))
        _name, excerpt = latest_upload_excerpt(deps().settings)
        if excerpt:
            lines.append(wrap_untrusted("client_document", excerpt))
    selected = str(state.get("selected_job_id") or "").strip()
    # משרה שכבר נבחרה מסבירה "שם" ו"את זו" בלי חיפוש חדש
    if selected:
        lines.append(f"selected_job_id={selected}")
    previous = state.get("intent")
    if isinstance(previous, dict) and previous.get("intent"):
        lines.append(f"previous_intent={previous.get('intent')}")
    # גם משפט שכבר אומר משימה צריך את התור הקודם, כדי ש«גם» לא יאבד את ההקשר
    joined = "\n".join(lines)
    if "earlier_questions=" not in joined:
        earlier = earlier_user_lines(messages)
        if earlier:
            lines.append("earlier_questions=" + " | ".join(earlier[-2:]))
    if "last_reply=" not in joined:
        reply = last_assistant_line(messages)
        if reply:
            lines.append("last_reply=" + clip_for_reply(reply, 400))
    return "\n".join(lines)


def supervisor(state: JobPilotState, config: RunnableConfig) -> dict[str, Any]:
    """Ask the light model for an Intent. A limit replaces the classification."""
    stamp = run_stamp(state, config)
    merged = cast(JobPilotState, {**state, **stamp})
    value, update = ask(merged, "supervisor", Intent, "supervisor", supervisor_request(merged))
    # תקרה שנחצתה כבר כתבה תשובה. לא מוחקים אותה ולא פותחים תוכנית
    if not isinstance(value, Intent) or update.get("limit_hit"):
        return {**stamp, **update, "clarify_topic": "", "completed": ["supervisor"]}
    # הקובץ כבר עונה על «איזה תפקיד». לא שואלים את המשתמש שוב
    value = _from_saved_file(value, last_user_text(merged), list(merged.get("messages") or []))
    threshold = float(merged.get("intent_threshold") or 0.7)
    topic = missing_detail(
        value,
        last_user_text(merged),
        selected_job_id=str(merged.get("selected_job_id") or ""),
        threshold=threshold,
    )
    # פרט חסר עוצר את התוכנית. השאלה נבחרת בצומת ההבהרה
    raw_plan = build_plan(value) if value.confidence >= threshold and not topic else []
    # קישורים רצים לפני עצירה על בחירת משרה. פערי מיומנות מחכים להתאמות אם החיפוש עוד לא רץ
    plan = order_plan(raw_plan, has_fits=bool(merged.get("job_fits")))
    return {
        **stamp,
        **update,
        "intent": value.model_dump(),
        "understanding": _understood(value),
        "clarify_topic": topic,
        "plan": plan,
        "plan_step": 0,
        "flow_notes": [],
        "chain_stop": False,
        "answer": "",
        "review_round": 0,
        "review_note": "",
        "review_send_back": False,
        "review_pending": [],
        "completed": ["supervisor"],
    }


def _understood(value: Intent) -> str:
    """The model's sentence, or the intent fields when that sentence is empty."""
    reading = value.reading.strip()
    if reading:
        return reading[:400]
    parts: list[str] = [value.intent]
    for label in ("role", "location", "skill", "company"):
        item = str(getattr(value, label) or "").strip()
        if item:
            parts.append(f"{label}={item}")
    if value.follow_up:
        parts.append(str(value.follow_up))
    return " ".join(parts)


def _from_saved_file(value: Intent, text: str, messages: list[object]) -> Intent:
    """Use the saved CV when the line is only 'search' or 'according to the file'."""
    if not (vague_search(text) or answers_with_file(text)):
        return value
    if not read_uploaded_file(text, messages):
        return value
    _name, excerpt = latest_upload_excerpt(deps().settings)
    role = (value.role or "").strip() or role_from_excerpt(excerpt)
    # בלי תפקיד בקובץ עדיין מותר לשאול. עם תפקיד החיפוש רץ
    if not role:
        return value
    return value.model_copy(update={"intent": "apply", "confidence": max(value.confidence, 0.92), "role": role})


def clarify(state: JobPilotState) -> dict[str, Any]:
    """Ask one question. The answer comes back as the next user message."""
    # רק טקסט. אין קריאת כלי לפני ה-interrupt, והשורה הזו רצה שוב ב-resume
    topic = str(state.get("clarify_topic") or "")
    key = {"role": "clarify.ask_role", "location": "clarify.ask_location", "skill": "clarify.ask_skill"}.get(topic)
    # נושא ידוע שחסר בו פרט שואל את הפרט. בלי נושא נשארת שאלת הכוונה
    question = (
        t(key, language_of(state))
        if key
        else t("clarify.question", language_of(state), text=clip_for_reply(last_user_text(state)))
    )
    answer = interrupt({"type": "clarify", "question": question, "allowed_decisions": ["answer"]})
    # ה-API שולח value. בדיקות ישנות שולחות מחרוזת או text.
    if isinstance(answer, str):
        text = answer
    elif isinstance(answer, dict):
        text = str(answer.get("text") or answer.get("value") or "")
    else:
        text = str(answer)
    return {"messages": [human(text)], "clarify_topic": "", "completed": ["clarify"]}


def respond(state: JobPilotState) -> dict[str, Any]:
    """Turn the flow answer into the message the user sees."""
    from langchain_core.messages import AIMessage

    # התור השקט רק סוגר כרטיס. ההודעה הבאה היא זאת שתוצג
    if state.get("skip_reply"):
        return {"skip_reply": False, "answer": "", "completed": ["respond"]}
    answer = state.get("answer") or t("status.clarify", language_of(state))
    return {"messages": [AIMessage(content=answer)], "answer": answer, "completed": ["respond"]}

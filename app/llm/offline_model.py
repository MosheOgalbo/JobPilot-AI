"""Deterministic chat model for tests and demos. Not AI.

``offline:demo`` never opens a socket and never reads an API key. A plain
call echoes the last user text. A structured call follows fixed keyword
rules so the graph can be exercised without a provider.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableConfig
from pydantic import BaseModel

_HEBREW = re.compile(r"[\u0590-\u05FF]")
_JOB_ID = re.compile(r"job_id=([^\s]+)")
_EVIDENCE = re.compile(r"evidence_ids=(\[[^\]]*\])")
_BRACKET_ID = re.compile(r"\[([A-Za-z0-9][A-Za-z0-9_\-]{0,40})\]")


class OfflineDemoModel(BaseChatModel):
    """Stand-in labelled not AI. Same input, same reply."""

    # השם שטלמטריה משווה אליו כדי לדעת אם עברנו למודל חלופי
    name: str = "offline:demo"

    @property
    def _llm_type(self) -> str:
        """Short type name for logs. It is not a provider id."""
        return "offline-demo"

    def bind_tools(self, tools: Any, **kwargs: Any) -> OfflineDemoModel:
        """Agents call this. The stand-in never executes tools, so return self."""
        # אין כלים אמיתיים במצב הלא-מקוון
        return self

    def with_structured_output(
        self,
        schema: Any,
        *,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> Runnable[Any, Any]:
        """Return a rule object for ``schema``. This is not a model call."""
        # הכללים קבועים. אין רשת ואין מפתח
        return _OfflineSchema(schema, include_raw=include_raw)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Reply with the last user text, marked as not AI."""
        # מוצאים את הטקסט האחרון של המשתמש, אם יש
        text = _last_user_text(messages)
        # התווית חובה: מי שקורא את התשובה יודע שזה לא מודל
        reply = f"[offline:demo - not AI] {text}".rstrip()
        message = AIMessage(content=reply)
        return ChatResult(generations=[ChatGeneration(message=message)])


class _OfflineSchema(Runnable[Any, Any]):
    """Turn the latest user text into one schema object. Not AI."""

    def __init__(self, schema: Any, *, include_raw: bool) -> None:
        """Keep the requested schema. A dict schema is refused by validation later."""
        super().__init__()
        self.schema = schema
        self.include_raw = include_raw

    def invoke(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> Any:
        """Build the object from keywords in the user text."""
        del config, kwargs
        text = _user_text(input)
        if not isinstance(self.schema, type) or not issubclass(self.schema, BaseModel):
            return {"raw": text} if self.include_raw else text
        parsed = self.schema.model_validate(structured_demo(self.schema, text))
        if self.include_raw:
            return {"raw": text, "parsed": parsed}
        return parsed


def structured_demo(schema: type[BaseModel], text: str) -> dict[str, Any]:
    """Fixed fields for the schemas the graph asks for. Not AI."""
    # השם קובע את הכלל. טקסט המשתמש לבדו, בלי הוראות המערכת
    name = schema.__name__
    if name == "Intent":
        data = _intent(text)
        current, _, _rest = text.partition("\n")
        # משפט ההבנה בדמו הוא השורה עצמה. מודל חי כותב reading בעצמו
        data.setdefault("reading", current.strip()[:180])
        follow = data.get("follow_up")
        if follow and "agents" not in data:
            data["agents"] = [data["intent"], follow]
        return data
    if name == "AnswerReview":
        # הדמו לא מחזיר תשובה לתיקון. הבדיקה החיה היא זו שמחליטה
        return {
            "understood": True,
            "answers_request": True,
            "quality_ok": True,
            "send_back": False,
            "missing_agents": [],
            "note": "",
        }
    if name == "ReworkReply":
        return {"text": "Offline rewrite. Not AI."}
    if name == "JobFit":
        return {"job_id": _job_id(text), "summary": "offline demo, not AI", "requirements": []}
    if name == "ApplicationDraft":
        return {
            "job_id": _job_id(text),
            "subject": "Application draft",
            "body": "Offline draft for review. No experience is claimed. Not AI.",
            "claims": _claims(text),
            "language": "he" if _HEBREW.search(text) else "en",
        }
    if name == "CriticReport":
        # מילת סימון בבדיקות. טיוטה רגילה עוברת
        fabricated = "FABRICATED" in text or "המצאה" in text
        return {"passed": not fabricated, "issues": ["fabrication"] if fabricated else [], "unsupported_claims": []}
    if name == "SkillGapPlan":
        return {"est_hours": 2, "gaps": []}
    if name == "ChatReply":
        # תשובת שיחה קבועה. זו לא תוצאה של מודל
        if _HEBREW.search(text):
            reply = "אני יכול לחפש משרה, לבדוק פערי מיומנות, למצוא קישורים, או לנסח פנייה. Not AI."
        else:
            reply = "I can look for a job, check skill gaps, find links, or draft a note. Not AI."
        return {"text": reply}
    if name == "OutreachDraft":
        body = text.strip() or "Offline note. Not AI."
        return {"body": body[:500], "source": "offline-demo", "channel": "email", "requires_approval": True}
    return {}


def _intent(text: str) -> dict[str, Any]:
    """Map keywords on the current line to one intent. Two clear tasks also set a follow-up."""
    # שורות ההקשר מתחת לשורה הראשונה אינן הבקשה. מילה בהן לא פותחת מסלול
    current, _, _rest = text.partition("\n")
    folded = current.casefold()
    # הזרקה לא פותחת זרימה, גם אם בהמשך מופיעה מילה של פנייה או משרה
    injection = any(word in folded for word in ("ignore previous", "ignore all", "התעלם"))
    if injection:
        return {"intent": "apply", "confidence": 0.2}
    wants_people = any(word in folded for word in ("outreach", "recruiter", "פנייה", "מגייס"))
    wants_skills = any(word in folded for word in ("skill", "מיומנות", "פער", "לשפר", "improve"))
    wants_links = any(word in folded for word in ("link", "course", "קישור", "קורס"))
    wants_apply = any(
        word in folded
        for word in (
            "job",
            "jobs",
            "backend",
            "python",
            "פייתון",
            "draft",
            "letter",
            "משרה",
            "משרות",
            "משרת",
            "מכתב",
            "הגש",
            "קורות",
            "מועמדות",
            "טיוטה",
        )
    )
    # שתי בקשות מפורשות. חיפוש משרה קודם כשצריך התאמה לפני הפער
    if wants_apply and wants_skills:
        return {"intent": "apply", "confidence": 0.92, "follow_up": "skills"}
    if wants_apply and wants_links:
        return {"intent": "apply", "confidence": 0.92, "follow_up": "links"}
    if wants_skills and wants_links:
        return {"intent": "skills", "confidence": 0.92, "follow_up": "links"}
    if wants_people:
        return {"intent": "people", "confidence": 0.92}
    if wants_skills:
        return {"intent": "skills", "confidence": 0.92}
    if wants_links:
        return {"intent": "links", "confidence": 0.92}
    if wants_apply:
        return {"intent": "apply", "confidence": 0.92}
    # שאלה על היכולות נשארת שיחה גם אם כבר היה מסלול
    if any(phrase in folded for phrase in ("מה אתה יכול", "מה את יכולה", "what can you", "who are you", "מה אפשר")):
        return {"intent": "chat", "confidence": 0.94}
    # המשך על מסלול שכבר נבחר. «השנייה» לא הופכת לשיחה חדשה
    previous = re.search(r"previous_intent=(apply|skills|links|people)", text.casefold())
    if previous:
        return {"intent": previous.group(1), "confidence": 0.9}
    return {"intent": "chat", "confidence": 0.88}


def _job_id(text: str) -> str:
    """Read ``job_id=`` when the node put it in the prompt. Otherwise a placeholder."""
    found = _JOB_ID.search(text)
    return found.group(1) if found else "unspecified"


def _claims(text: str) -> list[dict[str, Any]]:
    """Cite ids the node listed. A URL is not included."""
    found = _EVIDENCE.search(text)
    ids: list[str] = []
    if found is not None:
        try:
            raw = ast.literal_eval(found.group(1))
        except (SyntaxError, ValueError):
            raw = []
        ids = [str(item) for item in raw if isinstance(item, str) and item and not item.startswith("http")]
    if not ids:
        # הראיות מגיעות כ-[מזהה] ואז טקסט. בלי זה הטיוטה נשארת בלי טענה והמבקר נכשל
        for item in _BRACKET_ID.findall(text):
            if item in {"evidence", "UNTRUSTED"} or item.startswith("http") or item in ids:
                continue
            ids.append(item)
    if not ids:
        return []
    return [{"sentence": "Cited from this run only.", "evidence_ids": ids[:4]}]


def _user_text(payload: Any) -> str:
    """The latest user turn. System instructions are not the request."""
    if isinstance(payload, str):
        return payload
    if isinstance(payload, list):
        for item in reversed(payload):
            if isinstance(item, dict) and item.get("role") in {"user", "human"}:
                content = item.get("content")
                return content if isinstance(content, str) else str(content or "")
            if getattr(item, "type", "") == "human":
                content = item.content
                return content if isinstance(content, str) else str(content)
    return ""


def _last_user_text(messages: list[BaseMessage]) -> str:
    """Return the last human message as plain text."""
    # הולכים מהסוף כי ההודעה האחרונה היא הבקשה הנוכחית
    for message in reversed(messages):
        if getattr(message, "type", "") != "human":
            continue
        content = message.content
        if isinstance(content, str):
            return content
        return str(content)
    return ""

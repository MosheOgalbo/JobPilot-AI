"""Example 01 - model factory + "AI connection" layer: retry, then fallback, with telemetry.

Run:  python examples/ex01_model_factory_fallback.py      (no API key needed: fake models, NOT AI)

Sources (adapted, not copied):
- Course: project/support_app_solution/app/agent.py (create_model, provider_error), app/settings.py,
  agentic-ai-langchain-agent-middleware.ipynb (ModelRetryMiddleware section), m08/08a (SDK max_retries=0)
- Official: https://docs.langchain.com/oss/python/langchain/middleware/built-in
  (ModelRetryMiddleware, ModelFallbackMiddleware)
- Official: https://docs.langchain.com/oss/python/langchain/models  (init_chat_model, provider:model strings)
- Official: https://docs.pydantic.dev/latest/concepts/pydantic_settings/
Verified against langchain 1.5.2 / langchain-core 1.9.1 on 2026-12-06.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelFallbackMiddleware, ModelRetryMiddleware
from langchain_core.language_models import BaseChatModel
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

try:
    from examples.fakes import FailingChatModel, scripted
except ImportError:  # הרצה ישירה מתוך התיקייה
    from fakes import FailingChatModel, scripted  # type: ignore[no-redef]


class LLMSettings(BaseSettings):
    """Only the model-related settings (the real project has one Settings class for all of .env)."""

    # קוראים מ-.env וממשתני סביבה; משתנה סביבה גובר על הקובץ
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    # מודל ראשי בפורמט provider:model, כמו בקורס
    model_name: str = "offline:demo"
    # מודל קל לניתוב ול-Critic
    light_model_name: str = ""
    # רשימת מודלים חלופיים לפי הסדר
    fallback_model_names: list[str] = Field(default_factory=list)
    # מתג ראשי למנגנון החלופי
    fallback_enabled: bool = True
    # כמה שניות לחכות לקריאה אחת לפני שנכשלים
    model_timeout_seconds: float = Field(default=60.0, gt=0, allow_inf_nan=False)
    # כמה ניסיונות חוזרים על אותו מודל לפני מעבר לחלופי
    model_max_retries: int = Field(default=2, ge=0)
    # השהיה ראשונה לפני ניסיון חוזר
    model_retry_initial_delay_seconds: float = Field(default=0.5, ge=0)
    # מכפיל ההשהיה בין ניסיונות
    model_retry_backoff_factor: float = Field(default=2.0, ge=1)
    # מפתח סודי: SecretStr מסתיר את הערך בהדפסות ובלוגים
    openai_api_key: SecretStr | None = None


def create_model(settings: LLMSettings, role: Literal["main", "light"] = "main") -> BaseChatModel:
    """The ONE place that knows providers. offline:demo returns a deterministic stand-in (not AI)."""
    # בוחרים את שם המודל לפי התפקיד; מודל קל נופל לראשי אם לא הוגדר
    name = settings.light_model_name if role == "light" and settings.light_model_name else settings.model_name
    # מצב לא מקוון: בלי מפתח ובלי רשת
    if name == "offline:demo":
        return scripted("[offline:demo - not AI] " + role)
    # כאן בלבד מייבאים את init_chat_model, כדי שאף צומת לא יכיר ספקים
    from langchain.chat_models import init_chat_model

    # מפתח חסר = שגיאת תצורה ברורה, לפני שמנסים לפנות לרשת
    if name.startswith("openai:") and (
        settings.openai_api_key is None or not settings.openai_api_key.get_secret_value()
    ):
        raise ValueError("OPENAI_API_KEY is missing for " + name)
    # max_retries=0: הניסיונות החוזרים שלנו (middleware) גלויים ונספרים, כמו בתרגיל E1.1 בקורס
    return init_chat_model(name, timeout=settings.model_timeout_seconds, max_retries=0)


def should_retry_model(exc: Exception) -> bool:
    """Retry only transient errors: timeouts, 429 and 5xx. Never 401/403 (retrying cannot help)."""
    # שולפים קוד סטטוס אם קיים בחריגה
    status = getattr(exc, "status_code", None)
    # timeout או עומס/תקלה זמנית אצל הספק
    return isinstance(exc, TimeoutError) or status in {429, 500, 502, 503, 504}


class ModelTelemetryMiddleware(AgentMiddleware):
    """Records which model really answered, how long it took and whether a fallback was used."""

    def __init__(self, primary_name: str, sink: list[dict[str, Any]]) -> None:
        # שם המודל הראשי, כדי לזהות מעבר לחלופי
        super().__init__()
        self.primary_name = primary_name
        # לאן כותבים את האירועים (בפרויקט: לוג מובנה + metadata ב-LangSmith)
        self.sink = sink

    def wrap_model_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        """Time the call and log model_used / fallback_used."""
        # מתחילים למדוד זמן
        start = time.perf_counter()
        # מזהים את המודל שה-middleware החיצוני (fallback) בחר לקריאה הזו
        used = getattr(request.model, "name", None) or type(request.model).__name__
        try:
            # מריצים את הקריאה עצמה
            response = handler(request)
        except Exception as exc:
            # ניסיון שנכשל: רושמים רק סוג שגיאה וקוד סטטוס, לעולם לא את תוכן ההודעה
            self.sink.append(
                {"model": used, "ok": False, "error": type(exc).__name__, "status": getattr(exc, "status_code", None)}
            )
            # זורקים הלאה כדי שה-retry/fallback החיצוניים יחליטו
            raise
        # ניסיון שהצליח: רושמים אירוע טלמטריה בלי תוכן הודעות ובלי סודות
        self.sink.append(
            {
                "model": used,
                "ok": True,
                "fallback_used": used != self.primary_name,
                "latency_ms": round((time.perf_counter() - start) * 1000, 2),
            }
        )
        return response


def build_model_middleware(
    settings: LLMSettings, fallbacks: list[BaseChatModel], primary_name: str, sink: list[dict[str, Any]]
) -> list[AgentMiddleware]:
    """Fallback OUTSIDE, retry INSIDE, telemetry innermost (first in the list = outermost)."""
    # מתחילים מרשימה ריקה ומוסיפים לפי סדר העטיפה
    stack: list[AgentMiddleware] = []
    if settings.fallback_enabled and fallbacks:
        # החיצוני: אם הכול נכשל בראשי, עובר למודל הבא ברשימה
        stack.append(ModelFallbackMiddleware(fallbacks[0], *fallbacks[1:]))
    # הפנימי: ניסיונות חוזרים על אותו מודל, רק על שגיאות זמניות
    stack.append(
        ModelRetryMiddleware(
            max_retries=settings.model_max_retries,
            retry_on=should_retry_model,
            initial_delay=settings.model_retry_initial_delay_seconds,
            backoff_factor=settings.model_retry_backoff_factor,
            jitter=False,
            # חשוב: ברירת המחדל היא "continue" שבולעת את השגיאה, ואז ה-fallback לא יופעל לעולם
            on_failure="error",
        )
    )
    # הכי פנימי: רואה כל ניסיון בפועל
    stack.append(ModelTelemetryMiddleware(primary_name, sink))
    return stack


def build_resilient_runnable(settings: LLMSettings, primary: BaseChatModel, fallbacks: list[BaseChatModel]) -> Any:
    """For a bare model call inside a graph node (no create_agent): retry, then fallbacks.

    With a schema, call `.with_structured_output(schema)` on EACH model first, then wrap
    (a RunnableWithFallbacks has no with_structured_output of its own).
    """
    # ניסיונות חוזרים רק על שגיאות זמניות, אותה פונקציה כמו ב-middleware
    retried = primary.with_retry(
        retry_if_exception_type=lambda e: should_retry_model(e) if isinstance(e, Exception) else False,
        stop_after_attempt=settings.model_max_retries + 1,
        wait_exponential_jitter=False,
    )
    # אם המנגנון כבוי או שאין חלופיים, מחזירים רק את הראשי עם ה-retry
    if not (settings.fallback_enabled and fallbacks):
        return retried
    # אחרת: אחרי שכל הניסיונות נכשלו, עוברים לחלופיים לפי הסדר
    return retried.with_fallbacks(fallbacks)


def demo() -> list[dict[str, Any]]:
    """Primary is 'down' (503 forever) -> 2 retries -> fallback answers. Returns the telemetry events."""
    # הגדרות לדוגמה: שני ניסיונות חוזרים, בלי השהיה כדי שהדמו יהיה מהיר
    settings = LLMSettings(model_max_retries=2, model_retry_initial_delay_seconds=0)
    # מודל ראשי שתמיד נכשל בשגיאה 503 (מזויף, לא AI)
    primary = FailingChatModel(messages=iter([]), status_code=503, name="primary-fake")
    # מודל חלופי שעונה תשובה קבועה (מזויף, לא AI)
    fallback = scripted("answer from the fallback model (fake, not AI)")
    fallback.name = "fallback-fake"
    # כאן נאספים אירועי הטלמטריה
    events: list[dict[str, Any]] = []
    # בונים סוכן עם שכבת העמידות
    agent = create_agent(
        model=primary, tools=[], middleware=build_model_middleware(settings, [fallback], "primary-fake", events)
    )
    # מריצים בקשה אחת
    result = agent.invoke({"messages": [{"role": "user", "content": "hello"}]})
    # מדפיסים מה קרה בפועל
    print("final answer :", result["messages"][-1].content)
    print("primary calls:", primary.calls, "(1 + 2 retries)")
    print("telemetry    :", events)
    # אותו רעיון בלי create_agent: קריאה ישירה למודל מתוך צומת בגרף
    primary2 = FailingChatModel(messages=iter([]), status_code=429, name="primary-fake")
    runnable = build_resilient_runnable(settings, primary2, [scripted("runnable fallback answer (fake, not AI)")])
    print("runnable     :", runnable.invoke("hi").content, "| primary calls:", primary2.calls)
    return events


if __name__ == "__main__":
    demo()

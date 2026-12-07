"""Retry, fallback, error translation, and model telemetry.

Agents get middleware: fallback is outermost, retry is inside it, telemetry
sees every attempt. A bare node call gets the same order as a runnable.
Auth failures and ``insufficient_quota`` are not retried and do not fall
back. Structured output is bound on each model before either wrap.

Nothing here prints, and a log line never includes a response body or a key.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Literal, TypeVar, cast

from langchain.agents.middleware import AgentMiddleware, ModelFallbackMiddleware, ModelRetryMiddleware
from langchain.agents.middleware.model_fallback import _sanitize_request_for_fallback
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable, RunnableConfig
from langgraph.errors import GraphBubbleUp
from pydantic import BaseModel, ValidationError

from app.errors import ConfigurationError, JobPilotError, ProviderUnavailableError
from app.llm.factory import create_model, create_model_by_name
from app.settings import Settings

logger = logging.getLogger("jobpilot.llm")

# מונים לרישום הריצה בשלב 8. אין כאן גוף הודעה.
_COUNTERS: dict[str, int] = {"model_calls": 0, "fallbacks": 0}

# שגיאות רשת לפי שם המחלקה, בלי לייבא את ה-SDK של הספק.
_CONNECTION_NAMES = frozenset(
    {
        "APIConnectionError",
        "ConnectError",
        "ConnectTimeout",
        "ReadError",
        "WriteError",
        "NetworkError",
    }
)

# סטטוסים זמניים. 401 ו-403 לא ברשימה.
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})

SchemaT = TypeVar("SchemaT", bound=BaseModel)

# כמה תיקונים מותר אחרי התשובה הראשונה. מעבר לזה מחזירים אובייקט ריק.
_MAX_REPAIRS = 2


def reset_telemetry() -> None:
    """Zero the counters. Tests call this between cases."""
    _COUNTERS["model_calls"] = 0
    _COUNTERS["fallbacks"] = 0


def telemetry_counters() -> dict[str, int]:
    """Copy of the counters a later run record will store."""
    return dict(_COUNTERS)


def should_retry_model(exc: Exception) -> bool:
    """True only for a timeout or a transient HTTP status.

    ``insufficient_quota`` is a 429 that will not succeed on a second try.
    """
    # אין קרדיט: ניסיון חוזר לא יעזור, וגם לא מעבר לאותו ספק
    if _is_insufficient_quota(exc):
        return False
    status = _status_code(exc)
    # timeout או עומס/תקלה זמנית
    return isinstance(exc, TimeoutError) or status in _RETRY_STATUSES


def translate_provider_error(exc: Exception) -> JobPilotError | None:
    """Map an SDK failure to an application error. ``None`` if it is not one.

    The message names the class and the status. It never includes the body,
    so a key that arrived inside an error payload stays out of the log.
    """
    # שגיאה שכבר תורגמה נשארת כמו שהיא
    if isinstance(exc, JobPilotError):
        return None
    status = _status_code(exc)
    # מפתח שנדחה, מודל שלא קיים למפתח, או חשבון בלי קרדיט
    if _is_insufficient_quota(exc) or status in {401, 403, 404}:
        return ConfigurationError(_configuration_message(exc, status))
    # timeout, ניתוק, או עומס אצל הספק
    if (
        isinstance(exc, TimeoutError)
        or _is_connection(exc)
        or (status in _RETRY_STATUSES)
        or (status is not None and status >= 500)
    ):
        return ProviderUnavailableError(_unavailable_message(status))
    return None


def invoke_checked(runnable: Runnable[Any, Any], payload: Any) -> Any:
    """Invoke and translate a provider error. Other exceptions pass through."""
    try:
        return runnable.invoke(payload)
    except JobPilotError:
        raise
    except GraphBubbleUp:
        raise
    except Exception as exc:
        translated = translate_provider_error(exc)
        # שגיאה שאינה של ספק נשארת במקור שלה
        if translated is None:
            raise
        raise translated from exc


class ModelCallTelemetry:
    """One place that builds the model event. Middleware and runnables share it."""

    def __init__(self, settings: Settings, primary_name: str, sink: list[dict[str, Any]]) -> None:
        """Remember the requested model and where events are collected."""
        self.settings = settings
        self.primary_name = primary_name
        self.sink = sink
        # כמה קריאות כבר ראינו באובייקט הזה, כולל כישלונות
        self.attempts = 0
        # סיבת המעבר האחרונה, בלי גוף השגיאה
        self.last_failure: str | None = None

    def on_llm_error(self, exc: Exception, *, model_used: str, started: float) -> None:
        """Record a failed attempt. The caller re-raises."""
        # סופרים גם כישלון
        self.attempts += 1
        reason = _failure_reason(exc)
        self.last_failure = reason
        self._emit(model_used, started, ok=False, fallback_used=False, reason=reason)

    def on_success(self, *, model_used: str, started: float) -> None:
        """Record the attempt that returned a model result."""
        self.attempts += 1
        # מעבר לחלופי רק אם השם שונה מהמודל שהתבקש
        fallback_used = model_used != self.primary_name
        reason = self.last_failure if fallback_used else None
        self._emit(model_used, started, ok=True, fallback_used=fallback_used, reason=reason)

    def _emit(
        self,
        model_used: str,
        started: float,
        *,
        ok: bool,
        fallback_used: bool,
        reason: str | None,
    ) -> None:
        """Store, log, and optionally tag the current LangSmith run."""
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        event: dict[str, Any] = {
            "model_requested": self.primary_name,
            "model_used": model_used,
            "attempts": self.attempts,
            "fallback_used": fallback_used,
            "fallback_reason": reason,
            "latency_ms": latency_ms,
            "ok": ok,
        }
        # הרשימה שייכת לבדיקה או לקורא. אין בה תוכן הודעות.
        self.sink.append(event)
        _COUNTERS["model_calls"] += 1
        if fallback_used:
            _COUNTERS["fallbacks"] += 1
        # שורה אחת. הסיבה היא מחלקה וקוד סטטוס, לא הטקסט שהספק החזיר.
        logger.info(
            "model_fallback model_requested=%s model_used=%s attempts=%s fallback_used=%s fallback_reason=%s",
            event["model_requested"],
            event["model_used"],
            event["attempts"],
            event["fallback_used"],
            event["fallback_reason"],
            extra={"latency_ms": latency_ms},
        )
        _annotate_langsmith(self.settings, event)


class ModelTelemetryMiddleware(AgentMiddleware):
    """Innermost middleware: times the call the fallback layer actually made."""

    def __init__(self, telemetry: ModelCallTelemetry) -> None:
        """Keep the shared recorder."""
        super().__init__()
        self.telemetry = telemetry

    def wrap_model_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        """Time one attempt and record which model object ran."""
        return self._run(request, handler, await_result=False)

    async def awrap_model_call(self, request: Any, handler: Callable[[Any], Awaitable[Any]]) -> Any:
        """Async twin of :meth:`wrap_model_call`."""
        return await self._run(request, handler, await_result=True)

    def _run(self, request: Any, handler: Callable[..., Any], *, await_result: bool) -> Any:
        """Shared body. The async path awaits the handler result."""
        used = _model_name(request.model)
        started = time.perf_counter()
        try:
            result = handler(request)
            # מסלול async מחזיר coroutine; הסינכרוני מחזיר תשובה
            if await_result:
                return _await_recorded(result, self.telemetry, used, started)
            self.telemetry.on_success(model_used=used, started=started)
        except Exception as exc:
            self.telemetry.on_llm_error(exc, model_used=used, started=started)
            raise
        return result


async def _await_recorded(awaitable: Awaitable[Any], telemetry: ModelCallTelemetry, used: str, started: float) -> Any:
    """Await one model call and record success only after it returns."""
    try:
        result = await awaitable
    except Exception as exc:
        # הכישלון קורה אחרי שהמונה כבר לא רץ ב-wrap, לכן רושמים כאן
        telemetry.on_llm_error(exc, model_used=used, started=started)
        raise
    telemetry.on_success(model_used=used, started=started)
    return result


class SelectiveFallbackMiddleware(ModelFallbackMiddleware):
    """Try the next model only after a transient error.

    The stock middleware falls back on every ``Exception``, including a 401.
    A rejected key must fail in place.
    """

    def wrap_model_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        """Run the primary, then each fallback, stopping on a non-retryable error."""
        return _fallback_loop(self.models, request, handler)

    async def awrap_model_call(self, request: Any, handler: Callable[[Any], Awaitable[Any]]) -> Any:
        """Async twin. A non-retryable error still skips the rest of the list."""
        try:
            return await handler(request)
        except GraphBubbleUp:
            raise
        except Exception as exc:
            if not should_retry_model(exc):
                raise
            last: Exception = exc
        for fallback_model in self.models:
            fallback_request = _sanitize_request_for_fallback(request, fallback_model)
            try:
                return await handler(fallback_request.override(model=fallback_model))
            except GraphBubbleUp:
                raise
            except Exception as exc:
                if not should_retry_model(exc):
                    raise
                last = exc
        raise last


def build_model_middleware(
    settings: Settings,
    *,
    fallbacks: list[BaseChatModel] | None = None,
    primary_name: str | None = None,
    sink: list[dict[str, Any]] | None = None,
) -> list[AgentMiddleware]:
    """Fallback outside, retry inside, telemetry innermost.

    Pass ``fallbacks`` from a test so this function does not build a real
    provider client. Production omits it and the names come from settings.
    """
    # הראשון ברשימה הוא החיצוני ביותר
    stack: list[AgentMiddleware] = []
    models = _fallback_models(settings, fallbacks)
    if models:
        stack.append(SelectiveFallbackMiddleware(models[0], *models[1:]))
    # השהיה אפס נשארת אפס גם עם jitter, כי החישוב מכפיל באפס
    delay = settings.model_retry_initial_delay_seconds
    stack.append(
        ModelRetryMiddleware(
            max_retries=settings.model_max_retries,
            retry_on=should_retry_model,
            initial_delay=delay,
            backoff_factor=settings.model_retry_backoff_factor,
            jitter=True,
            # ברירת המחדל "continue" בולעת את השגיאה והשכבה החיצונית לא רואה אותה
            on_failure="error",
        )
    )
    requested = primary_name or settings.model_name
    telemetry = ModelCallTelemetry(settings, requested, sink if sink is not None else [])
    stack.append(ModelTelemetryMiddleware(telemetry))
    return stack


class _ObservedRunnable(Runnable[Any, Any]):
    """Wrap one model so a node call emits the same event as the middleware."""

    def __init__(self, inner: Runnable[Any, Any], model_name: str, telemetry: ModelCallTelemetry) -> None:
        """Keep the name captured before structured-output wrapping."""
        super().__init__()
        self.inner = inner
        self.observed_name = model_name
        self.telemetry = telemetry

    def invoke(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> Any:
        """Call the inner runnable and record the attempt through ``on_llm_error``."""
        started = time.perf_counter()
        try:
            result = self.inner.invoke(input, config, **kwargs)
        except Exception as exc:
            # אותו callback כמו במסלול הסוכן
            self.telemetry.on_llm_error(exc, model_used=self.observed_name, started=started)
            raise
        self.telemetry.on_success(model_used=self.observed_name, started=started)
        return result


class _SelectiveFallbackRunnable(Runnable[Any, Any]):
    """Retryable errors walk the fallback list. Anything else is re-raised."""

    def __init__(self, primary: Runnable[Any, Any], fallbacks: list[Runnable[Any, Any]]) -> None:
        """Store the already-retried runnables, in order."""
        super().__init__()
        self.primary = primary
        self.fallbacks = fallbacks

    def invoke(self, input: Any, config: RunnableConfig | None = None, **kwargs: Any) -> Any:
        """Try the primary. Fall back only when :func:`should_retry_model` agrees."""
        try:
            return self.primary.invoke(input, config, **kwargs)
        except GraphBubbleUp:
            raise
        except Exception as exc:
            if not should_retry_model(exc):
                raise
            last: Exception = exc
        for fallback in self.fallbacks:
            try:
                return fallback.invoke(input, config, **kwargs)
            except GraphBubbleUp:
                raise
            except Exception as exc:
                if not should_retry_model(exc):
                    raise
                last = exc
        raise last


def build_resilient_runnable(
    settings: Settings,
    role: Literal["main", "light"] = "main",
    schema: type[BaseModel] | None = None,
    *,
    primary: BaseChatModel | None = None,
    fallbacks: list[BaseChatModel] | None = None,
    sink: list[dict[str, Any]] | None = None,
) -> Runnable[Any, Any]:
    """Bare model call: structured output on each model, then retry, then fallback.

    ``primary`` and ``fallbacks`` let a test inject fakes. Leave them empty
    in a node and the factory builds the configured names.
    """
    # מודל ראשי: מהבדיקה, או מהמפעל
    model = primary if primary is not None else create_model(settings, role)
    others = _fallback_models(settings, fallbacks)
    requested = _model_name(model)
    events = sink if sink is not None else []
    telemetry = ModelCallTelemetry(settings, requested, events)
    # הסכימה נקשרת לכל מודל לפני העטיפה. לעטיפה עצמה אין with_structured_output.
    bound_primary = _bind_schema(model, schema)
    bound_others = [_bind_schema(item, schema) for item in others]
    retried = _with_retry(_ObservedRunnable(bound_primary, requested, telemetry), settings)
    if not others:
        return retried
    retried_others = [
        _with_retry(_ObservedRunnable(item, _model_name(original), telemetry), settings)
        for original, item in zip(others, bound_others, strict=True)
    ]
    return _SelectiveFallbackRunnable(retried, retried_others)


def call_structured(
    settings: Settings,
    role: Literal["main", "light"],
    schema: type[SchemaT],
    messages: Any,
    *,
    max_repairs: int = _MAX_REPAIRS,
    primary: BaseChatModel | None = None,
    fallbacks: list[BaseChatModel] | None = None,
    sink: list[dict[str, Any]] | None = None,
) -> SchemaT:
    """Ask for ``schema``. On a validation miss, send the error back, at most twice.

    After that budget a controlled object is returned. Required strings are
    empty, so a missed parse cannot become a claim.
    """
    # התקרה קשיחה גם אם הקורא ביקש יותר
    repairs = max(0, min(max_repairs, _MAX_REPAIRS))
    runnable = build_resilient_runnable(
        settings,
        role,
        schema,
        primary=primary,
        fallbacks=fallbacks,
        sink=sink,
    )
    prompt: Any = messages
    # ניסיון ראשון ועוד עד שני תיקונים
    for attempt in range(repairs + 1):
        result = invoke_checked(runnable, prompt)
        try:
            return _coerce_schema(schema, result)
        except ValidationError as exc:
            # נגמר התקציב: לא שולחים עוד תיקון
            if attempt >= repairs:
                break
            prompt = _repair_prompt(messages, exc)
    return cast(SchemaT, _controlled_fallback(schema))


def _fallback_loop(models: list[BaseChatModel], request: Any, handler: Callable[[Any], Any]) -> Any:
    """Try the current model, then ``models``, skipping ahead only on transient errors."""
    try:
        return handler(request)
    except GraphBubbleUp:
        raise
    except Exception as exc:
        # מפתח שנדחה לא עובר למודל הבא
        if not should_retry_model(exc):
            raise
        last: Exception = exc
    for fallback_model in models:
        fallback_request = _sanitize_request_for_fallback(request, fallback_model)
        try:
            return handler(fallback_request.override(model=fallback_model))
        except GraphBubbleUp:
            raise
        except Exception as exc:
            if not should_retry_model(exc):
                raise
            last = exc
    raise last


def _fallback_models(settings: Settings, fallbacks: list[BaseChatModel] | None) -> list[BaseChatModel]:
    """Use the injected list, or build names from settings when fallback is on."""
    if not settings.fallback_enabled:
        return []
    if fallbacks is not None:
        return list(fallbacks)
    return [create_model_by_name(settings, name) for name in settings.fallback_model_names]


def _bind_schema(model: BaseChatModel, schema: type[BaseModel] | None) -> Runnable[Any, Any]:
    """Bind structured output before retry. No schema means the model itself."""
    if schema is None:
        return model
    return model.with_structured_output(schema)


def _with_retry(runnable: Runnable[Any, Any], settings: Settings) -> Runnable[Any, Any]:
    """Retry transient errors. A zero delay does not sleep."""
    delay = settings.model_retry_initial_delay_seconds
    kwargs: dict[str, Any] = {
        "retry_if_exception_type": lambda exc: isinstance(exc, Exception) and should_retry_model(exc),
        "stop_after_attempt": settings.model_max_retries + 1,
        # בלי השהיה אין מה לרעוד; עם השהיה הרעידה דולקת וההמתנה באה מההגדרות
        "wait_exponential_jitter": delay > 0,
    }
    if delay > 0:
        kwargs["exponential_jitter_params"] = {
            "initial": delay,
            "exp_base": settings.model_retry_backoff_factor,
            "max": 60.0,
            "jitter": delay,
        }
    return runnable.with_retry(**kwargs)


def _coerce_schema(schema: type[SchemaT], result: Any) -> SchemaT:
    """Accept a model instance, a dict, or a JSON string."""
    if isinstance(result, schema):
        return result
    if isinstance(result, BaseModel):
        return schema.model_validate(result.model_dump())
    if isinstance(result, dict):
        return schema.model_validate(result)
    text = _as_text(result)
    return schema.model_validate_json(text or "")


def _repair_prompt(messages: Any, exc: ValidationError) -> list[dict[str, str]]:
    """Append a short validation note. The note is capped so a body cannot flood it."""
    # רק סוג השגיאה והתקציר, חתוך, בלי להעתיק מסמך שלם
    note = f"The previous answer failed validation ({type(exc).__name__}). Return the schema. {exc}"
    note = note[:500]
    if isinstance(messages, str):
        return [{"role": "user", "content": messages}, {"role": "user", "content": note}]
    if isinstance(messages, list):
        return [*messages, {"role": "user", "content": note}]
    return [{"role": "user", "content": note}]


def _controlled_fallback(schema: type[BaseModel]) -> BaseModel:
    """Build an empty object. Required strings stay empty so they are not claims."""
    factory = getattr(schema, "controlled_fallback", None)
    if callable(factory):
        built = factory()
        if isinstance(built, schema):
            return built
    values: dict[str, Any] = {}
    for name, field in schema.model_fields.items():
        if field.is_required():
            values[name] = _blank_value(field.annotation)
    return schema.model_construct(**values)


def _blank_value(annotation: Any) -> object:
    """A neutral value for a required field. Strings stay empty."""
    if annotation is str:
        return ""
    if annotation is int:
        return 0
    if annotation is float:
        return 0.0
    if annotation is bool:
        return False
    return None


def _as_text(result: Any) -> str:
    """Pull plain text off a message. Anything else becomes an empty string."""
    if isinstance(result, str):
        return result
    content = getattr(result, "content", None)
    if isinstance(content, str):
        return content
    return ""


def _annotate_langsmith(settings: Settings, event: dict[str, Any]) -> None:
    """Add the event to the current run when tracing is on. Never raises."""
    if not settings.langsmith_tracing:
        return
    try:
        from langsmith.run_helpers import get_current_run_tree

        tree = get_current_run_tree()
        if tree is None:
            return
        # add_metadata מעדכן את הריצה הנוכחית בלי להחליף את השדה לקריאה-בלבד
        tree.add_metadata(
            {
                "model_requested": event["model_requested"],
                "model_used": event["model_used"],
                "attempts": event["attempts"],
                "fallback_used": event["fallback_used"],
                "fallback_reason": event["fallback_reason"],
                "latency_ms": event["latency_ms"],
            }
        )
        if event["fallback_used"] and "fallback" not in (tree.tags or []):
            tree.add_tags(["fallback"])
    except Exception:
        # מעקב לא מפיל תשובה. לא רושמים את הטקסט של החריגה, הוא עלול להכיל סוד.
        logger.debug("langsmith metadata was not updated")


def _model_name(model: Any) -> str:
    """Prefer the instance name set by the factory or the test double."""
    for attr in ("name", "model_name"):
        value = getattr(model, attr, None)
        if isinstance(value, str) and value.strip():
            return value
    return type(model).__name__


def _failure_reason(exc: Exception) -> str:
    """Exception class plus status. No message text."""
    status = _status_code(exc)
    if status is None:
        return type(exc).__name__
    return f"{type(exc).__name__}:{status}"


def _status_code(exc: Exception) -> int | None:
    """Read ``status_code`` when it is an int."""
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status
    return None


def _is_insufficient_quota(exc: Exception) -> bool:
    """True when the provider says the key has no credit."""
    if getattr(exc, "code", None) == "insufficient_quota":
        return True
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and error.get("code") == "insufficient_quota":
            return True
    return False


def _is_connection(exc: Exception) -> bool:
    """True for a dropped connection, matched by type name so we do not import the SDK."""
    return isinstance(exc, ConnectionError) or type(exc).__name__ in _CONNECTION_NAMES


def _configuration_message(exc: Exception, status: int | None) -> str:
    """Stable text. The provider body is intentionally left out."""
    if _is_insufficient_quota(exc):
        return "The model provider rejected the key because it has no credit left."
    if status is None:
        return f"The model provider rejected the configuration ({type(exc).__name__})."
    return f"The model provider rejected the configuration (HTTP {status})."


def _unavailable_message(status: int | None) -> str:
    """Stable text for a transient provider failure."""
    if status is None:
        return "The model provider is unavailable."
    return f"The model provider is unavailable (HTTP {status})."

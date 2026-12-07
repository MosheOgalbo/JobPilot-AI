# Phase 1 — LLM layer: model factory, AI connection, fallback

Do **only this phase**. Core rule is already applied.

## Read first
1. `course-reference/explanations/02-retry-fallback-middleware.md`
2. `examples/ex01_model_factory_fallback.py` (tested reference — copy the *pattern*, do not import `examples/` from `app/`)
3. `examples/fakes.py` and skill `.agents/skills/write-tests-with-fake-model/SKILL.md`
4. Course templates: `course-reference/project/support_app_solution/app/agent.py` (`create_model`, `provider_error`), `app/offline_model.py`, `app/limits.py`, `app/faults.py`, `tests/scripted_model.py`, `tests/test_reliability.py`, `tests/test_settings_and_provider.py`, `cmdguide/e08a_reliability.py`, `cmdguide/e05f_middleware.py`, `guide/fake.py`.
   Course `init_chat_model(..., max_retries=2)` is **outdated for this project** — use `max_retries=0` and our middleware (see below and `docs/VERIFIED-VERSIONS.md`).

## Factory (`app/llm/factory.py`) — the only provider-aware module
- `create_model(settings, role: Literal["main","light"]) -> BaseChatModel`: the **only** place that imports provider SDKs / calls `init_chat_model`. Pass the key explicitly (`SecretStr.get_secret_value()`), `timeout=settings.model_timeout_seconds`, `max_retries=0` (our layer owns retries so they are visible and counted), `reasoning_effort` only for models that accept it.
- `offline:demo` → `OfflineDemoModel()` (deterministic, labelled **not AI**). Unknown provider prefix → `ConfigurationError`. Missing OpenAI key → `ConfigurationError` / `ValueError` before any network call.
- `create_model_by_name(settings, name)` for fallback entries.
- `create_embeddings(settings)` lives in `embeddings.py`, with an offline hash embedding (labelled not AI) for tests.

## AI connection (`app/llm/provider.py`)
- `translate_provider_error(exc) -> JobPilotError | None` (course: `provider_error`): 401/403/404 → `ConfigurationError`; 429 `insufficient_quota` → `ConfigurationError`; other 429, 5xx, timeouts, connection errors → `ProviderUnavailableError`.
- `should_retry_model(exc)`: `TimeoutError` or status in `{429, 500, 502, 503, 504}` only. Never 401/403.
- `build_model_middleware(settings) -> list[AgentMiddleware]` and `build_resilient_runnable(settings, role, schema=None)` (below).
- `call_structured(settings, role, schema, messages, *, max_repairs=2) -> BaseModel`: on `ValidationError` send the error back (≤ 2), then a controlled fallback object. If a schema is used with fallbacks, call `.with_structured_output(schema)` on **each** model **first**, then wrap.
- Nodes never catch provider exceptions and never import `openai`. `grep -R "init_chat_model\|import openai" app | grep -v app/llm` must be empty.
- `pricing.py`: token → USD estimate (course: `evals/pricing.py`).

## Required fallback behaviour
If the primary LLM times out, errors, or is rate-limited: (1) retry the *same* model up to `MODEL_MAX_RETRIES` with exponential backoff (`MODEL_RETRY_INITIAL_DELAY_SECONDS`, `MODEL_RETRY_BACKOFF_FACTOR`, jitter) **only for transient errors**; (2) when retries are exhausted, switch to the next name in `FALLBACK_MODEL_NAMES`; (3) if all fail, raise `ProviderUnavailableError` (the graph degrades in Phase 6/7). Auth errors and `insufficient_quota` are **not** retried and **do not** fall back to the same provider — fail fast.

Env: `MODEL_NAME`, `LIGHT_MODEL_NAME`, `FALLBACK_MODEL_NAMES`, `FALLBACK_ENABLED`, `MODEL_TIMEOUT_SECONDS`, `MODEL_MAX_RETRIES`, `MODEL_RETRY_INITIAL_DELAY_SECONDS`, `MODEL_RETRY_BACKOFF_FACTOR`.

```python
# app/llm/provider.py  (tested pattern: examples/ex01_model_factory_fallback.py)
from langchain.agents.middleware import ModelRetryMiddleware, ModelFallbackMiddleware

def build_model_middleware(settings) -> list:
    """Retry INSIDE, fallback OUTSIDE: first in the list is outermost."""
    # רשימה: הראשון הוא החיצוני ביותר
    stack = []
    if settings.fallback_enabled and settings.fallback_model_names:
        # מודלים חלופיים לפי הסדר, אחרי שניסיונות הראשי נגמרו
        stack.append(ModelFallbackMiddleware(*settings.fallback_model_names))
    stack.append(ModelRetryMiddleware(
        max_retries=settings.model_max_retries,
        retry_on=should_retry_model,
        initial_delay=settings.model_retry_initial_delay_seconds,
        backoff_factor=settings.model_retry_backoff_factor,
        jitter=True,
        on_failure="error",  # חובה! ברירת המחדל "continue" בולעת את השגיאה וה-fallback לא יופעל
    ))
    stack.append(ModelTelemetryMiddleware())
    return stack

def build_resilient_runnable(settings, role, schema=None):
    """Bare model call in a node: structured output FIRST on each model, then retry, then fallbacks."""
    primary = create_model(settings, role)
    fallbacks = [create_model_by_name(settings, n) for n in settings.fallback_model_names] if settings.fallback_enabled else []
    if schema is not None:
        # חשוב: with_structured_output על כל מודל בנפרד, לפני העטיפה
        primary = primary.with_structured_output(schema)
        fallbacks = [m.with_structured_output(schema) for m in fallbacks]
    # רק שגיאות זמניות (ברירת המחדל מנסה שוב גם 401)
    primary = primary.with_retry(
        retry_if_exception_type=(TimeoutError, RetryableProviderError),
        stop_after_attempt=settings.model_max_retries + 1,
        wait_exponential_jitter=True,
    )
    return primary.with_fallbacks(fallbacks, exceptions_to_handle=(Exception,)) if fallbacks else primary
```

**Telemetry (required):** `ModelTelemetryMiddleware` (`wrap_model_call`, same shape as course `RecordingMiddleware` in `app/recording.py`) records `model_requested`, `model_used`, `attempts`, `fallback_used`, `fallback_reason` (exception class + status, **no bodies, no secrets**), `latency_ms`. It writes a structured log line `model_fallback`, adds the same keys as metadata + tag `fallback` on the current LangSmith run (`get_current_run_tree()`) when tracing is on, and increments JSONL counters (recorder lands in Phase 8). For `build_resilient_runnable`, a small `on_llm_error` callback emits the same event.

## Tests (no key) — all seven must pass
1. Primary fails with `TimeoutError` twice then succeeds → used primary, `attempts == 3`, no fallback.
2. Primary always raises a 429-like error → retried `MODEL_MAX_RETRIES` times, then fallback answers, `fallback_used is True`.
3. A 401-like error → no retry, `ConfigurationError`.
4. Primary and fallback both fail → `ProviderUnavailableError`.
5. `FALLBACK_ENABLED=false` → no fallback.
6. Telemetry event contains `model_used` and `fallback_reason`.
7. The same behaviour through `build_resilient_runnable` with a structured schema.

Use `FailingChatModel` (see `examples/fakes.py` and course `tests/scripted_model.py`). Put the app doubles in `tests/scripted_model.py`.

Extras that start here: E6 cost table stub · E14 fault hook for models (`app/tools/faults.py` can land in Phase 4/6; a failing fake model is enough now).

## Checklist
- [x] `llm/factory.py`, `provider.py`, `offline_model.py`, `embeddings.py`, `pricing.py`, `tests/scripted_model.py` (+ `FailingChatModel`).
- [x] Retry → fallback → error translation → telemetry as specified.

## Acceptance
All seven fallback tests pass; the `grep` for `init_chat_model` / `import openai` outside `app/llm` is empty (show it). `python -m scripts.chat_cli --model offline:demo` answers (a tiny CLI is enough). With a real key, show one real call and one forced-failure fallback — otherwise state "no key, live call not run".
**Show:** pytest output for `tests/unit/test_factory.py tests/unit/test_provider_fallback.py`.

Then **STOP** and wait for "Continue".

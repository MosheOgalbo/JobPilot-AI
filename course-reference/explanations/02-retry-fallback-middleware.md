# 02 · Retry, Fallback וגבולות בקשה (Middleware)

> קבצי קורס: [`cmdguide/e05f_middleware.py`](../cmdguide/e05f_middleware.py), [`cmdguide/e08a_reliability.py`](../cmdguide/e08a_reliability.py), [`app/agent.py`](../project/support_app_solution/app/agent.py), [`app/limits.py`](../project/support_app_solution/app/limits.py), [`app/faults.py`](../project/support_app_solution/app/faults.py), [`tests/test_reliability.py`](../project/support_app_solution/tests/test_reliability.py)
> דוגמה: [`examples/ex01_model_factory_fallback.py`](../../examples/ex01_model_factory_fallback.py)
> מסמך רשמי: <https://docs.langchain.com/oss/python/langchain/middleware/built-in>

## הרעיון

ספק מודלים נופל: `429` (עומס), `5xx` (תקלה), timeout. יש שלוש רמות תגובה, ובסדר הזה:

1. **ניסיון חוזר באותו מודל**: רק על שגיאות **זמניות**, עם השהיה גדלה (exponential backoff).
2. **מעבר למודל חלופי (fallback)**: אחרי שהניסיונות נגמרו.
3. **שגיאה מתורגמת למשתמש**: `ProviderUnavailableError` → HTTP 503, בלי stack trace.

**שגיאות קבועות (401/403, מפתח שגוי) לא מנסים שוב**: ניסיון חוזר לא יעזור, רק יבזבז זמן וכסף. בקורס זה מתועד ב-`provider_error()` ב-`agent.py`: `401/403/404` ו-`429 insufficient_quota` הופכים ל-`ConfigurationError`; `429`/`5xx`/חיבור/timeout הופכים ל-`ProviderUnavailableError`.

## סדר העטיפה: Fallback בחוץ, Retry בפנים

```mermaid
flowchart LR
    REQ["בקשה"] --> FB["ModelFallbackMiddleware"]
    FB --> RT["ModelRetryMiddleware (על המודל הראשי)"]
    RT --> TEL["Telemetry (מתעד כל ניסיון)"]
    TEL --> MODEL["המודל"]
    RT -- "נגמרו הניסיונות: on_failure=error" --> FB
    FB -- "עובר למודל הבא" --> RT2["אותו retry על המודל החלופי"]
```

ברשימת ה-`middleware` **הראשון הוא החיצוני ביותר**. לכן: `[ModelFallbackMiddleware, ModelRetryMiddleware, telemetry]`.

## דוגמה 1: ראשי "מת" (503), שני ניסיונות חוזרים, ואז חלופי עונה

```python run
# שכבת עמידות מלאה על סוכן, עם מודלים מזויפים (לא AI)
from langchain.agents import create_agent
from examples.fakes import FailingChatModel, scripted
from examples.ex01_model_factory_fallback import LLMSettings, build_model_middleware

# שני ניסיונות חוזרים, בלי השהיה כדי שהדוגמה תרוץ מהר
settings = LLMSettings(model_max_retries=2, model_retry_initial_delay_seconds=0)
# הראשי תמיד נכשל ב-503
primary = FailingChatModel(messages=iter([]), status_code=503, name="primary-fake")
# החלופי עונה
fallback = scripted("answer from the fallback model")
fallback.name = "fallback-fake"
events: list[dict] = []
agent = create_agent(
    model=primary,
    tools=[],
    middleware=build_model_middleware(settings, [fallback], "primary-fake", events),
)
out = agent.invoke({"messages": [{"role": "user", "content": "hello"}]})
print(out["messages"][-1].content)
# 1 ניסיון ראשון + 2 ניסיונות חוזרים = 3 קריאות לראשי
print("primary calls:", primary.calls)
print("fallback used:", events[-1].get("fallback_used"))
```

## הפיתיון: `on_failure="continue"` (ברירת המחדל!) בולע את השגיאה

`ModelRetryMiddleware` מגיע עם `on_failure="continue"`: אחרי שהניסיונות נגמרו הוא **לא זורק**, אלא מחזיר הודעת AI עם טקסט השגיאה. ה-`ModelFallbackMiddleware` שמעליו רואה "הצלחה" ולא מופעל לעולם. זו תקלה שקטה: הכול "עובד", והמשתמש מקבל "Model call failed...". אימתנו (6.12.2026):

```python run
# הוכחה: בלי on_failure="error" ה-fallback לא מופעל
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware, ModelRetryMiddleware
from examples.fakes import FailingChatModel, scripted

primary = FailingChatModel(messages=iter([]), status_code=503)
fallback = scripted("fallback answered")
agent = create_agent(
    model=primary,
    tools=[],
    # שימו לב: אין on_failure="error" => ברירת המחדל "continue"
    middleware=[ModelFallbackMiddleware(fallback), ModelRetryMiddleware(max_retries=1, initial_delay=0, jitter=False)],
)
out = agent.invoke({"messages": [{"role": "user", "content": "hi"}]})
print(repr(out["messages"][-1].content)[:80])
print("fallback calls:", fallback.calls)   # 0: המנגנון החלופי לא רץ
```

התיקון (כבר ב-ex01): `ModelRetryMiddleware(..., retry_on=should_retry_model, on_failure="error")`.

## דוגמה 2: `retry_on`, רק שגיאות זמניות

```python run
# הפונקציה שמחליטה אם שווה לנסות שוב
from examples.ex01_model_factory_fallback import should_retry_model
from examples.fakes import FakeProviderError

# 429 ו-5xx: זמני => כן
print(should_retry_model(FakeProviderError(429)), should_retry_model(FakeProviderError(503)))
# timeout: זמני => כן
print(should_retry_model(TimeoutError()))
# 401: מפתח שגוי, ניסיון חוזר לא יעזור => לא
print(should_retry_model(FakeProviderError(401)))
```

## דוגמה 3: בלי `create_agent`: קריאה ישירה למודל בתוך צומת

בצומת שקורא `model.invoke` ישירות אין middleware. משתמשים ב-`with_retry` ואחריו `with_fallbacks`. **חשוב:** אם צריך פלט מובנה, קוראים ל-`.with_structured_output(schema)` **על כל מודל בנפרד לפני העטיפה** (ל-`RunnableWithFallbacks` אין `with_structured_output`). `with_retry` ברירת המחדל מנסה שוב כל `Exception` (גם 401), ולכן מגבילים עם `retry_if_exception_type`.

```python run
from examples.ex01_model_factory_fallback import LLMSettings, build_resilient_runnable
from examples.fakes import FailingChatModel, scripted

settings = LLMSettings(model_max_retries=2, model_retry_initial_delay_seconds=0)
primary = FailingChatModel(messages=iter([]), status_code=429, name="primary-fake")
runnable = build_resilient_runnable(settings, primary, [scripted("runnable fallback answer")])
print(runnable.invoke("hi").content, "| primary calls:", primary.calls)
```

## גבולות לבקשה (Bounded requests): תקציב ו-deadline

בקורס (`limits.py`, מודול 8a): בקשה אחת לא יכולה לרוץ ללא גבול. `ModelCallLimitMiddleware(run_limit=N, exit_behavior='end')` חוסם לולאת תיקונים אינסופית, ו-`RequestDeadlineMiddleware` (מותאם אישית, עם `before_model` ו-`jump_to='end'`) עוצר **לפני** קריאת המודל הבאה אם הזמן עבר. השעון מוזרק (`clock`), ולכן הבדיקה היא `test_the_deadline_stops_the_run_before_the_next_model_call` בלי `sleep`.

## תקלות בכלים: ToolRetry + ToolError (קורס, מודול 5/8)

```python
# מתוך app/agent.py בקורס (שלד): סדר "טיפול בשגיאות בחוץ, ניסיונות חוזרים בפנים"
middleware = [
    ToolErrorMiddleware(describe_tool_failure),   # תרגום כשל קבוע להודעה ברורה למודל
    ToolRetryMiddleware(
        tools=[t.name for t in READ_ONLY_TOOLS],  # רק כלי קריאה! לעולם לא כלי כתיבה
        retry_on=(TimeoutError,),                 # רק שגיאה זמנית
        max_retries=1,
        on_failure="error",                       # זורק הלאה כדי ש-ToolError ידווח למודל
    ),
]
```

הנקודה העדינה ביותר (`timeout_after_write` ב-`faults.py`): כלי **כתיבה** שנכשל ב-timeout **אחרי** שהכתיבה בוצעה. ניסיון חוזר היה כותב פעמיים; לכן כלי כתיבה אף פעם לא מנוסה אוטומטית, ו-`describe_tool_failure` אומר למודל: "אל תקרא שוב, התוצאה לא ידועה, אדם יבדוק". בנוסף הכלי אידמפוטנטי (`note_key`), הגנה שנייה.

## מה שונה מהקורס

- הקורס מזהיר במפורש ([`cmdguide/e05f_middleware.py`](../cmdguide/e05f_middleware.py), סעיף 6 על `ModelRetryMiddleware`): ה-SDK של OpenAI כבר מנסה שוב פעמיים כברירת מחדל, ולכן **שכבת retry שנייה מכפילה ניסיונות**. בפרויקט אנחנו בוחרים בשכבה אחת: `max_retries=0` ב-SDK, והניסיונות ב-middleware (גלויים בטלמטריה). אפליקציית הקורס עצמה (`agent.py`) נשארת עם `max_retries=2` של ה-SDK.
- `ModelFallbackMiddleware` מופיע בקורס רק בטבלת סיכום ([`cmdguide/e05f_middleware.py`](../cmdguide/e05f_middleware.py): "provider/model redundancy"); אין אפליקציה בקורס שמשתמשת בו. השלד המאומת נמצא ב-ex01.
- `on_failure="error"` הוא תוספת קריטית כשיש fallback; ברירת המחדל `continue` מתאימה לאפליקציה בלי fallback.

## מלכודות

1. `on_failure` ברירת מחדל `continue` (ראו למעלה).
2. סדר הפוך (retry בחוץ, fallback בפנים) יגרום ל-fallback לרוץ אחרי **כל** ניסיון.
3. לוגים שמכילים את תוכן ההודעה או כותרות הבקשה: רושמים רק סוג שגיאה וקוד סטטוס.
4. `with_structured_output` אחרי `with_fallbacks`: לא קיים. קודם על כל מודל.
5. בדיקת fallback עם `sleep` אמיתי: מזריקים `initial_delay=0`.

## בדיקה עצמית

- למה 401 לא מנוסה שוב אבל 503 כן?
- מה קורה ל-`primary.calls` כש-`model_max_retries=0`? (קריאה אחת, ואז fallback.)
- ראו את שבע הבדיקות שהפרומפט דורש (סעיף 6.3) ואת הבדיקות המקבילות ב-[`test_examples.py`](../../examples/tests/test_examples.py).

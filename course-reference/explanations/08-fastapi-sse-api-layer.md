# 08 · שכבת ה-API: FastAPI, שירות (service), שגיאות ו-SSE

> קבצי קורס: [`app/main.py`](../project/support_app_solution/app/main.py), [`app/service.py`](../project/support_app_solution/app/service.py), [`app/errors.py`](../project/support_app_solution/app/errors.py), [`app/schemas.py`](../project/support_app_solution/app/schemas.py), [`cmdguide/e07_settings_contracts_api.py`](../cmdguide/e07_settings_contracts_api.py), [`tests/test_api.py`](../project/support_app_solution/tests/test_api.py), [`tests/test_api_contract.py`](../project/support_app_solution/tests/test_api_contract.py), [`requests.http`](../project/support_app_solution/requests.http)
> דוגמה: [`examples/ex06_fastapi_sse.py`](../../examples/ex06_fastapi_sse.py)
> מסמך רשמי: <https://fastapi.tiangolo.com/tutorial/server-sent-events/>

## הרעיון: ה-API הוא מתאם (adapter) דק

מודול 7 בקורס: **מחברת → שירות → API**. ה-`SupportService` הוא הלב ("קבל הודעה, החזר תשובה או בקשת אישור"), ושום דבר בו לא יודע על HTTP. `main.py` רק מתרגם: בקשה ← קריאה לשירות, שגיאת אפליקציה ← קוד HTTP. כך אפשר לבדוק את השירות בלי שרת, להריץ אותו מ-CLI, ולהחליף מסגרת web בלי לגעת בלוגיקה.

שלוש החלטות שכדאי לזכור:

1. **תלות (Dependency) לשירות:** `Depends(get_support_service)`, ובבדיקות `app.dependency_overrides` מחליף אותו (הזרקת תלויות, ראו [00](00-architecture-overview.md)).
2. **טבלת שגיאות אחת** (`ERROR_STATUS`): סוג שגיאה ← (סטטוס, קוד יציב, הודעה). הלקוח **לעולם לא** מקבל את טקסט החריגה הפנימי או stack trace.
3. **`/health` = חיות בלבד**, בלי קריאה למודל בתשלום. ב-JobPilot גם `/ready` שבודק DB, checkpointer ותצורה.

## דוגמה 1: טבלת שגיאות (רץ)

```python run
# טבלת שגיאות בקטן, בסגנון main.py בקורס: אפליקציה לא מכירה HTTP; ה-API מתרגם
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient


class AppError(Exception):
    """בסיס לכשלים צפויים (בלי HTTP)."""


class ApprovalPendingError(AppError):
    """הצ'אט ממתין להחלטה."""


class ProviderUnavailableError(AppError):
    """הספק לא זמין."""


# קוד סטטוס + קוד יציב + הודעה בטוחה לכל סוג שגיאה
ERROR_STATUS = {
    ApprovalPendingError: (409, "approval_pending", "This conversation is waiting for a decision."),
    ProviderUnavailableError: (503, "provider_unavailable", "The model provider could not serve this request."),
}

app = FastAPI()


@app.exception_handler(AppError)
async def handle(request, exc: AppError) -> JSONResponse:
    # לעולם לא מחזירים את str(exc): רק את ההודעה מהטבלה
    status, code, message = ERROR_STATUS.get(type(exc), (500, "internal_error", "Something went wrong."))
    return JSONResponse(status_code=status, content={"error": code, "message": message})


@app.get("/boom")
def boom():
    raise ProviderUnavailableError("secret internal detail 123")


r = TestClient(app).get("/boom")
print(r.status_code, r.json())    # 503, בלי "secret internal detail"
```

## SSE: למה ואיך (ה-API העדכני)

**SSE (Server-Sent Events)** הוא זרם חד-כיווני מהשרת לדפדפן (`text/event-stream`). מתאים לצ'אט: מראים צעדים ("מחפש משרות...") ואת כרטיס האישור בזמן אמת.

> **שונה מהקורס/מהמקובל:** FastAPI מגרסה 0.135 תומך ב-SSE **מובנה**: `from fastapi.sse import EventSourceResponse, ServerSentEvent`. הוא מוסיף keep-alive ו-headers (`Cache-Control: no-cache`, `X-Accel-Buffering: no`), ולכן **לא צריך** `StreamingResponse` ידני ולא `sse-starlette`. (קוד הקורס ממודול 7 הוא סינכרוני ללא SSE; זו תוספת של JobPilot.)

```mermaid
sequenceDiagram
    participant B as דפדפן
    participant D as Depends (בדיקות)
    participant R as route (generator)
    participant G as גרף
    B->>D: POST /api/chat
    D-->>B: 409 approval_pending (אם ממתין, לפני הזרם!)
    D->>R: מאושר
    R-->>B: event: start
    R->>G: astream(updates)
    G-->>R: node updates
    R-->>B: event: step
    G-->>R: __interrupt__
    R-->>B: event: interrupt (כרטיס אישור)
```

## דוגמה 2: זרם מלא עם `interrupt`, 409 והמשך (רץ)

```python run
# ex06: chat -> interrupt -> הודעה נוספת = 409 -> resume -> done
from examples import ex06_fastapi_sse as api

out = api.demo()
print("blocked status:", out["blocked"])
print("events 1:", [e for e, _ in api.parse_sse(out["first"])])
print("events 2:", [e for e, _ in api.parse_sse(out["second"])])
```

## המלכודת: `HTTPException` בתוך ה-generator מגיע מאוחר מדי

ברגע שה-generator התחיל לשלוח, כבר נשלחו `200` ו-headers. `raise HTTPException(409)` בתוכו לא יכול לשנות סטטוס. הפתרון: **כל הבדיקות (השיחה קיימת? ממתין אישור?) ב-`Depends`** שרץ **לפני** שהזרם מתחיל:

```python
# ex06 (שלד): בדיקה ב-dependency, לא בתוך הזרם
def chat_thread(body: ChatRequest) -> str:
    # אם יש אישור ממתין: 409 ולא מאבדים את הפעולה הממתינה
    if body.thread_id and is_pending(body.thread_id):
        raise HTTPException(status_code=409, detail="approval_pending")
    return body.thread_id or uuid.uuid4().hex[:8]

@app.post("/chat", response_class=EventSourceResponse)
async def chat(body: ChatRequest, thread_id: Annotated[str, Depends(chat_thread)]) -> AsyncIterable[ServerSentEvent]:
    async for event in stream_events({"message": body.message}, thread_id):
        yield event
```

## `def` או `async def`?

בקורס הנתיבים הם `def` רגיל כי `agent.invoke` חוסם, ו-FastAPI מריץ אותם ב-thread נפרד. ב-JobPilot **הכול אסינכרוני** (כלי MCP הם async בלבד, ראו [05](05-mcp-server-client-read-write.md)): `graph.astream`, `AsyncSqliteSaver`, ו-`async def` בנתיבים. אסור לערבב: קריאה חוסמת בתוך `async def` תקפיא את כל השרת.

## `lifespan`: עלייה מסודרת

בשרת האמיתי: בעלייה בודקים תצורה ← פותחים checkpointer ← פותחים את מתאם ה-MCP ← בונים גרף ← שומרים ב-`app.state`; בירידה סוגרים הכול.

```python
# שלד lifespan ל-JobPilot (verify against installed versions)
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()                     # נופל מיד אם התצורה שגויה
    check_config(settings)
    async with open_checkpointer(settings) as saver, MCPAdapter(mcp_config(settings)) as adapter:
        tools = await adapter.list_tools()
        app.state.graph = build_graph(tools, saver)
        yield                                     # השרת עובד
    # יציאה מה-with סוגרת את החיבורים
```

## מה שונה מהקורס

| נושא | קורס | JobPilot |
|---|---|---|
| נתיבים | `def` סינכרוני | `async def` מקצה לקצה |
| פלט | JSON אחד | SSE: `step` / `token` / `interrupt` / `citation` / `done` / `error` |
| אישור | `POST /threads/{id}/decisions` | `POST /api/threads/{id}/resume` (+ אותה טבלת 409) |
| בדיקות | `TestClient` | אותו דבר + `parse_sse` |

## מלכודות

1. בדיקות בתוך הזרם במקום ב-`Depends` (למעלה).
2. החזרת `str(exc)` ללקוח: דליפת פרטים פנימיים.
3. `/health` שקורא למודל: עלות ותלות מיותרת.
4. Rate limit וגבול גודל בקשה: חסרים ברירת מחדל; ראו סעיף 13 בפרומפט.
5. ללא `thread_id` יציב לא ניתן להמשיך אישור; ה-UI חייב לשמור אותו.

## בדיקה עצמית

- איזה קוד סטטוס חוזר כששולחים הודעה בזמן שמחכים לאישור? ולמה לא `400`?
- מה ההבדל בין `/health` ל-`/ready`?

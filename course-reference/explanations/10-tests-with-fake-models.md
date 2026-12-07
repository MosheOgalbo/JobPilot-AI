# 10 · בדיקות עם מודלים מזויפים (בלי מפתח ובלי רשת)

> קבצי קורס: [`tests/scripted_model.py`](../project/support_app_solution/tests/scripted_model.py), [`tests/conftest.py`](../project/support_app_solution/tests/conftest.py), [`tests/test_hitl.py`](../project/support_app_solution/tests/test_hitl.py), [`tests/test_reliability.py`](../project/support_app_solution/tests/test_reliability.py), [`tests/test_service.py`](../project/support_app_solution/tests/test_service.py), [`tests/test_api.py`](../project/support_app_solution/tests/test_api.py), [`tests/test_settings_and_provider.py`](../project/support_app_solution/tests/test_settings_and_provider.py), [`tests/test_read_only.py`](../project/support_app_solution/tests/test_read_only.py), [`guide/fake.py`](../guide/fake.py), [`cmdguide/fake.py`](../cmdguide/fake.py), [`app/offline_model.py`](../project/support_app_solution/app/offline_model.py)
> דוגמה: [`examples/fakes.py`](../../examples/fakes.py) ו-[`examples/tests/test_examples.py`](../../examples/tests/test_examples.py)
> מסמך רשמי: <https://docs.langchain.com/oss/python/langchain/test/unit-testing>

## הרעיון

בדיקת יחידה לא קוראת ל-API בתשלום, לא תלויה ברשת, ולא נותנת תשובה שונה בכל הרצה. לכן **מחליפים את המודל** ב"מודל מזויף": אובייקט שמחזיר תשובות קבועות לפי תסריט. הבדיקה מוכיחה את **ההתנהגות של האפליקציה סביב המודל** (ניתוב, אישורים, fallback, אימות), לא את איכות המודל. מדידת איכות היא תפקיד ה-evals ([09](09-observability-run-records-evals.md)).

מכאן שלושה כללים שהקורס חוזר עליהם:

1. המודל המזויף מסומן **"לא AI"**.
2. הבדיקה בוחנת **גרף/service/middleware אמיתיים**; רק המודל מוחלף.
3. **לעולם לא** בודקים ניסוח של מודל חי. בודקים מבנה, החלטות ותוצאות לוואי (`AUDIT_LOG` ריק או לא).

## הכלים: `ScriptedChatModel`, `FailingChatModel`

`GenericFakeChatModel` של LangChain **אין לו `bind_tools`**, ו-`create_agent` קורא לו. לכן יוצרים תת-מחלקה שמחזירה `self` (כמו בתיעוד הרשמי ובקורס). מוסיפים מונה קריאות, והודעה ברורה כשהתסריט נגמר.

```python run
# מודל מזויף עם תסריט: תשובות לפי הסדר, ומונה קריאות
from examples.fakes import scripted

model = scripted("first reply", "second reply")
print(model.invoke("a").content, "|", model.invoke("b").content, "| calls:", model.calls)

# התסריט נגמר => הודעת שגיאה ברורה, לא traceback ארוך של generator
try:
    model.invoke("c")
except AssertionError as e:
    print("ran out:", e)
```

```python run
# מודל שנכשל N פעמים ואז עונה: מדמה תקלה זמנית אצל הספק
from examples.fakes import FailingChatModel, FakeProviderError, scripted
from langchain_core.messages import AIMessage

flaky = FailingChatModel(messages=iter([AIMessage(content="recovered")]), fail_times=2, status_code=503)
for attempt in range(1, 4):
    try:
        print(attempt, "->", flaky.invoke("x").content)
    except FakeProviderError as e:
        # קוד הסטטוס הוא מה ש-should_retry_model בודק
        print(attempt, "-> error", e.status_code)
```

## איך נראית בדיקה (pytest) שמוכיחה שער אישור

בקורס (`test_hitl.py`): `make_service()` מריץ את הגרף האמיתי עם מודל מזויף שמציע עדכון כרטיס אחד, ו-`AUDIT_LOG` מראה אם הכתיבה קרתה בפועל:

```python
# מתוך test_hitl.py בקורס (שלד, לא רץ כאן): השער עובד
def test_write_request_pauses_with_its_arguments():
    service = make_service()                                    # גרף אמיתי + מודל מזויף
    paused = service.chat(ChatRequest(message="Update ticket T-901"))
    assert paused.status == "approval_required"                 # נעצר לאישור
    assert AUDIT_LOG == []                                      # עוד לא נכתב כלום

def test_reject_never_writes():
    service = make_service()
    paused = service.chat(ChatRequest(message="Update ticket T-901"))
    done = service.decide(paused.thread_id, DecisionRequest(decisions=[{"type": "reject"}]))
    assert done.status == "completed"
    assert AUDIT_LOG == []                                      # דחייה לא כותבת
```

ובדוגמה שלנו (רץ): אותם עקרונות על `ex03`, כולל "הפעלה מחדש" באמצע.

```python run
# הוכחות: approve כותב פעם אחת; reject לא כותב; לפני אישור לא נכתב כלום
import tempfile
from pathlib import Path
from examples import ex03_hitl_interrupt as ex03

ex03.DRAFTS.clear()
ex03.AUDIT.clear()
with tempfile.TemporaryDirectory() as tmp:
    db = Path(tmp) / "cp.sqlite"
    r1 = ex03.run_case(db, "t1", {"type": "approve"})
    r2 = ex03.run_case(db, "t2", {"type": "reject"})
print("approve  written_before:", r1["written_before"], "->", r1["result"])
print("reject   ->", r2["result"], "| total drafts:", len(ex03.DRAFTS))
```

## Fixtures אוטומטיים (מתוך `conftest.py` בקורס)

```python
# conftest.py (שלד): כל בדיקה מתחילה נקייה
@pytest.fixture(autouse=True)
def fresh_demo_data():
    reset_demo_state()          # גם מפתחות האידמפוטנטיות, לא רק AUDIT_LOG!
    yield
    reset_demo_state()

@pytest.fixture(autouse=True)
def no_run_files(monkeypatch):
    monkeypatch.setenv("RECORD_RUNS", "false")   # בדיקות לא כותבות קבצים
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
```

ההערה בקורס חשובה: ניקוי רק של `AUDIT_LOG` לא מספיק, כי **מפתחות האידמפוטנטיות** גורמים לכתיבה זהה בבדיקה מאוחרת להיות "no-op שקט".

## שכבות בדיקה ב-JobPilot

| תיקייה | מה בודקים | צריך |
|---|---|---|
| `tests/unit` | פונקציות טהורות: settings, i18n, routing, guardrails, approval token, chunking | כלום |
| `tests/graph` | גרף אמיתי + `ScriptedChatModel`: supervisor, apply_flow + HITL, critic loop | מודל מזויף |
| `tests/api` | `TestClient`: SSE, 409, health, i18n בשגיאות | מודל מזויף |
| `tests/integration` (`-m integration`) | Postgres ב-Docker, שרת MCP כתהליך stdio, e2e offline | Docker |

הוכחות חובה (סעיף 15 בפרומפט): כתיבה לא קורית לפני אישור · reject לא כותב · approve כותב פעם אחת · אישור שחזר/שונה נדחה · retry ואז fallback · 401 לא מנוסה · Critic נעצר אחרי `MAX_REWRITES` · אין כלי `send` · מפתחות he/en זהים.

## מה שונה מהקורס

- הקורס: `scripted_model.py` מותאם ל-`SupportAnswer`. אצלנו `examples/fakes.py` כללי יותר (`scripted`, `tool_call_message`, `FailingChatModel`).
- הקורס מבדיל `final(...)` (תשובה מובנית) מ-`calls(...)`; ב-JobPilot כל צומת עם `with_structured_output` מקבל JSON בתסריט (ראו ex02).

## מלכודות

1. **iterator שנגמר:** מודל מזויף חדש לכל בדיקה (fixture בהיקף פונקציה).
2. **בדיקות שתלויות בניסוח המודל.**
3. **הזרקת תקלה גלובלית שנשכחת:** `faults.inject` הוא context manager ומנקה את עצמו; אל תשאירו מצב.
4. **בדיקה עם `sleep` אמיתי:** מזריקים `clock` או `initial_delay=0`.
5. **בדיקה שמוכיחה רק שהמודל המזויף עובד:** ודאו שיש `assert` על תוצאת לוואי אמיתית (`AUDIT_LOG`, `DRAFTS`).

## בדיקה עצמית

- למה `bind_tools` מחזיר `self`?
- אילו בדיקות היו נכשלות אם `on_failure="error"` נשכח? (בדיקת ה-fallback.)
- ראו skill: [`write-tests-with-fake-model`](../../.agents/skills/write-tests-with-fake-model/SKILL.md).

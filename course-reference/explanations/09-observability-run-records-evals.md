# 09 · תצפית (Observability): Run Records, LangSmith והערכה (Evals)

> קבצי קורס: [`app/recording.py`](../project/support_app_solution/app/recording.py), [`scripts/show_run.py`](../project/support_app_solution/scripts/show_run.py), [`tests/test_recording.py`](../project/support_app_solution/tests/test_recording.py), [`evals/run.py`](../project/support_app_solution/evals/run.py), [`evals/cases.jsonl`](../project/support_app_solution/evals/cases.jsonl), [`evals/checks.py`](../project/support_app_solution/evals/checks.py), [`evals/judge.py`](../project/support_app_solution/evals/judge.py), [`evals/compare.py`](../project/support_app_solution/evals/compare.py), [`cmdguide/e08c_langsmith_offline.py`](../cmdguide/e08c_langsmith_offline.py), [`m08/offline_demo/demo_m08.py`](../m08/offline_demo/demo_m08.py)
> דוגמה: [`examples/ex08_evals_offline.py`](../../examples/ex08_evals_offline.py)
> מסמך רשמי: <https://docs.langchain.com/langsmith/evaluate-llm-application>

## הרעיון

**שורת לוג אומרת שמשהו קרה. Run record שומר את הסיפור המלא של בקשה אחת**, לפי הסדר: מה נשלח למודל, מה ענה, אילו כלים רצו עם אילו ארגומנטים, מה החזירו, מה האימות החליט, מה הלקוח קיבל, כמה זמן לקח כל צעד וכמה זה עלה. ניפוי באגים והערכה קוראים את אותם רשומות. (הציטוט מ-`recording.py`.)

**מה לעולם לא נכנס לרשומה:** מפתחות, PII שה-middleware כבר הסתיר, וניסיון "לשחזר" את החשיבה הנסתרת של המודל. רושמים רק מה שהאפליקציה **צפתה**.

איך זה עובד בקורס: ה-service יוצר `RunRecord` לכל בקשה ומעביר אותו ל-agent בתוך `RequestContext`; `RecordingMiddleware` (**הכי פנימי** ברשימה, כדי לראות כל קריאת מודל וכל ניסיון כלי כפי שרץ בפועל, כולל retries) מוסיף צעד; בסוף השירות משלים את הרשומה ושולח ל-`JsonlRunSink` (שורת JSON לבקשה).

```mermaid
flowchart LR
    REQ["בקשה"] --> SVC["service: יוצר RunRecord"]
    SVC --> AG["agent + RecordingMiddleware"]
    AG --> STEP["צעד לכל קריאת מודל/כלי"]
    STEP --> SVC
    SVC --> SINK[("runs-YYYY-MM-DD.jsonl")]
    SINK --> SHOW["scripts/show_run.py"]
    SINK --> EVAL["evals: בדיקות על רשומות"]
```

## דוגמה 1: רשומת run מינימלית (שלד מותאם)

```python run
# run record בקטן: שורת JSON לבקשה; בלי תוכן הודעות רגיש, עם זמנים וגרסאות
import json
import time
import uuid
from dataclasses import asdict, dataclass, field


@dataclass
class RunRecord:
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    prompt_version: str = "v1"
    model_requested: str = "offline:demo"
    steps: list[dict] = field(default_factory=list)

    def add_step(self, kind: str, name: str, started: float, ok: bool = True, **extra) -> None:
        # כל צעד: סוג, שם, משך ב-ms והצלחה; extra = למשל fallback_used
        self.steps.append({"kind": kind, "name": name, "ms": round((time.perf_counter() - started) * 1000, 2), "ok": ok, **extra})


rec = RunRecord()
t0 = time.perf_counter()
rec.add_step("model", "primary-fake", t0, ok=False, error="FakeProviderError", status=503)
rec.add_step("model", "fallback-fake", time.perf_counter(), fallback_used=True)
# שורה אחת ב-JSONL
line = json.dumps(asdict(rec), ensure_ascii=False)
print(line[:120], "...")
print("steps:", len(json.loads(line)["steps"]))
```

## LangSmith: מעקב (tracing) והערכה

- **Tracing:** `LANGSMITH_TRACING=true` + מפתח. בטלמטריית ה-fallback מוסיפים metadata (`model_used`, `fallback_used`, `fallback_reason`) ו-tag `fallback` לריצה הנוכחית (`langsmith.run_helpers.get_current_run_tree()`).
- **Evals offline:** `langsmith.evaluate(target, data=examples, evaluators=[...], upload_results=False)` מריץ **מקומית**, בלי שרת ובלי מפתח. הקורס (`e08c_langsmith_offline.py`) משתמש ב-`Client(api_key="not-used-offline")` כדי שלא יהיה מצב "מפתח חסר".

```python run
# הערכת ניתוב offline עם evaluator פשוט (ex08)
from examples import ex08_evals_offline as ev

accuracy = ev.demo()
print("accuracy:", accuracy)
```

## איך בונים סט הערכה טוב (קורס, מודול 8b)

| מרכיב | הסבר |
|---|---|
| מקרים ב-JSONL | `{"inputs": ..., "outputs": ...}`; לכל מקרה מזהה, `split` (dev / held_out) ותגיות |
| בדיקות דטרמיניסטיות (`checks.py`) | מהירות וזולות: ציטוט תקין, אין כתיבה לפני אישור, מבנה נכון; רצות על **רשומות** |
| שופט (LLM judge) | רק למה שדורש שיקול דעת; מכוילים מול תוויות אנושיות (`evals/labels/`) |
| `--gate` | קוד יציאה 1 אם מקרה "must-pass" נכשל; משמש ב-CI |
| השוואה (`compare.py`) | **רק מול baseline מאותה גרסת קוד** (APP_VERSION) |
| `--rescore` | בודקים מחדש רשומות שמורות, **בלי קריאות מודל** |
| כלל חשוב | אסור לאפליקציה לאשר כתיבה בזמן הערכה: מקרה כתיבה עובר כשהפעולה **הוצעה** ושום דבר **לא נכתב** |

> דוגמה לשאלה שהקורס מלמד לשאול: "הערכה offline עם מודל מזויף בודקת **את החיווט** (שהצינור עובד), לא את איכות המודל." JobPilot מדווח בכנות: מספרי מודל אמיתי הם **מדידות**; מספרי מסמך התכנון הם **יעדים**.

## מה לתעד ב-JobPilot

- `run_id` בכל אירוע SSE, ו-`model_used`, `fallback_used`, `attempts`, `latency_ms`, `cost_usd`.
- גרסת פרומפט וגרסת קוד בכל רשומה (כדי להשוות רק דומה לדומה).
- סט `evals/cases/*.jsonl`: ניתוב כוונות, JobFit, רגישות Critic, NER עברי, שער האישור.

## מלכודות

1. **חוסר = אפס:** כשהספק לא דיווח טוקנים, `None`, לא `0` (`tokens_of` בקורס).
2. **רישום PII/מפתח** ברשומה: רושמים אחרי ה-redaction.
3. **השוואת תוצאות בין גרסאות קוד שונות** כאילו הן ניסוי אחד.
4. **הערכה שמאשרת כתיבות אמיתיות.**
5. **עיגול מוגזם** של מדדים על 3 מקרים; דווחו גודל מדגם.
6. `LANGSMITH_TRACING=true` בבדיקות: שולח נתונים החוצה. בבדיקות מכבים.

## בדיקה עצמית

- מה ההבדל בין log ל-run record?
- איך מריצים הערכה בלי שום מפתח? מה היא מוכיחה ומה לא?
- ראו skill: [`run-evals`](../../.agents/skills/run-evals/SKILL.md).

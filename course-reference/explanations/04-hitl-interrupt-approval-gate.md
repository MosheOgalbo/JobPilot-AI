# 04 · אדם בלולאה (HITL): `interrupt`, checkpointer ושער אישורים

> קבצי קורס: [`cmdguide/e05c_command_send_interrupt.py`](../cmdguide/e05c_command_send_interrupt.py), [`cmdguide/e07b_offline_model_hitl.py`](../cmdguide/e07b_offline_model_hitl.py), [`app/agent.py`](../project/support_app_solution/app/agent.py) (`HumanInTheLoopMiddleware`), [`app/service.py`](../project/support_app_solution/app/service.py) (`decide`), [`tests/test_hitl.py`](../project/support_app_solution/tests/test_hitl.py)
> דוגמאות: [`examples/ex03_hitl_interrupt.py`](../../examples/ex03_hitl_interrupt.py), [`examples/approval_token.py`](../../examples/approval_token.py)
> מסמכים רשמיים: <https://docs.langchain.com/oss/python/langgraph/interrupts> · <https://docs.langchain.com/oss/python/langgraph/persistence> · <https://docs.langchain.com/oss/python/langchain/human-in-the-loop>

## הרעיון

סוכן שיכול לכתוב (לשלוח, למחוק, ליצור טיוטה) חייב נקודת עצירה שבה **אדם רואה בדיוק מה עומד לקרות ומחליט**: `approve` / `edit` / `reject`. הבעיה הטכנית: האדם עונה אחרי דקות או שעות, אולי אחרי שהשרת הופעל מחדש. לכן הגרף נעצר ב-`interrupt()`, **המצב נשמר ב-checkpointer**, וממשיכים עם `Command(resume=החלטה)` על אותו `thread_id`.

הקורס (מודול 6) מלמד לשאול "איפה האדם צריך להיות": לא בכל צעד (עייפות אישורים), אלא **רק לפני פעולה בלתי הפיכה או חיצונית**. זו בדיוק ההפרדה READ/WRITE ([05](05-mcp-server-client-read-write.md)).

```mermaid
sequenceDiagram
    participant U as משתמש (UI)
    participant A as API / service
    participant G as גרף LangGraph
    participant C as Checkpointer (SQLite)
    U->>A: "כתוב מייל ל-JFrog"
    A->>G: invoke(thread_id=T)
    G->>C: שומר מצב
    G-->>A: __interrupt__ (תצוגה מקדימה)
    A-->>U: כרטיס אישור (SSE: interrupt)
    Note over A,C: השרת יכול להיכבות ולעלות
    U->>A: approve / edit / reject
    A->>G: invoke(Command(resume=...), thread_id=T)
    G->>C: טוען מצב
    G-->>A: נכתבה טיוטה (או: לא נכתב כלום)
```

## דוגמה 1: `interrupt` + SQLite + הפעלה מחדש + שלוש החלטות

```python run
# דוגמה 03 במלואה: approve / reject / edit, עם "הפעלה מחדש" של השרת באמצע
from examples import ex03_hitl_interrupt as ex03

rows = ex03.demo()
# אחרי reject לא נכתב כלום; approve ו-edit כתבו פעם אחת כל אחד
print("drafts:", len(ex03.DRAFTS), "| rows:", len(rows))
```

מה קורה בפנים (שלד מקוצר מתוך [`ex03`](../../examples/ex03_hitl_interrupt.py)):

```python
def approve_draft(state):
    # בונים רק תצוגה מקדימה (בלי תופעות לוואי!)
    preview = {"tool": "gmail_create_draft", "args": state["proposed"], "allowed_decisions": ["approve", "edit", "reject"]}
    # עוצרים; הערך שחוזר הוא מה ש-UI שלח ב-Command(resume=...)
    decision = interrupt(preview)
    if decision["type"] == "edit":
        # עריכה: מאמתים מחדש עם Pydantic לפני שמאשרים (אסור לסמוך על ה-UI)
        edited = DraftArgs(**decision["args"]).model_dump()
        return {"decision": "edit", "proposed": edited}
    return {"decision": decision["type"]}
```

## הכלל החשוב ביותר: אחרי resume הצומת רץ מההתחלה

כש-`interrupt()` מחדש, LangGraph **מריץ שוב את כל הצומת מהשורה הראשונה**, ו-`interrupt()` מחזיר הפעם את ההחלטה. לכן **כל קוד לפני `interrupt()` חייב להיות בלי תופעות לוואי** (או אידמפוטנטי). הוכחה:

```python run
# קוד לפני interrupt רץ פעמיים: הוכחה
from typing_extensions import TypedDict
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

CALLS = {"before_interrupt": 0}


class S(TypedDict, total=False):
    answer: str


def node(state: S) -> dict:
    # BUG בכוונה: תופעת לוואי לפני interrupt
    CALLS["before_interrupt"] += 1
    decision = interrupt("approve?")
    return {"answer": str(decision)}


g = StateGraph(S)
g.add_node("n", node)
g.add_edge(START, "n")
g.add_edge("n", END)
graph = g.compile(checkpointer=InMemorySaver())
cfg = {"configurable": {"thread_id": "t1"}}
graph.invoke({}, cfg)                       # עוצר
graph.invoke(Command(resume="yes"), cfg)    # ממשיך: הצומת רץ שוב מההתחלה
print(CALLS)                                # {'before_interrupt': 2}
```

מכאן הכלל: חישוב תצוגה מקדימה לפני `interrupt` - כן; כתיבה ל-DB לפני `interrupt` - **אף פעם**. את הכתיבה עושים בצומת נפרד אחרי (`write_draft`), או שהיא אידמפוטנטית.

## Checkpointer ו-`thread_id`

- `InMemorySaver`: לבדיקות/דמו (נעלם עם התהליך). הקורס משתמש בו באפליקציה, עם `JsonPlusSerializer(allowed_msgpack_modules=[...])` כדי לא לפענח טיפוסים לא מוכרים.
- `SqliteSaver` / `AsyncSqliteSaver`: קובץ; שורד הפעלה מחדש. ב-JobPilot (מסמך התכנון): SQLite, **לא** Postgres.
- `thread_id` הוא המצביע לשיחה. מצב "ממתין לאישור" נקרא מ-`graph.get_state(cfg).interrupts`.
- אם אחרי `interrupt` מגיעה הודעת צ'אט חדשה לאותו thread: **409 `approval_pending`** (בקורס: `ApprovalPendingError`; בדוגמת ה-API: [08](08-fastapi-sse-api-layer.md)) ולא מאבדים את הפעולה הממתינה (`test_pending_chat_is_refused_without_losing_the_action`).

## שער אישור בשתי שכבות: `interrupt` בגרף + טוקן חתום בשרת

הגרף עוצר, אבל מה מונע מקוד אחר (או ממודל שהוזרק לו פרומפט) לקרוא ישירות לכלי הכתיבה? **שכבה שנייה:** השרת דורש `approval_id` חתום, שנוצר רק אחרי שהמשתמש לחץ approve, **קשור ל-hash של הארגומנטים המדויקים**, בעל תוקף קצר, ושימוש חד-פעמי.

```python run
# approval_token: חתום, פג תוקף, חד-פעמי, קשור לארגומנטים
from examples.approval_token import issue_approval, verify_approval

args = {"subject": "Backend Engineer", "body": "Hello JFrog team, I am applying..."}
used: set[str] = set()                        # בפרויקט: עמודת used_at בטבלת approvals
token = issue_approval("gmail_create_draft", args, ttl_seconds=60)

print("valid        :", verify_approval(token, "gmail_create_draft", args, used))                    # None = תקין
print("replay       :", verify_approval(token, "gmail_create_draft", args, used))                    # כבר נוצל
print("changed args :", verify_approval(issue_approval("gmail_create_draft", args), "gmail_create_draft", {**args, "body": "evil"}, set()))
print("garbage      :", verify_approval("not-a-token", "gmail_create_draft", args, set()))
```

הקורס מגיע לאותה מטרה בדרך פשוטה יותר (שכבה אחת): `HumanInTheLoopMiddleware(interrupt_on={tool.name: {'allowed_decisions': ['approve','reject']} for tool in WRITE_TOOLS})`, ו-READ מקבל `False`. ב-JobPilot משאירים גם את זה (**הגנה לעומק**) ומוסיפים את הטוקן.

```python
# מתוך agent.py בקורס (שלד): מדיניות נגזרת מהסיווג
interrupt_on = {tool.name: False for tool in READ_ONLY_TOOLS}
interrupt_on |= {tool.name: {"allowed_decisions": ["approve", "reject"]} for tool in WRITE_TOOLS}
HumanInTheLoopMiddleware(interrupt_on=interrupt_on, description_prefix="Support action pending approval")
```

## אידמפוטנטיות וביקורת (Audit)

- **אידמפוטנטיות:** אותה כתיבה פעמיים = פעם אחת. בקורס `note_key(ticket_id, note)` (hash של התוכן) ב-[`tools.py`](../project/support_app_solution/app/tools.py); בדוגמה: `idempotency_key(args)`. זה מגן מפני retry, מפני לחיצה כפולה, ומפני מודל שמציע שוב את אותה פעולה.
- **Audit:** כל החלטה וכל כתיבה (גם סירוב) נרשמות. בבדיקות `AUDIT_LOG` הוא ההוכחה "הכתיבה קרתה / לא קרתה".

## מה שונה מהקורס

- הקורס מסתמך על `HumanInTheLoopMiddleware` מעל `create_agent`; ב-JobPilot יש גרף ידני עם `interrupt` (הדוגמה) **וגם** middleware לכל `create_agent` שמקבל כלי כתיבה.
- הקורס מאפשר `approve`/`reject`; JobPilot מוסיף `edit` עם אימות מחדש.
- הטוקן החתום הוא תוספת של JobPilot (הקורס לא כולל).

## מלכודות

1. תופעת לוואי לפני `interrupt` (הוכחה למעלה).
2. סמיכה ב-UI: תמיד מאמתים מחדש `edit` בשרת.
3. אישור שחל על "הכול": האישור קשור לארגומנטים; שינוי ארגומנט ⇒ אישור חדש.
4. `interrupt` בלי checkpointer: שגיאה (אין איפה לשמור).
5. אישור שהמשתמש נתן לפעולה אחרת (ללא קשירה ל-hash): ראו טבלת approvals עם `args_hash`.
6. ריבוי interrupts במקביל באותו צומת: הסדר נשמר לפי האינדקס; החלטה אחת לכל interrupt.

## בדיקה עצמית

- אילו שלוש בדיקות מוכיחות שהשער עובד? (`reject` לא כותב; `approve` כותב בדיוק פעם; לפני האישור `AUDIT_LOG == []`.) ראו [`test_hitl.py`](../project/support_app_solution/tests/test_hitl.py).
- מה היה קורה אם `write_draft` היה חלק מאותו צומת של `interrupt` ורץ לפניו?

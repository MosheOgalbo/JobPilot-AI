# 03 · LangGraph: מצב (State), Supervisor ותת-גרפים

> קבצי קורס: [`guide/d2_state.py`](../guide/d2_state.py), [`guide/d3_agent_state.py`](../guide/d3_agent_state.py), [`guide/l4a_react_graph.py`](../guide/l4a_react_graph.py), [`guide/l4b_workflow.py`](../guide/l4b_workflow.py), [`guide/l5_multi_agent.py`](../guide/l5_multi_agent.py), [`cmdguide/e05a_graph_basics.py`](../cmdguide/e05a_graph_basics.py), [`cmdguide/e05c_command_send_interrupt.py`](../cmdguide/e05c_command_send_interrupt.py)
> דוגמה: [`examples/ex02_supervisor_subgraphs.py`](../../examples/ex02_supervisor_subgraphs.py)
> מסמכים רשמיים: <https://docs.langchain.com/oss/python/langgraph/use-subgraphs> · <https://docs.langchain.com/oss/python/langchain/multi-agent>

## הרעיון בחמש מילים: גרף, צמתים, מצב משותף

גרף LangGraph הוא **מכונת מצבים**: יש `State` משותף (מילון מוקלד), **צמתים** (פונקציות `state -> עדכון חלקי`) ו**קשתות** שמחליטות מי הבא. צומת לא מחזיר את כל המצב אלא רק מה שהוא משנה; **reducer** קובע איך עדכון מתמזג עם הקיים: ברירת המחדל "דורס", `add_messages` "מצרף הודעות", `operator.add` "מאחד רשימות".

למה גרף ולא לולאת `while` עם `if`: כל צעד נשמר ב-checkpointer (אפשר לעצור ולהמשיך, ראו [04](04-hitl-interrupt-approval-gate.md)), כל צומת נבדק לבד, והזרימה נראית ונבדקת (אפשר לצייר אותה).

## דוגמה 1: מצב עם reducers

```python run
# State עם reducers: add_messages לשיחה, operator.add לרשימת צעדים
import operator
from typing import Annotated
from typing_extensions import TypedDict
from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages


class State(TypedDict, total=False):
    # הודעות מצטברות (לא נדרסות)
    messages: Annotated[list[AnyMessage], add_messages]
    # צעדים: כל צומת מוסיף, operator.add מאחד רשימות
    steps: Annotated[list[str], operator.add]


g = StateGraph(State)
# כל צומת מחזיר רק את מה שהוא משנה
g.add_node("a", lambda s: {"steps": ["a"]})
g.add_node("b", lambda s: {"steps": ["b"]})
g.add_edge(START, "a")
g.add_edge("a", "b")
g.add_edge("b", END)
out = g.compile().invoke({"messages": [HumanMessage("hi")], "steps": []})
print(out["steps"])   # ['a', 'b'] ולא רק ['b']
```

## Supervisor: סיווג בקוד, ניתוב בפונקציה טהורה

ה-supervisor הוא **צומת אחד** שמסווג את ההודעה ל-`Intent` מובנה (Pydantic: `type`, `confidence`), ואחריו **פונקציית ניתוב טהורה** מחליטה לאן להמשיך. הפרדה זו קריטית: הפונקציה הטהורה נבדקת ביחידה **בלי מודל**, ו"סף ביטחון" (0.7) מעביר לשאלת הבהרה במקום לנחש.

```python run
# פונקציית הניתוב הטהורה מדוגמה 02, נבדקת בלי מודל
from examples.ex02_supervisor_subgraphs import Intent, route_by_intent

for intent in [Intent(type="apply", confidence=0.93), Intent(type="skills", confidence=0.88), Intent(type="links", confidence=0.41)]:
    # ביטחון נמוך => clarify; אחרת <type>_flow
    print(intent.type, intent.confidence, "->", route_by_intent({"intent": intent}))
# אין intent בכלל => clarify
print(route_by_intent({}))
```

הגרף המלא של הדוגמה (supervisor → תת-גרף או clarify → respond):

```mermaid
flowchart TD
    S([START]) --> SUP["supervisor<br/>(Intent + confidence)"]
    SUP -->|"confidence < 0.7"| CL["clarify"]
    SUP -->|apply| AF["apply_flow (subgraph)"]
    SUP -->|skills| SF["skills_flow"]
    SUP -->|links| LF["links_flow"]
    SUP -->|people| PF["people_flow"]
    CL --> R["respond"]
    AF --> R
    SF --> R
    LF --> R
    PF --> R
    R --> E([END])
```

הרצה של הדוגמה המלאה עם מודל מזויף שמחזיר JSON קבוע:

```python run
from langchain_core.messages import HumanMessage
from examples.fakes import scripted
from examples.ex02_supervisor_subgraphs import build_graph

# שלוש תשובות לפי הסדר: apply בביטחון גבוה, skills בביטחון גבוה, links בביטחון נמוך
model = scripted('{"type": "apply", "confidence": 0.93}', '{"type": "skills", "confidence": 0.88}', '{"type": "links", "confidence": 0.41}')
graph = build_graph(model)
for text in ["Find backend jobs at JFrog", "אילו פערים יש לי?", "hmm"]:
    out = graph.invoke({"messages": [HumanMessage(text)], "steps": []})
    print(out["steps"], "->", out["answer"])
```

## שתי דרכים לנתב: קשת מותנית או `Command(goto=...)`

| | `add_conditional_edges(node, fn, [...])` (בדוגמה שלנו) | `Command(goto=..., update=...)` (קורס: `l5_multi_agent.py`) |
|---|---|---|
| איפה הניתוב | בפונקציה נפרדת, **טהורה** | בתוך הצומת עצמו |
| מתאים ל | ניתוב לפי כללים ידועים; בדיקות יחידה קלות | handoff דינמי בין סוכנים ("רשת") |
| מראה בגרף | הקשתות גלויות בציור | הקשתות לא נראות ללא `Literal` בטיפוס ההחזרה |

בקורס `l5` ה-supervisor מחזיר `Command(goto=...)`, והסוכנים מחזירים `Command(goto="supervisor", update=...)` (handoff). ב-JobPilot בחרנו קשתות מותנות כי הניתוב הוא החלטה אחת שרוצים לבדוק.

```python run
# סגנון הקורס (l5): Command(goto) בלי קשתות מפורשות, בלי מודל אמיתי
from typing import Literal
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command


def supervisor(state: MessagesState) -> Command[Literal["worker", "__end__"]]:
    # כלל עצירה דטרמיניסטי: אחרי שהעובד ענה, מסיימים
    n_ai = sum(1 for m in state["messages"] if m.type == "ai")
    # goto בוחר את הצומת הבא
    return Command(goto="worker" if n_ai == 0 else END)


def worker(state: MessagesState) -> Command[Literal["supervisor"]]:
    # העובד מחזיר רק את התוצר ומעביר שליטה חזרה
    return Command(goto="supervisor", update={"messages": [("ai", "done")]})


b = StateGraph(MessagesState)
b.add_node("supervisor", supervisor)
b.add_node("worker", worker)
b.add_edge(START, "supervisor")
out = b.compile().invoke({"messages": [("user", "task")]})
print([m.type for m in out["messages"]])
```

## תת-גרפים (subgraphs) והמלכודת של ה-reducer

תת-גרף הוא גרף מקומפל שמשמש כצומת בגרף האב. הוא נותן **חלוקת אחריות**: `apply_flow` מכיר רק את התהליך שלו. אבל יש מלכודת שגילינו בעת כתיבת הדוגמה (langgraph 1.2.25): אם מוסיפים תת-גרף מקומפל ישירות כצומת והוא חולק עם האב שדה רשימה עם `operator.add`, **הרשימה של האב מצטרפת פעמיים**:

```python run
# המלכודת: תת-גרף ישיר + reducer של רשימה => כפילויות
import operator
from typing import Annotated
from typing_extensions import TypedDict
from langgraph.graph import END, START, StateGraph


class S(TypedDict):
    steps: Annotated[list[str], operator.add]


sub = StateGraph(S)
sub.add_node("a", lambda s: {"steps": ["a"]})
sub.add_edge(START, "a")
sub.add_edge("a", END)
compiled_sub = sub.compile()

parent = StateGraph(S)
parent.add_node("first", lambda s: {"steps": ["first"]})
parent.add_node("sub", compiled_sub)          # הוספה ישירה
parent.add_edge(START, "first")
parent.add_edge("first", "sub")
parent.add_edge("sub", END)
print(parent.compile().invoke({"steps": []}))   # ['first', 'first', 'a']  <- "first" כפול!
```

**הפתרון בדוגמה 02 (`as_node`):** עוטפים את התת-גרף בצומת שמפעיל אותו עם רשימה ריקה ומחזיר רק את החדש; או נותנים לתת-גרף סכמת פלט משלו.

```python run
# הפתרון: עוטפים את התת-גרף ומחזירים רק עדכונים חדשים
import operator
from typing import Annotated
from typing_extensions import TypedDict
from langgraph.graph import END, START, StateGraph


class S(TypedDict):
    steps: Annotated[list[str], operator.add]


sub = StateGraph(S)
sub.add_node("a", lambda s: {"steps": ["a"]})
sub.add_edge(START, "a")
sub.add_edge("a", END)
compiled_sub = sub.compile()


def as_node(subgraph):
    def node(state: S) -> dict:
        # מפעילים עם רשימה ריקה; מקבלים בחזרה רק מה שהתת-גרף הוסיף
        out = subgraph.invoke({"steps": []})
        return {"steps": out["steps"]}
    return node


parent = StateGraph(S)
parent.add_node("first", lambda s: {"steps": ["first"]})
parent.add_node("sub", as_node(compiled_sub))
parent.add_edge(START, "first")
parent.add_edge("first", "sub")
parent.add_edge("sub", END)
print(parent.compile().invoke({"steps": []}))   # ['first', 'a']
```

## Supervisor של הספרייה לעומת supervisor שבונים בעצמנו

חבילת `langgraph-supervisor` ממליצה היום (ב-README שלה) לבנות את הדפוס ישירות עם כלים או `StateGraph`. בנינו ידנית: שליטה מלאה, סף ביטחון, ותמיכה ב-`interrupt` (clarify). ראו [docs/VERIFIED-VERSIONS.md](../../docs/VERIFIED-VERSIONS.md).

## מה שונה מהקורס

- הקורס (`l5`) מנתב עם `Command`; ב-JobPilot ניתוב דטרמיניסטי עם קשתות מותנות ופונקציה טהורה.
- הקורס מדגים רשת (`demo-9`: planner/researcher/writer עם `MAX_HANDOFFS = 7`). ב-JobPilot אין רשת: ארבעה תהליכים ידועים.
- ההערה במחברת demo-9 חשובה: *"Prompt instruction ≠ enforced runtime limit"*: מגבלה שחייבת להתקיים נאכפת בקוד/middleware, לא בבקשה למודל.

## מלכודות

1. תת-גרף ישיר עם reducer של רשימה (ראו למעלה).
2. צומת שמחזיר את כל ה-State במקום עדכון חלקי: דורס עבודה של צמתים אחרים.
3. ניתוב בתוך הפרומפט ("אם X תקרא ל-Y") במקום בקוד: לא נבדק, לא יציב.
4. ביטחון נמוך שמנחש: תמיד `clarify`.
5. לולאות בלי חסם: קבעו `recursion_limit`, `MAX_REWRITES` ו-`MAX_HANDOFFS` ובדקו אותם.

## בדיקה עצמית

- מה יהיה `steps` אם מוחקים את `operator.add` מה-State? (כל צומת דורס את הקודם.)
- איפה בבדיקות נבדק ש-`route_by_intent` נותן `clarify` מתחת ל-0.7? (`test_examples.py`, בדיקת routing מפורמטרת.)

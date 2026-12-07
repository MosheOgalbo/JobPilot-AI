"""Example 03 - human approval before any WRITE: interrupt + SQLite checkpointer + approve/edit/reject.

Run:  python examples/ex03_hitl_interrupt.py      (no model at all: pure graph logic)

Shows: the graph pauses BEFORE the write, the state survives a "server restart" (new connection,
same SQLite file), resume with Command(resume=...) on the same thread_id, reject never writes,
edit re-validates, and every decision is audited.

Sources (adapted, not copied):
- Course: cmdguide/e05c_command_send_interrupt.py (interrupt, Command, SqliteSaver),
  project/support_app_solution/tests/test_hitl.py, app/tools.py (AUDIT_LOG, idempotency key)
- Official: https://docs.langchain.com/oss/python/langgraph/interrupts
  ("the node restarts from the beginning when resumed, so any code before the interrupt runs again")
- Official: https://docs.langchain.com/oss/python/langgraph/persistence
Verified against langgraph 1.2.25 + langgraph-checkpoint-sqlite 3.1.3 on 2026-12-06.
"""

from __future__ import annotations

import hashlib
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

# "מסד" בזיכרון לטיוטות שנכתבו, כדי שהדמו והבדיקות יראו אם הכתיבה קרתה
DRAFTS: dict[str, dict[str, str]] = {}
# יומן ביקורת: כל החלטה וכל כתיבה
AUDIT: list[dict[str, Any]] = []


class DraftArgs(BaseModel):
    """Arguments of the WRITE tool; also used to re-validate an edit."""

    # נושא המייל, לא ריק ולא ארוך מדי
    subject: str = Field(min_length=3, max_length=120)
    # גוף הטיוטה
    body: str = Field(min_length=10)


class State(TypedDict, total=False):
    """Workflow state persisted by the checkpointer."""

    # הארגומנטים המוצעים לכתיבה
    proposed: dict[str, str]
    # ההחלטה של המשתמש
    decision: Literal["approve", "edit", "reject"]
    # תוצאת הכתיבה (או דחייה)
    result: str


def idempotency_key(args: dict[str, str]) -> str:
    """Same arguments -> same key, so a repeated write is a no-op (course: note_key)."""
    # hash יציב של הארגומנטים
    return hashlib.sha256(repr(sorted(args.items())).encode()).hexdigest()[:12]


def gmail_create_draft(args: dict[str, str]) -> str:
    """The WRITE tool (draft only - there is no send tool). Idempotent."""
    # מחשבים מפתח אידמפוטנטיות
    key = idempotency_key(args)
    # כבר נכתב? לא כותבים פעמיים
    if key in DRAFTS:
        return f"draft {key} already exists"
    # כותבים את הטיוטה ורושמים ביומן
    DRAFTS[key] = args
    AUDIT.append({"tool": "gmail_create_draft", "outcome": "executed", "key": key})
    return f"draft {key} created"


def propose_draft(state: State) -> dict:
    """In the real app the Writer + Critic produce this; here it is fixed."""
    # טיוטה מוצעת קבועה לדוגמה
    return {"proposed": {"subject": "Backend Engineer - JobPilot demo", "body": "Hello, I am applying..."}}


def approve_draft(state: State) -> dict:
    """Pause and ask the human. Code BEFORE interrupt() re-runs on resume, so keep it side-effect free."""
    # בונים תצוגה מקדימה בלבד (בלי כתיבה!) - הקוד הזה ירוץ שוב כשנמשיך
    preview = {
        "type": "approve_draft",
        "tool": "gmail_create_draft",
        "args": state["proposed"],
        "allowed_decisions": ["approve", "edit", "reject"],
    }
    # עוצרים את הגרף; הערך שיוחזר הוא מה שהמשתמש שלח ב-Command(resume=...)
    decision: dict[str, Any] = interrupt(preview)
    # רושמים את ההחלטה ביומן
    AUDIT.append({"tool": "gmail_create_draft", "decision": decision["type"]})
    # עריכה: מאמתים מחדש עם Pydantic לפני שמאשרים
    if decision["type"] == "edit":
        edited = DraftArgs(**decision["args"]).model_dump()
        return {"decision": "edit", "proposed": edited}
    return {"decision": decision["type"]}


def route_after_approval(state: State) -> str:
    """approve/edit -> write; reject -> end without writing."""
    # דחייה מסיימת בלי לכתוב כלום
    return "write_draft" if state["decision"] in ("approve", "edit") else "rejected"


def write_draft(state: State) -> dict:
    """Runs ONLY after approval."""
    # כאן בלבד מתבצעת הכתיבה
    return {"result": gmail_create_draft(state["proposed"])}


def build_graph(checkpointer: SqliteSaver) -> CompiledStateGraph:
    """propose -> approve_draft [interrupt] -> write_draft | rejected."""
    # בונים את הגרף
    g = StateGraph(State)
    g.add_node("propose_draft", propose_draft)
    g.add_node("approve_draft", approve_draft)
    g.add_node("write_draft", write_draft)
    # צומת דחייה: רושם ביומן שלא נכתב כלום
    g.add_node("rejected", lambda s: {"result": "rejected - nothing was written"})
    g.add_edge(START, "propose_draft")
    g.add_edge("propose_draft", "approve_draft")
    g.add_conditional_edges("approve_draft", route_after_approval, ["write_draft", "rejected"])
    g.add_edge("write_draft", END)
    g.add_edge("rejected", END)
    # בלי checkpointer אין interrupt ואין המשך אחרי הפעלה מחדש
    return g.compile(checkpointer=checkpointer)


def open_saver(db_path: Path) -> SqliteSaver:
    """Open a SQLite checkpointer on a file (the project uses CHECKPOINT_DB_PATH)."""
    # check_same_thread=False כי שרת web עשוי לגשת מכמה threads
    return SqliteSaver(sqlite3.connect(db_path, check_same_thread=False))


def run_case(db_path: Path, thread_id: str, decision: dict[str, Any]) -> dict[str, Any]:
    """Start a thread, 'restart the server', then resume with a decision."""
    # הגדרת ה-thread: המצביע לשיחה השמורה
    cfg: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    # הרצה ראשונה: עוצרת ב-interrupt
    first = build_graph(open_saver(db_path)).invoke({}, cfg)
    # מה שה-interrupt שלח החוצה (זה מה שה-UI מציג בכרטיס האישור)
    pending = first["__interrupt__"][0].value
    # בדיקה: לפני האישור לא נכתב כלום
    written_before = len(DRAFTS)
    # "הפעלה מחדש של השרת": חיבור חדש לאותו קובץ SQLite
    graph = build_graph(open_saver(db_path))
    # ממשיכים מאותה נקודה עם ההחלטה
    final = graph.invoke(Command(resume=decision), cfg)
    return {"pending_tool": pending["tool"], "written_before": written_before, "result": final["result"]}


def demo() -> list[dict[str, Any]]:
    """approve, reject and edit, each on its own thread, with a restart in the middle."""
    # מתחילים ממצב נקי
    DRAFTS.clear()
    AUDIT.clear()
    # תיקייה זמנית לקובץ ה-checkpoints
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "checkpoints.sqlite"
        out = [
            run_case(db, "t-approve", {"type": "approve"}),
            run_case(db, "t-reject", {"type": "reject"}),
            run_case(
                db, "t-edit", {"type": "edit", "args": {"subject": "Edited subject", "body": "Edited body text."}}
            ),
        ]
    for row in out:
        print(row)
    print("drafts written:", len(DRAFTS), "| audit:", AUDIT)
    return out


if __name__ == "__main__":
    demo()

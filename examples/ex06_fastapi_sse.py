"""Example 06 - FastAPI Server-Sent Events: stream graph steps, surface an interrupt, resume on the same thread.

Run:  python examples/ex06_fastapi_sse.py              (drives the API with TestClient, prints the SSE stream)
      uvicorn examples.ex06_fastapi_sse:app --reload
      curl -N -X POST localhost:8000/chat -H 'content-type: application/json' -d '{"message":"hi"}'

Up to date (verified 2026-12-06): FastAPI >= 0.135 has native SSE (`fastapi.sse.EventSourceResponse`,
`ServerSentEvent`, keep-alive pings, no-cache headers) - no need for sse-starlette.

Sources (adapted, not copied):
- Course: project/support_app_solution/app/main.py (adapter, /health, thread state), app/service.py (chat/decide),
  tests/test_hitl.py (refuse a new chat while an approval is pending)
- Official: https://fastapi.tiangolo.com/tutorial/server-sent-events/  (FastAPI, MIT)
- Official: https://docs.langchain.com/oss/python/langgraph/interrupts  (interrupt surfaces as __interrupt__ in updates)
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterable
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel
from typing_extensions import TypedDict


class State(TypedDict, total=False):
    """Minimal state for the demo graph."""

    # הודעת המשתמש
    message: str
    # ההחלטה שהתקבלה באישור
    decision: str
    # תשובה סופית
    answer: str


class ChatRequest(BaseModel):
    """Body of POST /chat."""

    # טקסט ההודעה
    message: str
    # מזהה שיחה קיים, או None לשיחה חדשה
    thread_id: str | None = None


class ResumeRequest(BaseModel):
    """Body of POST /threads/{thread_id}/resume."""

    # ההחלטה של המשתמש בכרטיס האישור
    decision: Literal["approve", "reject"]


def build_graph() -> CompiledStateGraph:
    """plan -> approve [interrupt] -> finish."""
    # גרף קטן: תכנון, אישור, סיום
    g = StateGraph(State)
    g.add_node("plan", lambda s: {"answer": f"plan for: {s['message']}"})
    # עצירה לאישור; הערך החוזר הוא ההחלטה מ-Command(resume=...)
    g.add_node("approve", lambda s: {"decision": interrupt({"type": "approve_draft", "preview": s["answer"]})})
    g.add_node(
        "finish", lambda s: {"answer": "draft created" if s["decision"] == "approve" else "rejected, nothing written"}
    )
    g.add_edge(START, "plan")
    g.add_edge("plan", "approve")
    g.add_edge("approve", "finish")
    g.add_edge("finish", END)
    # InMemorySaver לדמו; בפרויקט: AsyncSqliteSaver על CHECKPOINT_DB_PATH
    return g.compile(checkpointer=InMemorySaver())


app = FastAPI(title="JobPilot SSE example")
# הגרף נבנה פעם אחת (בפרויקט: ב-lifespan ונשמר ב-app.state)
GRAPH = build_graph()


def cfg(thread_id: str) -> RunnableConfig:
    """LangGraph config for one thread."""
    # thread_id הוא המצביע לשיחה השמורה ב-checkpointer
    return {"configurable": {"thread_id": thread_id}}


async def stream_events(payload: Any, thread_id: str) -> AsyncIterable[ServerSentEvent]:
    """Translate LangGraph 'updates' into SSE events: step, interrupt, done."""
    # מתחילים: שולחים ללקוח את מזהה השיחה
    yield ServerSentEvent(data={"thread_id": thread_id}, event="start")
    # astream עם updates: עדכון אחד לכל צומת שסיים
    async for update in GRAPH.astream(payload, cfg(thread_id), stream_mode="updates"):
        for node, value in update.items():
            if node == "__interrupt__":
                # הגרף נעצר לאישור: שולחים את התצוגה המקדימה ל-UI
                yield ServerSentEvent(data=value[0].value, event="interrupt")
                return
            # צומת רגיל סיים: אירוע step
            yield ServerSentEvent(data={"node": node, "update": value}, event="step")
    # סיום רגיל
    yield ServerSentEvent(data={"thread_id": thread_id}, event="done")


def is_pending(thread_id: str) -> bool:
    """True if the thread is paused at an interrupt."""
    # snapshot.interrupts לא ריק => מחכים להחלטה
    return bool(GRAPH.get_state(cfg(thread_id)).interrupts)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe (never calls a model)."""
    return {"status": "ok"}


def chat_thread(body: ChatRequest) -> str:
    """Dependency: validate BEFORE streaming starts.

    Pitfall (seen when writing this example): raising HTTPException inside the SSE generator is too late -
    the 200 stream has already started. Dependencies run first, so they can still return 409.
    """
    # אם יש אישור ממתין: מסרבים (409) ולא מאבדים את הפעולה הממתינה
    if body.thread_id and is_pending(body.thread_id):
        raise HTTPException(status_code=409, detail="approval_pending")
    # שיחה חדשה מקבלת מזהה חדש
    return body.thread_id or uuid.uuid4().hex[:8]


def resumable_thread(thread_id: str) -> str:
    """Dependency: only a paused thread can be resumed."""
    # אין אישור ממתין => אין מה להמשיך
    if not is_pending(thread_id):
        raise HTTPException(status_code=409, detail="no_pending_approval")
    return thread_id


@app.post("/chat", response_class=EventSourceResponse)
async def chat(body: ChatRequest, thread_id: Annotated[str, Depends(chat_thread)]) -> AsyncIterable[ServerSentEvent]:
    """Start or continue a thread and stream its events."""
    # הבדיקות כבר עברו ב-dependency; כאן רק מזרימים
    async for event in stream_events({"message": body.message}, thread_id):
        yield event


@app.post("/threads/{thread_id}/resume", response_class=EventSourceResponse)
async def resume(
    body: ResumeRequest, thread_id: Annotated[str, Depends(resumable_thread)]
) -> AsyncIterable[ServerSentEvent]:
    """Resume a paused thread with the user's decision."""
    # ממשיכים את הגרף מאותה נקודה עם ההחלטה
    async for event in stream_events(Command(resume=body.decision), thread_id):
        yield event


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    """Parse an SSE body into (event, data) pairs - what a browser EventSource would give you."""
    import json

    events = []
    # כל אירוע מופרד בשורה ריקה
    for block in text.strip().split("\n\n"):
        # שדות event ו-data בכל בלוק
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "data" in fields:
            events.append((fields.get("event", "message"), json.loads(fields["data"])))
    return events


def demo() -> dict[str, str]:
    """Drive the API in-process: chat -> interrupt -> 409 on a new message -> resume -> done."""
    from fastapi.testclient import TestClient

    client = TestClient(app)
    # שלב 1: הודעה חדשה, הזרם נעצר ב-interrupt
    first = client.post("/chat", json={"message": "draft a letter to JFrog"}).text
    print(first)
    # שולפים את מזהה השיחה מאירוע ה-start
    thread_id = parse_sse(first)[0][1]["thread_id"]
    # שלב 2: הודעה נוספת על אותה שיחה בזמן המתנה => 409
    blocked = client.post("/chat", json={"message": "why?", "thread_id": thread_id})
    print("new message while pending ->", blocked.status_code, blocked.json())
    # שלב 3: אישור והמשך
    second = client.post(f"/threads/{thread_id}/resume", json={"decision": "approve"}).text
    print(second)
    return {"first": first, "blocked": str(blocked.status_code), "second": second}


if __name__ == "__main__":
    demo()

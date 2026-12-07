"""Hebrew normalization before classification. English skips this node."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from app.graph.nodes.common import deps, last_user_text, run_stamp
from app.graph.routing import route_entry
from app.graph.state import JobPilotState
from app.nlp.hebrew_nlp import analyze


def route_from_start(state: JobPilotState) -> str:
    """Pure entry: Hebrew and mixed text go through NLP first."""
    return route_entry(last_user_text(state))


def preprocess_hebrew(state: JobPilotState, config: RunnableConfig) -> dict[str, object]:
    """Analyze the user text. A provider failure still returns the raw text."""
    # הניתוח לא כותב למסד. כישלון נשאר תוצאה, לא חריגה
    result = analyze(last_user_text(state), settings=deps().settings)
    return {
        **run_stamp(state, config),
        "language": "he",
        "nlp_results": [result.model_dump()],
        "completed": ["preprocess_hebrew"],
    }

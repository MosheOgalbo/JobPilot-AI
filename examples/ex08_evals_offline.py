"""Example 08 - LangSmith-style evaluation that runs fully offline (no key, no upload).

Run:  python examples/ex08_evals_offline.py

Evaluators are plain functions (outputs, reference_outputs) -> bool. With LANGSMITH_API_KEY you would create a
dataset and call `langsmith.evaluate(target, data="jobpilot-intent", evaluators=[...])` to upload results.

Sources (adapted, not copied):
- Course: cmdguide/e08c_langsmith_offline.py, m08/08b/evaluation_tools_self_study.ipynb,
  project/support_app_solution/evals/run.py, evals/checks.py
- Official: https://docs.langchain.com/langsmith/evaluate-llm-application
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from typing import Any

# לא שולחים traces לשום מקום בדמו הזה
os.environ.setdefault("LANGSMITH_TRACING", "false")

from langsmith import Client, schemas
from langsmith.evaluation import evaluate

try:
    from examples.ex02_supervisor_subgraphs import Intent, route_by_intent
except ImportError:
    from ex02_supervisor_subgraphs import Intent, route_by_intent  # type: ignore[no-redef]

# מקרי בדיקה: קלט + פלט מצופה (בפרויקט: evals/cases/intent_routing.jsonl)
CASES: list[dict[str, dict[str, Any]]] = [
    {"inputs": {"type": "apply", "confidence": 0.9}, "outputs": {"route": "apply_flow"}},
    {"inputs": {"type": "skills", "confidence": 0.8}, "outputs": {"route": "skills_flow"}},
    {"inputs": {"type": "people", "confidence": 0.5}, "outputs": {"route": "clarify"}},
]


def target(inputs: dict) -> dict:
    """What we evaluate: the routing decision for a given (fake) supervisor output."""
    # בונים Intent מהקלט ומפעילים את פונקציית הניתוב האמיתית מדוגמה 02
    return {"route": route_by_intent({"intent": Intent(**inputs)})}


def route_ok(outputs: dict, reference_outputs: dict) -> bool:
    """Evaluator: did we route where the label says?"""
    # השוואה פשוטה לתווית
    return outputs["route"] == reference_outputs["route"]


def demo() -> float:
    """Run evaluate() locally and print the accuracy."""
    # הופכים את המקרים ל-Example מקומיים (בלי שרת)
    data = [
        schemas.Example(
            id=uuid.uuid4(),
            dataset_id=uuid.uuid4(),
            created_at=datetime.now(UTC),
            inputs=c["inputs"],
            outputs=c["outputs"],
        )
        for c in CASES
    ]
    # רשימת ה-evaluators (פונקציות רגילות)
    evaluators: list[Any] = [route_ok]
    # upload_results=False: הכול נשאר מקומי; Client "ריק" כמו במחברת הקורס
    results = evaluate(
        target,
        data=data,
        evaluators=evaluators,
        upload_results=False,
        max_concurrency=0,
        client=Client(api_key="not-used-offline"),
    )
    # אוספים ציונים
    scores = [bool(r["evaluation_results"]["results"][0].score) for r in results]
    accuracy = sum(scores) / len(scores)
    print("cases:", len(scores), "| passed:", sum(scores), f"| routing accuracy: {accuracy:.0%}")
    return accuracy


if __name__ == "__main__":
    demo()

# Examples — דוגמאות קוד קטנות שרצות בלי מפתח

<div dir="rtl">

כל קובץ כאן הוא דוגמה קטנה ועצמאית, עם הערות בעברית שורה אחרי שורה. הן **לא** הפרויקט עצמו. הן מראות ל-Cursor (ולך) איך נראה הדפוס הנכון לפי התיעוד העדכני. כל המודלים בדוגמאות **מזויפים (לא AI)**, ולכן אין צורך במפתח OpenAI.

</div>

| File | What it teaches |
|---|---|
| `fakes.py` | ScriptedChatModel / FailingChatModel test doubles (not AI) |
| `ex01_model_factory_fallback.py` | `create_model(settings, role)`, retry (transient only) → fallback model, telemetry; `with_retry().with_fallbacks()` for bare calls |
| `ex02_supervisor_subgraphs.py` | hand-built supervisor/router, Pydantic intent, pure routing, compiled subgraphs (+ the reducer-duplication pitfall) |
| `ex03_hitl_interrupt.py` | `interrupt` + SQLite checkpointer, approve/edit/reject, restart-and-resume, idempotent write, audit |
| `approval_token.py` | signed, expiring, single-use approval_id bound to the tool arguments |
| `ex04_mcp_server.py` + `ex04_mcp_read_write.py` | FastMCP server; `langchain.mcp.MCPAdapter` client; READ_ONLY_TOOLS vs WRITE_TOOLS; write refused without approval |
| `ex05_rag_chroma.py` | Chroma (cosine), stable evidence_id, idempotent ingest, threshold ⇒ `missing` |
| `ex06_fastapi_sse.py` | native FastAPI SSE (`fastapi.sse`), interrupt event, 409 while pending (validated in a dependency), resume |
| `ex07_i18n_hebrew.py` | language detection, he/en messages, RTL, prompt language directive, rule-based Hebrew prefix stripping |
| `ex08_evals_offline.py` | `langsmith.evaluate` fully offline with a plain-function evaluator |
| `tests/test_examples.py` | 31 pytest tests that prove all of the above (+ skills front-matter and sync) |

```bash
# from the kit root
python -m venv .venv && . .venv/bin/activate
pip install -r examples/requirements.lock.txt   # exact versions, verified in a fresh venv
python examples/ex01_model_factory_fallback.py
python -m pytest -q                 # 31 passed (verified 2026-12-06)
ruff check examples && mypy examples
```

Sources and licenses: see `SOURCES.md`. Versions: see `../docs/VERIFIED-VERSIONS.md`.

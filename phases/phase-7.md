# Phase 7 — Service, API, SSE, approval UI, i18n in the UI

Do **only this phase**. Core rule is already applied.

## Read first
1. `course-reference/explanations/08-fastapi-sse-api-layer.md`
2. `examples/ex06_fastapi_sse.py`
3. Course templates: `course-reference/project/support_app_solution/app/main.py`, `app/service.py`, `app/errors.py`, `tests/test_api.py`, `cmdguide/e07_settings_contracts_api.py`.
   FastAPI < 0.135 has no native SSE — we are on `fastapi==0.165.2`. Do **not** use `StreamingResponse` or `sse-starlette`.

## Service (`app/service.py`)
`JobPilotService.chat / resume / state` — no HTTP inside. Inject the compiled graph, checkpointer and tools (DI). `chat` starts a thread; `resume` takes `Command(resume=...)` on the same `thread_id`.

## API (`app/api/`)
- `create_app()` with `lifespan`: validate config → open checkpointer → start MCP client (load tools) → build graph → store in `app.state`. Dependencies via `Depends`.
- Endpoints: `POST /api/chat` (SSE), `POST /api/threads/{id}/resume` (SSE), `GET /api/threads/{id}`, `GET /api/audit`, `DELETE /api/profile/data` (privacy: wipe the user's Chroma docs + tracker rows — Extra E4), `GET /health` (liveness), `GET /ready` (DB + checkpointer + MCP + model config; **never calls a paid model** — Extra E12), `GET /` (static UI).
- SSE: `from fastapi.sse import EventSourceResponse, ServerSentEvent`. Keep-alive pings and no-cache / `X-Accel-Buffering: no` are built in. Events: `step` (node started/finished, translated label), `token`, `interrupt`, `citation`, `done`, `error`. Each event has `run_id`.
  **Validate everything (thread exists, approval pending → 409) in a `Depends` before the stream starts**: an `HTTPException` inside the generator comes too late (headers already sent).
- Error table: stable `code` (English) + `message` (translated) per `JobPilotError` subclass → HTTP status (course `errors.py` + `register_error_handlers`): validation 422, thread not found 404, approval pending 409, no pending approval 409, provider unavailable 503, configuration 500 (message without secrets), rate limit 429.
- Rate limit (Extra E8): in-memory token bucket per client IP on `/api/chat` and `/resume` (`RATE_LIMIT_PER_MINUTE`), unit-tested with a fake clock.
- Security: CORS allow-list from `CORS_ORIGINS`, request size limit, security headers, no stack traces to clients.

## Approval UI/API contract
- Chat stream emits an `interrupt` event, e.g. `{"type": "approve_draft", "thread_id": "...", "actions": [{"tool": "gmail_create_draft", "preview": "...", "args": {...}}, {"tool": "tracker_upsert", ...}], "allowed_decisions": ["approve","edit","reject"]}`.
- `POST /api/threads/{thread_id}/resume` body `{"decision": {"type": "approve" | "edit" | "reject", "args": {...}?, "value": "..."? }}` → `Command(resume=...)` and streams the rest.
- `GET /api/threads/{thread_id}` returns `status: completed | approval_required | clarification_required | error`, pending actions and messages (course: `thread_state` in `main.py`).

## UI (static page)
HTML + vanilla JS, RTL-aware. `<html lang>` and `dir` switch with the language toggle (`rtl` for Hebrew); CSS logical properties (`margin-inline-start`, `text-align: start`); `dir="auto"` on user bubbles; code, URLs and ids always `dir="ltr"`; Hebrew-capable font stack (e.g. `"Heebo", system-ui, sans-serif`).
Extra E22: focus management on the approval card, `aria-live` for streamed text, keyboard-operable buttons.

## Checklist
- [x] `service.py` and `api/*` (all endpoints, SSE, errors, rate limit, health/ready).
- [x] Static UI with RTL, language toggle, and the approval card.
- [x] API tests: SSE order, resume, 409 while pending, he/en errors, `/ready`, rate limit.

## Acceptance
Start `make run`, curl `/health`, `/ready`, and drive one chat through `curl -N` showing SSE events including an `interrupt` and the resume. A screenshot or textual description of the Hebrew RTL page is optional; state honestly if you could not open a browser.
**Show:** curl transcripts and pytest output.

Then **STOP** and wait for "Continue".

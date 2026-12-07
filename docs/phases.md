# Phase index

The build is split into `phases/phase-0.md` … `phases/phase-8.md`.
Do **one** phase per Agent chat: `Do phases/phase-N.md`. Stop after it is green.
Architecture decisions: `docs/decisions.md`.

| Phase | Builds |
|---|---|
| 0 | Repo skeleton, settings, env check, AI-tool files, toolchain proof |
| 1 | Model factory, retry/fallback, telemetry |
| 2 | Schemas, i18n, guardrails, Hebrew NLP, versioned prompts |
| 3 | Docker Postgres, repositories, idempotent seed |
| 4 | MCP server/client, READ/WRITE, approval tokens |
| 5 | RAG Evidence Bank |
| 6 | Supervisor + four subgraphs + HITL graph |
| 7 | Service, FastAPI, SSE, UI |
| 8 | Evals, smoke, demo, docs, extras checklist, final report |

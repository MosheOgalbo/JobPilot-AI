# Phase 4 — MCP server/client, READ vs WRITE, approval tokens

Do **only this phase**. Core rule is already applied.

## Read first
1. `course-reference/explanations/05-mcp-server-client-read-write.md`
2. `course-reference/explanations/04-hitl-interrupt-approval-gate.md` (token + later graph use)
3. `examples/ex04_mcp_server.py`, `examples/ex04_mcp_read_write.py`, `examples/approval_token.py`
4. Skills: `.agents/skills/add-an-mcp-server/SKILL.md`, `.agents/skills/add-a-new-tool/SKILL.md`
5. Course templates: `course-reference/cmdguide/mcp_fx_server.py`, `demo10/extras/mcp_tiny_server.py`, `cmdguide/e05g_mcp.py`, `project/support_app_solution/app/tools.py`, `tests/test_hitl.py`, `cmdguide/e07b_offline_model_hitl.py`.
   Course `from mcp.server.fastmcp import FastMCP` and `MultiServerMCPClient` are **outdated** — use the verified imports below.

## Tool classification — `app/mcp/registry.py` (single source of truth)

| Class | Tool (MCP name) | Source / notes | Failure policy |
|---|---|---|---|
| READ | `greenhouse_list_jobs`, `greenhouse_get_job` | Greenhouse Job Board API by board token, or `data/fixtures/jobs` when `JOBS_SOURCE=fixtures` | timeout 10 s, ≤3 attempts; unknown board → ask for a pasted job description |
| READ | `parse_job_description` | pasted text → `JobPosting` | validation error → ask the user to complete it |
| READ | `hebrew_nlp_analyze` | `hebrew_nlp.analyze` | next provider → raw text + `provider_status` |
| READ | `evidence_search` | Chroma; `content_and_artifact` (text for the model, ids/scores for the app). Stub ok until Phase 5 | nothing above threshold → requirement `missing` |
| READ | `web_search` | Exa, Tavily as backup | switch provider; partial results with a notice |
| READ | `validate_links` | HEAD then GET, 2xx/3xx, timeout 5 s | failed link filtered out |
| READ | `tracker_list` | list applications | — |
| WRITE | `gmail_create_draft` | **draft only** (`GMAIL_MODE=local_file` default, or Gmail API `users.drafts.create`) | needs `approval_id`; auth failure → save local draft |
| WRITE | `tracker_upsert` | Postgres `applications` (idempotent) | needs `approval_id`; transaction; error logged |
| WRITE | `outreach_save_draft` | stores an `OutreachDraft` as a local draft | needs `approval_id` |

```python
# app/mcp/registry.py
from typing import Final
READ_ONLY_TOOLS: Final[frozenset[str]] = frozenset({
    "greenhouse_list_jobs", "greenhouse_get_job", "parse_job_description",
    "hebrew_nlp_analyze", "evidence_search", "web_search", "validate_links", "tracker_list",
})
WRITE_TOOLS: Final[frozenset[str]] = frozenset({
    "gmail_create_draft", "tracker_upsert", "outreach_save_draft",
})
def tool_class(name: str) -> str:
    """Return 'read' or 'write'; unknown tools fail closed."""
    if name in READ_ONLY_TOOLS: return "read"
    if name in WRITE_TOOLS: return "write"
    raise UnknownToolError(name)
```

Adding a tool later: add it here first, add a test that proves its class, update this table, follow `add-a-new-tool`.

## Domain tools (`app/tools/`)
Pure functions — no MCP, no LangGraph imports: `greenhouse.py`, `job_parser.py`, `web_search.py`, `links.py`, `gmail_drafts.py`, `faults.py` (Extra E14: env/test hook to make a tool or model fail on purpose, including `timeout_after_write`). Provide `data/fixtures/jobs/*.json` (he + en, Greenhouse-shaped, fictional).

## MCP server (`app/mcp/server.py`)
- `from fastmcp import FastMCP` → `mcp = FastMCP("JobPilot-MCP")`; `@mcp.tool`, arguments typed with `Annotated[..., "description"]`, structured returns (`TypedDict`/Pydantic), failures via `fastmcp.exceptions.ToolError`. `mcp.run(transport="stdio", show_banner=False)`.
- Tools are thin wrappers over `app/tools/*` and `app/db/repositories/*`; no business logic in the MCP layer.
- On start the server checks that **every registered tool name is classified** and that **no name contains `send`**; otherwise it refuses to start.
- READ tools return web/job text **already wrapped** by `guardrails.untrusted.wrap(...)`.
- WRITE tools begin with `verify_and_consume_approval(...)` (below).

## MCP client (`app/mcp/client.py`)
- `from langchain.mcp import MCPAdapter` (beta, installed by `langchain[mcp]`). Do **not** install `langchain-mcp-adapters`.
- Config from `MCP_SERVER_COMMAND` / `MCP_SERVER_ARGS` (`{python}` → `sys.executable`): `{"mcpServers": {"jobpilot": {"command": cmd, "args": args}}}`, then `async with MCPAdapter(config) as adapter: tools = await adapter.list_tools()` (keep the adapter open for the app's lifetime in `lifespan`, Phase 7). Tests may pass the server object directly (`MCPAdapter(server.mcp)`, in-memory).
- Tool errors come back as tool-message text, not exceptions. With several servers, tool names may be prefixed — classify the final names.
- **MCP tools are async-only (`ainvoke`)**, so the graph, service and API are async end-to-end (`graph.ainvoke/astream`, `AsyncSqliteSaver`).
- `load_tools(settings) -> LoadedTools(read=[...], write=[...])` splits by `registry.tool_class`. READ tools get timeout (`TOOL_TIMEOUT_SECONDS`) + retry (`TOOL_MAX_RETRIES`, timeouts only) and a converter that turns exceptions into a clear tool message (course `app/agent.py`, `cmdguide/e08a_reliability.py`). **WRITE tools are never wrapped with retry.**
- Subgraph nodes receive only the READ tools. WRITE tools are reachable **only** via `approved_write_call` (implemented in Phase 6).

## Approval token (Extra E16) — `app/mcp/approval_token.py`
`verify_and_consume_approval(approval_id, tool_name, args)` checks: exists, signed with `APPROVAL_SECRET` (HMAC), not expired (`APPROVAL_TTL_SECONDS`), decision is approve/edit, **args hash matches**, not used before (atomic consume: `UPDATE approvals SET used_at = now() WHERE approval_id = ... AND used_at IS NULL RETURNING ...`). Failure → `ToolError` + audit row `refused`. Even a compromised prompt cannot write without a real approval.

**Idempotency:** WRITE tools compute a key (course: `note_key` in `tools.py`), e.g. `sha256(job_id|draft_hash)`. A repeated call returns "already done" and writes nothing twice (`applications.idempotency_key UNIQUE`). After a timeout *after* a write, a manual retry is safe (`faults.timeout_after_write`).

**Audit:** every executed, refused, duplicate or failed write with `run_id`, `thread_id`, `tool_name`, `approval_id`, outcome and a **PII-redacted** detail. Exposed later at `GET /api/audit`.

The graph-level `approved_write_call` (interrupt → issue token → `ainvoke`) is Phase 6. Ship `issue_approval()` here so that layer can call it.

## Checklist
- [ ] Pure `tools/*` + fixture jobs.
- [ ] `registry.py`, `read_tools.py`, `write_tools.py`, `approval_token.py`, `server.py`, `client.py`.
- [ ] Tests: registry (every tool classified, none named `send`); approval token (valid, expired, reused, wrong args, forged).

## Acceptance
Integration test over **real stdio MCP**: a READ tool returns data; a WRITE tool without `approval_id` is **refused** and logged in `audit_log`; with a valid id it executes once and a second identical call is a no-op.
**Show:** discovered tools with their class, and the pytest output.

Then **STOP** and wait for "Continue".

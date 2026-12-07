---
name: add-a-new-tool
description: Add a new MCP tool to JobPilot and classify it READ or WRITE. Use whenever a tool is created, renamed or changes data; WRITE tools must go through user approval (HITL) and a signed approval_id.
---
# Add a new tool (READ vs WRITE + HITL)

Reference code: `examples/ex04_mcp_server.py`, `examples/ex04_mcp_read_write.py`, `examples/approval_token.py`, `examples/ex03_hitl_interrupt.py`.

## Decide the class first
- **READ** = no side effects (search, fetch, analyze, list). Runs freely; may be retried on timeout.
- **WRITE** = creates/changes/deletes anything (draft, DB row, file). Needs approval. Never auto-retried.
- If unsure, it is WRITE. A name containing `send` is forbidden (there is no send tool in JobPilot).

## Steps
1. Pure domain function in `app/tools/<area>.py` (typed, docstring, Hebrew line comments, no MCP/LangGraph imports).
2. MCP wrapper in `app/mcp/read_tools.py` or `app/mcp/write_tools.py` with `@mcp.tool` (from `fastmcp`), `Annotated[...]` arg descriptions, structured return, `ToolError` for controlled failures.
3. WRITE only: first line of the wrapper calls `verify_and_consume_approval(approval_id, tool_name, args)`; compute an idempotency key; write an `audit_log` row for executed/refused/duplicate.
4. Add the name to `READ_ONLY_TOOLS` or `WRITE_TOOLS` in `app/mcp/registry.py` (the server refuses to start with an unclassified tool).
5. Graph side: READ tools are given to nodes; WRITE tools are reachable only through `approved_write_call` (interrupt -> approve/edit/reject -> issue approval -> call).
6. Untrusted text returned by a READ tool is wrapped with `guardrails.untrusted.wrap()`.
7. Tests (no key, no network): classification test; READ works; WRITE without approval refused; with approval executes once; replay refused; tampered args refused; reject writes nothing.
8. Update the READ/WRITE table in `AGENTS.md` (a docs-in-sync test checks it).

## Done when
`make lint test` green and the pytest output shows the new tool's tests PASSED.

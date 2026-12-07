# Verified against docs on 2026-12-06

How this was checked: latest versions read from PyPI (`https://pypi.org/pypi/<pkg>/json`), APIs read from the official
docs below and confirmed by importing/introspecting the installed packages, then exercised by `examples/` and its
31 offline tests (fresh venv from `examples/requirements.lock.txt`, Python 3.13). Context7 was attempted but returned
"Monthly quota exceeded", so it was **not** used.

## Versions

| Package | Version | Notes |
|---|---|---|
| langchain (`[mcp]` extra) | 1.5.2 | `create_agent`, middleware, `init_chat_model`, `langchain.mcp.MCPAdapter` (beta) |
| langchain-core | 1.9.1 | `with_retry`, `with_fallbacks`, `GenericFakeChatModel` |
| langgraph | 1.2.25 | `StateGraph`, `interrupt`, `Command`, `InMemorySaver` |
| langgraph-checkpoint-sqlite | 3.1.3 | `SqliteSaver` / `AsyncSqliteSaver` |
| langchain-openai | 1.8.7 | provider package for `openai:` models |
| fastmcp | 4.2.7 | MCP server framework (`from fastmcp import FastMCP`) |
| mcp | 2.3.0 | pulled in by `langchain[mcp]`; `mcp.server.fastmcp` no longer exists (renamed `MCPServer`) |
| langchain-mcp-adapters | 0.3.2 | **not used**: requires `mcp<2`, conflicts with `langchain[mcp]`; docs give a migration guide |
| chromadb | 1.5.9 | local persistent vector store |
| langchain-chroma | 1.2.0 | `Chroma` vector store |
| langchain-text-splitters | 1.2.0 | |
| langsmith | 0.16.9 | `evaluate(..., upload_results=False)` offline |
| fastapi | 0.165.2 | native SSE `fastapi.sse.EventSourceResponse` / `ServerSentEvent` (since 0.135) |
| uvicorn | 0.55.0 | |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | |
| httpx | 0.29.0 | |
| aiosqlite | 0.22.1 | |
| sqlalchemy / psycopg | 2.1.10 / 3.3.9 | real project only (pilot Postgres) |
| pytest / pytest-asyncio | 9.2.0 / 1.5.0 | |
| ruff / mypy / pre-commit | 0.17.6 / 2.4.1 / 4.7.0 | |
| pre-commit hook revs | ruff-pre-commit v0.17.6 · mirrors-mypy v2.4.1 · gitleaks v8.30.1 · pre-commit-hooks v6.0.0 | tags confirmed with `git ls-remote` on 2026-12-07 |
| postgres image | 16-alpine | compose YAML validated only (no Docker on the build box) |

## Changes versus older course snippets

| Topic | Old (course / older docs) | Current (verified) | Doc |
|---|---|---|---|
| MCP client | `langchain_mcp_adapters.client.MultiServerMCPClient` | `from langchain.mcp import MCPAdapter` (`async with`, `await list_tools()`) | https://docs.langchain.com/oss/python/langchain/mcp · https://docs.langchain.com/oss/python/migrate/langchain-mcp-adapters |
| MCP server | `from mcp.server.fastmcp import FastMCP` | `from fastmcp import FastMCP`; `@mcp.tool`; `ToolError` | https://gofastmcp.com/servers/tools · https://py.sdk.modelcontextprotocol.io/v2/migration/ |
| Retry middleware | `ModelRetryMiddleware(max_retries=…)` | also set `on_failure="error"` or the fallback never runs (default `"continue"` turns the error into a message) | https://docs.langchain.com/oss/python/langchain/middleware/built-in |
| Middleware order | – | `[ModelFallbackMiddleware, ModelRetryMiddleware, telemetry]` (fallback outermost) | same |
| SSE | `StreamingResponse(media_type="text/event-stream")` or `sse-starlette` | `fastapi.sse.EventSourceResponse` (keep-alive, no-cache headers built in); validate in a dependency, not inside the generator | https://fastapi.tiangolo.com/tutorial/server-sent-events/ |
| Supervisor | `langgraph-supervisor` package | build the supervisor yourself (tools or `StateGraph`); package README recommends it | https://docs.langchain.com/oss/python/langchain/supervisor · https://github.com/langchain-ai/langgraph-supervisor-py |
| Interrupt resume | – | the node restarts from the top on resume ⇒ no side effects before `interrupt()` | https://docs.langchain.com/oss/python/langgraph/interrupts |
| Subgraph + list reducer | add compiled subgraph as node | wrap or give it its own output schema, else `operator.add` items duplicate | https://docs.langchain.com/oss/python/langgraph/use-subgraphs |
| Fake models | `FakeListChatModel` | `GenericFakeChatModel` subclass with `bind_tools` returning self | https://docs.langchain.com/oss/python/langchain/test/unit-testing |

## Other docs checked (HTTP 200 on 2026-12-06)

- https://docs.langchain.com/oss/python/langgraph/persistence
- https://docs.langchain.com/oss/python/langchain/models
- https://docs.langchain.com/oss/python/langchain/human-in-the-loop
- https://docs.langchain.com/oss/python/langchain/multi-agent
- https://docs.langchain.com/oss/python/integrations/vectorstores/chroma
- https://docs.langchain.com/langsmith/evaluate-llm-application
- https://docs.pydantic.dev/latest/concepts/pydantic_settings/
- https://docs.trychroma.com/docs/overview/introduction
- https://docs.astral.sh/ruff/
- https://agentskills.io/specification · https://cursor.com/docs/context/skills · https://cursor.com/docs/context/rules
- https://code.claude.com/docs/en/skills · https://code.claude.com/docs/en/memory
- https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions · https://agents.md

## Not verified here

- Live OpenAI calls (no key used; all examples use scripted fakes).
- Docker / Postgres runtime (no Docker on the build box): YAML parsed only.
- `langchain.mcp` is marked **beta**; re-check the API on upgrade.

## course-reference/

`course-reference/` holds read-only course material and Hebrew explanations (`explanations/`). Python snippets in the explanations marked `python run` were executed against the pinned versions; the other snippets were syntax-checked; all mermaid diagrams were rendered with mermaid-cli; relative links were checked (2026-12-07).

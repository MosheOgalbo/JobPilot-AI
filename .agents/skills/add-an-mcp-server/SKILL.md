---
name: add-an-mcp-server
description: Create or connect an MCP server for JobPilot (FastMCP server + LangChain MCPAdapter client over stdio, in-memory for tests). Use when adding a server, changing transports, or upgrading mcp/fastmcp/langchain-mcp versions.
---
# Add / connect an MCP server

Reference code: `examples/ex04_mcp_server.py`, `examples/ex04_mcp_read_write.py`, tests in `examples/tests/test_examples.py`.
Docs: https://docs.langchain.com/oss/python/langchain/mcp , https://gofastmcp.com/servers/tools ,
https://py.sdk.modelcontextprotocol.io/v2/migration/

## Versions (verified 2026-12-06)
- Client: `langchain[mcp]` -> `from langchain.mcp import MCPAdapter` (beta, replaces `langchain-mcp-adapters`/`MultiServerMCPClient`).
- Server: `from fastmcp import FastMCP` (installed by `langchain[mcp]`). In `mcp` 2.x the SDK class was renamed
  `MCPServer` (`mcp.server.mcpserver`); `from mcp.server.fastmcp import FastMCP` (course code) needs `mcp<2`.
- Do not install `langchain-mcp-adapters` 0.3.x in the same env: it requires `mcp<2`.

## Steps
1. Server module `app/mcp/server.py`: `mcp = FastMCP("JobPilot-MCP")`, tools via `@mcp.tool`, `mcp.run(transport="stdio", show_banner=False)`.
2. Client `app/mcp/client.py`: `async with MCPAdapter(target) as adapter: tools = await adapter.list_tools()`.
   - stdio module: `{"mcpServers": {"jobpilot": {"command": sys.executable, "args": ["-m", "app.mcp.server"]}}}`
   - tests: `MCPAdapter(server.mcp)` (in-process, no subprocess).
   - With several servers in one MCPConfig, tool names may be prefixed by server name: classify the final names.
3. MCP tools are async: use `ainvoke`, async graph, async service.
4. Split tools with the registry (READ/WRITE), fail closed on unknown names; see skill `add-a-new-tool`.
5. Tests: in-memory listing + classification, one stdio integration test (`-m integration`).

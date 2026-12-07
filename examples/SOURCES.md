# Sources for the examples

Every example is a small, original teaching piece. It adapts ideas and API usage from the course and from official,
permissively licensed documentation and projects; no large blocks were copied. Course files are referenced by their
path in the Naya College course folder; the same paths resolve under `course-reference/` inside the kit (e.g. `cmdguide/e05g_mcp.py` -> `course-reference/cmdguide/e05g_mcp.py`). Hebrew explanations per topic: `course-reference/explanations/`.

| Example | Course files (Naya College, AI_ENG_07_26) | Official docs / open-source references (license) |
|---|---|---|
| `fakes.py` | `project/support_app_solution/tests/scripted_model.py`, `guide/fake.py` | https://docs.langchain.com/oss/python/langchain/test/unit-testing (LangChain docs, MIT) |
| `ex01_model_factory_fallback.py` | `project/support_app_solution/app/agent.py` (`create_model`, `provider_error`), `app/settings.py`, `agentic-ai-langchain-agent-middleware.ipynb`, `m08/08a/reliable_llm_applications.ipynb` | https://docs.langchain.com/oss/python/langchain/middleware/built-in · https://docs.langchain.com/oss/python/langchain/models · https://docs.pydantic.dev/latest/concepts/pydantic_settings/ (MIT) |
| `ex02_supervisor_subgraphs.py` | `guide/l5_multi_agent.py`, `cmdguide/e05a_graph_basics.py`, `cmdguide/e05e_structured_output.py`, `demo-9-multi-network.ipynb` | https://docs.langchain.com/oss/python/langgraph/use-subgraphs · https://docs.langchain.com/oss/python/langchain/multi-agent · https://github.com/langchain-ai/langgraph-supervisor-py README (MIT) |
| `ex03_hitl_interrupt.py` | `cmdguide/e05c_command_send_interrupt.py`, `project/support_app_solution/tests/test_hitl.py`, `app/tools.py` | https://docs.langchain.com/oss/python/langgraph/interrupts · https://docs.langchain.com/oss/python/langgraph/persistence (LangGraph, MIT) |
| `approval_token.py` | `project/support_app_solution/app/tools.py` (idempotency key) | https://docs.python.org/3/library/hmac.html (PSF) |
| `ex04_mcp_server.py` | `cmdguide/mcp_fx_server.py`, `demo10/extras/mcp_tiny_server.py` | https://gofastmcp.com/servers/tools · https://github.com/PrefectHQ/fastmcp (Apache-2.0) · https://py.sdk.modelcontextprotocol.io/v2/migration/ · https://github.com/modelcontextprotocol/python-sdk (MIT) |
| `ex04_mcp_read_write.py` | `cmdguide/e05g_mcp.py`, `project/support_app_solution/app/tools.py` (READ/WRITE lists), `course_scan/06/exercises/02_tool_permission_matrix.ipynb` | https://docs.langchain.com/oss/python/langchain/mcp · https://docs.langchain.com/oss/python/migrate/langchain-mcp-adapters |
| `ex05_rag_chroma.py` | `course_scan/04/rag-demo-4-vector-store-chromadb.ipynb`, `course_scan/04/rag-demo-6-putting-it-all-together.ipynb`, `m06/rag_load_utils.py` | https://docs.langchain.com/oss/python/integrations/vectorstores/chroma · https://docs.trychroma.com/docs/overview/introduction (Chroma, Apache-2.0) |
| `ex06_fastapi_sse.py` | `project/support_app_solution/app/main.py`, `app/service.py`, `tests/test_hitl.py` | https://fastapi.tiangolo.com/tutorial/server-sent-events/ (FastAPI, MIT) |
| `ex07_i18n_hebrew.py` | Design doc v1.1 chapter 11 | https://en.wikipedia.org/wiki/Hebrew_(Unicode_block) · https://www.w3.org/International/questions/qa-html-dir |
| `ex08_evals_offline.py` | `cmdguide/e08c_langsmith_offline.py`, `m08/08b/evaluation_tools_self_study.ipynb`, `project/support_app_solution/evals/run.py` | https://docs.langchain.com/langsmith/evaluate-llm-application |
| `tests/test_examples.py` | `project/support_app_solution/tests/*` | https://docs.langchain.com/oss/python/langchain/test/unit-testing |

Reference project templates consulted for structure (not copied): https://github.com/langchain-ai/react-agent and
https://github.com/langchain-ai/new-langgraph-project (both MIT) - `src/` package, graph built in one module,
tests split into unit/integration.

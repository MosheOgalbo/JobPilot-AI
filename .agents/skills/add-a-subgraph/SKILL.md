---
name: add-a-subgraph
description: Add or change a LangGraph subgraph/flow (apply, skills, links, people or a new one) under the JobPilot supervisor, with pure routing functions, interrupts for approvals and tests with a scripted model.
---
# Add a subgraph to the supervisor

Reference code: `examples/ex02_supervisor_subgraphs.py` (router + subgraphs), `examples/ex03_hitl_interrupt.py` (interrupt + checkpointer).
Docs: https://docs.langchain.com/oss/python/langgraph/use-subgraphs , https://docs.langchain.com/oss/python/langgraph/interrupts

## Rules
- Build the supervisor ourselves with `StateGraph` (the `langgraph-supervisor` package README now recommends the manual pattern).
- Nodes are small functions `state -> dict update`. Models come from `app/llm/factory.py`, never built inside a node.
- Routing functions are pure (`route_by_intent`, `route_after_critic`) and unit-tested without a model.
- **Pitfall:** adding a compiled subgraph directly as a node returns its whole final state; with list reducers (`operator.add`) items get duplicated. Either give the subgraph a distinct output schema or invoke it from a wrapper node that returns only new updates (see `as_node` in example 02).
- **Pitfall:** on resume, the node containing `interrupt()` restarts from its first line. Keep code before `interrupt()` side-effect free.
- Approvals use `interrupt({...preview...})` and resume with `Command(resume=decision)` on the same `thread_id`.

## Steps
1. Add the Pydantic output schema in `app/schemas/`.
2. Create `app/graph/subgraphs/<name>_flow.py` with `build_<name>_flow(...) -> CompiledStateGraph`.
3. Register it in `app/graph/builder.py` and extend the `Intent.type` literal + `route_by_intent`.
4. Prompts: `app/prompts/v1/<node>.{en,he}.md` (new version folder if changing an existing prompt).
5. Tests in `tests/graph/`: routing, happy path with `ScriptedChatModel`, every interrupt, reject path, limits.

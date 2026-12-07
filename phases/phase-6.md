# Phase 6 — The graph: supervisor, apply_flow with HITL, then skills / links / people

Do **only this phase**. Core rule is already applied.

## Read first
1. `course-reference/explanations/03-langgraph-state-supervisor-subgraphs.md`
2. `course-reference/explanations/04-hitl-interrupt-approval-gate.md` (graph side; tokens already exist from Phase 4)
3. `examples/ex02_supervisor_subgraphs.py`, `examples/ex03_hitl_interrupt.py`
4. Skill: `.agents/skills/add-a-subgraph/SKILL.md`
5. Course templates: `course-reference/guide/l5_multi_agent.py`, `cmdguide/e05a_graph_basics.py`, `cmdguide/e05c_command_send_interrupt.py`, `project/support_app_solution/tests/test_hitl.py`.
   Do **not** use the `langgraph-supervisor` package (its README now recommends building the supervisor yourself).

## State and assembly
- `JobPilotState(TypedDict)`: `messages` (reducer `add_messages`), `language`, `intent`, `profile_id`, `jobs`, `job_fits`, `selected_job_id`, `draft`, `critic_report`, `rewrite_count`, `skill_plan`, `links`, `outreach`, `nlp_results`, `approvals`, `errors`, `run_id`. Use reducers (`operator.add`) for list fields written by several nodes.
- **Verified pitfalls:** (a) a compiled subgraph added as a node returns its full final state, so list fields with `operator.add` get duplicated — wrap the subgraph in a node that returns only the new items, or give it its own output schema (see `ex02`); (b) on resume, the node that called `interrupt()` re-runs **from its first line**, so nothing before `interrupt()` may have side effects (see `ex03`).
- **Top graph:** `START → preprocess_hebrew (only if Hebrew detected) → supervisor → {clarify | apply_flow | skills_flow | links_flow | people_flow} → respond → END`. `clarify` = `interrupt` with a question, then back to `supervisor`. Routing is a pure function `route_by_intent(state) -> str` (unit tested without a model).
- Build the supervisor yourself with `StateGraph` + structured `Intent`. Confidence below `INTENT_CONFIDENCE_THRESHOLD` (0.7) → clarify.
- Nodes are small functions taking `state` and returning an update dict. The graph is assembled in `builder.py` only.
- Model roles: `light` for Supervisor and Critic, `main` for Fit Analyst / Writer / Skill Planner.
- Structured outputs via `call_structured` (Phase 1).
- **Limits (`app/graph/limits.py`, Extra E7):** model-call budget (`MAX_MODEL_CALLS`), deadline (`REQUEST_DEADLINE_SECONDS`), cost cap (`MAX_COST_PER_RUN_USD`). When a limit is hit the run ends gracefully with a translated message and what was completed so far (course `app/limits.py`).
- **Checkpointer:** `AsyncSqliteSaver` on `CHECKPOINT_DB_PATH` under `data/runtime/`. An integration test restarts the service and resumes the same `thread_id`.

## apply_flow
`collect_jobs → fit_analyst → select_job [interrupt] → writer ⇄ critic → approve_draft [interrupt] → write_actions`.
- `route_after_critic(state)`: `pass → approve_draft`; `fail and rewrite_count < MAX_REWRITES → writer` (increment); `fail and rewrite_count == MAX_REWRITES → escalate [interrupt: edit manually / approve knowingly / cancel]`.
- `write_actions` calls `approved_write_call` for `gmail_create_draft` and `tracker_upsert` (the approval card lists both).

## skills_flow / links_flow / people_flow
- **skills_flow:** reuse `job_fits` or run `fit_analyst` again; compare requirements vs profile on **lemmas** (`nlp_results`); search resources with READ tools; validate links; output `SkillGapPlan` (priority, rationale, resources with validated URLs, `est_hours > 0`).
- **links_flow:** `web_search` → `validate_links` → `list[LinkResult]` with source; failed links filtered.
- **people_flow:** public sources + user-provided contacts → `OutreachDraft` (`requires_approval=True`, source mandatory) → `approve_outreach [interrupt]` → `outreach_save_draft`.

## Graph-level approval — the only function allowed to call a WRITE tool

```python
# app/graph/nodes/approval.py
async def approved_write_call(state, tool, args: dict, *, kind: str) -> dict:
    """Pause for the user; run the WRITE tool only on approve/edit."""
    # מכינים תצוגה מקדימה קריאה לאדם: מה יקרה בדיוק
    preview = build_preview(tool.name, args, lang=state["language"])
    # עוצרים את הגרף ומחכים להחלטה (נשמר ב-checkpointer)
    decision = interrupt({"type": kind, "tool": tool.name, "args": args, "preview": preview})
    if decision["type"] == "reject":
        # דחייה: לא כותבים כלום ורושמים ביומן
        await audit.record(tool.name, outcome="refused", ...)
        return {"status": "rejected"}
    # עריכה: מאמתים מחדש את הארגומנטים שהמשתמש שינה
    final_args = validate_edited_args(tool.name, decision.get("args", args)) if decision["type"] == "edit" else args
    # מנפיקים approval_id חד-פעמי הקשור ל-hash של הארגומנטים (Phase 4)
    approval_id = await approvals.issue(thread_id=state["thread_id"], tool_name=tool.name, args=final_args, decision=decision["type"])
    return await tool.ainvoke({**final_args, "approval_id": approval_id})
```

Resume decisions: `approve | edit | reject`. `edit` re-validates with Pydantic before issuing the token.
If any `create_agent` is ever given a WRITE tool, it must also use `HumanInTheLoopMiddleware(interrupt_on={tool: {"allowed_decisions": ["approve","edit","reject"]}})`. Prefer explicit nodes so interrupt points are named and testable.
**Never auto-retry WRITE tools.** Subgraph nodes receive only READ tools.

## Graceful degradation (Extra E13 — graph side)
No key → `offline:demo`; Greenhouse down → fixtures/paste; search down → partial results with a notice; NLP down → raw text; Gmail auth down → local draft; all models down → a translated "service busy" answer plus whatever was completed.

## Build and test in this order
(a) supervisor + clarify; (b) apply_flow up to `select_job`; (c) writer/critic loop + escalate; (d) approve_draft + write actions; (e) skills_flow; (f) links_flow; (g) people_flow.

## Checklist
- [x] `graph/state.py`, `routing.py`, `checkpointer.py`, `limits.py`, nodes, subgraphs, `builder.py`, `approved_write_call`.
- [x] Graph tests for each step above, plus the injection fixture (`tests/graph/test_injection.py`).

## Acceptance
Graph tests prove: intent routing; clarify on low confidence; **no WRITE before approval; reject writes nothing; approve writes exactly once; Critic loop ends after 2 rewrites then escalates; injection fixture cannot trigger a tool; restart + resume works from the SQLite checkpoint.**
**Show:** pytest output (names of the HITL tests with PASSED), and a printed transcript of one scripted apply_flow run with its interrupts.

Then **STOP** and wait for "Continue".

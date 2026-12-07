---
name: write-tests-with-fake-model
description: Write JobPilot tests the course way with scripted/failing fake chat models (no API key, no network) - unit, graph, API and fallback tests. Use whenever adding behaviour or fixing a bug.
---
# Write tests with a fake model

Reference code: `examples/fakes.py` (ScriptedChatModel, FailingChatModel, tool_call_message), `examples/tests/test_examples.py`.
Docs: https://docs.langchain.com/oss/python/langchain/test/unit-testing

## Rules
- `GenericFakeChatModel` has no `bind_tools`; subclass it and return `self` (that is `ScriptedChatModel`). Label: test double, NOT AI.
- Fresh fake per test (function-scoped fixture); an exhausted iterator cannot be reused.
- Failure simulation: `FailingChatModel(fail_times=n, status_code=429|503|401|408)`.
- Persistence in tests: `InMemorySaver` or a `tmp_path` SQLite file; restart = new saver on the same file.
- API: `fastapi.testclient.TestClient`; parse SSE bodies into (event, data).
- Never assert on live-model wording; never call the network outside `-m integration`.

## Must-have proofs
no WRITE before approval · reject writes nothing · approve writes once · replayed/tampered approval refused ·
retry then fallback · 401 not retried · Critic loop stops after MAX_REWRITES · no tool named `send` ·
he/en message keys in sync.

## Run
`python -m pytest -q -m "not integration"` and paste the summary line.

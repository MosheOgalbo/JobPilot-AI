---
name: run-evals
description: Run and extend JobPilot evaluations (intent routing, JobFit agreement, Critic sensitivity, Hebrew NER precision, approval gate) with langsmith.evaluate - offline without a key, uploaded when LANGSMITH_API_KEY is set.
---
# Run evals

Reference code: `examples/ex08_evals_offline.py`. Course: `cmdguide/e08c_langsmith_offline.py`, `m08/08b/evaluation_tools_self_study.ipynb`.
Docs: https://docs.langchain.com/langsmith/evaluate-llm-application

## Steps
1. Cases live in `evals/cases/*.jsonl` as `{"inputs": {...}, "outputs": {...}}`.
2. Evaluators are plain functions `(outputs, reference_outputs) -> bool | float`.
3. Offline: `evaluate(target, data=[Example...], evaluators=[...], upload_results=False, client=Client(api_key="not-used-offline"))`.
4. Online (key present): create/refresh dataset `${LANGSMITH_DATASET_PREFIX}-<name>` and run with uploads; tag runs with prompt version + model.
5. Report honestly: offline scripted runs check the WIRING; real-model numbers are measurements; design-doc numbers are targets.

## Run
`make eval` -> paste the table (case count, passed, metric per evaluator).

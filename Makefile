# JobPilot developer commands. Run `make help`.
PY ?= python
.DEFAULT_GOAL := help

help:            ## show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-12s %s\n",$$1,$$2}'
setup:           ## create venv deps + pre-commit hooks
	$(PY) -m pip install -r requirements.txt -r requirements-dev.txt && pre-commit install
examples:        ## run the kit's reference examples + their tests (no key)
	for f in examples/ex0*_*.py; do case $$f in *mcp_server*) continue;; esac; $(PY) $$f > /dev/null || exit 1; done
	$(PY) -m pytest -q examples/tests
check-env:       ## validate .env and print what is missing
	$(PY) -m scripts.check_env
db-up:           ## start Postgres (waits for healthy)
	docker compose up -d --wait db
app-up:          ## start Postgres, the API, and the frontend
	docker compose up -d --build --wait
db-down:         ## stop Postgres (data kept)
	docker compose down
db-reset:        ## DELETE the DB volume and start fresh (asks nothing: be careful)
	docker compose down -v && docker compose up -d --wait db
seed:            ## idempotent seed: sample profile index + tracker rows
	$(PY) -m scripts.seed
test:            ## fast tests, no key, no network, no Docker
	$(PY) -m pytest -q -m "not integration"
test-int:        ## integration tests (needs `make db-up`)
	$(PY) -m pytest -q -m integration
lint:            ## ruff format check + lint
	ruff format --check . && ruff check .
fmt:             ## auto-format
	ruff format . && ruff check --fix .
typecheck:       ## mypy on app/
	mypy app
smoke:           ## end-to-end proof with offline model + fixtures
	$(PY) -m scripts.smoke_e2e
eval:            ## offline evals (uploads to LangSmith only if a key is set)
	$(PY) -m evals.run
eval-chat:       ## live chat questions against the configured model (needs a key)
	$(PY) -m evals.chat_quality
demo:            ## the scripted 7-minute demo for the course presentation
	$(PY) -m scripts.demo
run:             ## start the API + UI on http://127.0.0.1:8000
	$(PY) -m uvicorn app.api.main:app --reload
routines:        ## proposal-only scans (needs ROUTINES_ENABLED=true)
	$(PY) -m app.routines.run
.PHONY: help setup examples check-env db-up app-up db-down db-reset seed test test-int lint fmt typecheck smoke eval eval-chat demo run routines

PY ?= .venv/bin/python

.PHONY: install test lint evals evals-oracle backend api mcp

install:
	python3 -m venv .venv && $(PY) -m pip install -e ".[dev]"

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check . && $(PY) -m ruff format --check .

evals-oracle:      ## harness self-test, no model calls
	$(PY) -m evals.run --oracle

evals:             ## real model; needs a provider key
	$(PY) -m evals.run

backend:
	$(PY) -m uvicorn nanodesk.backend_mock.app:app --port 8081

api:
	$(PY) -m uvicorn nanodesk.api.main:create_app --factory --port 8080

mcp:
	$(PY) -m nanodesk.tools.mcp_server

PY ?= .venv/bin/python

.PHONY: install test lint evals evals-oracle evals-local serve-local backend api mcp

# Local model for evals: any GGUF with a tool-calling chat template, served by llama.cpp.
MODEL_GGUF ?= models/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf
LOCAL_NAME ?= qwen2.5-7b-instruct-q4_k_m
LOCAL_PORT ?= 8090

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

serve-local:       ## llama.cpp server with tool calling (--jinja), greedy decoding
	llama-server -m "$(MODEL_GGUF)" --alias $(LOCAL_NAME) --port $(LOCAL_PORT) \
	  --jinja -c 16384 -np 1 -ngl 99 --temp 0 --seed 7

evals-local:       ## evals against the model from serve-local, no key needed
	$(PY) -m evals.run --model openai/$(LOCAL_NAME) \
	  --api-base http://127.0.0.1:$(LOCAL_PORT)/v1 --timeout 120

backend:
	$(PY) -m uvicorn nanodesk.backend_mock.app:app --port 8081

api:
	$(PY) -m uvicorn nanodesk.api.main:create_app --factory --port 8080

mcp:
	$(PY) -m nanodesk.tools.mcp_server

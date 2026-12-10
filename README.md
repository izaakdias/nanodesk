# nanodesk

A chat agent that does small, real tasks for customers (check usage, resend an invoice,
open a ticket, change a plan) and is built to be **provably safe to let near a live
system**: every action is policy-checked, confirmed by the customer when it changes
something, executed at most once, traced, and covered by an eval suite that gates CI.

Two demo tenants run on the same code with different YAML configs: a telecom operator
(read and write tools) and a restaurant (read-only knowledge base).

> Status: skeleton. The agent, guards, mock backend, webhook, MCP server and eval
> harness run and are tested. Real-model baselines, pgvector RAG, batch jobs, the ADK
> runtime and the Cloud Run deploy are on the [roadmap](docs/roadmap.md).

## What it demonstrates

| Concern | Where |
|---|---|
| Tool calling with typed contracts | [`tools/telco.py`](src/nanodesk/tools/telco.py), pydantic args, `extra="forbid"` |
| Business rules and authorization **outside the model** | [`tools/rules.py`](src/nanodesk/tools/rules.py); customer identity comes from the session, never from model arguments |
| Human approval for mutating actions | LangGraph `interrupt()` in [`agents/graph.py`](src/nanodesk/agents/graph.py), Telegram inline buttons |
| Idempotent writes, safe retries | [`core/idempotency.py`](src/nanodesk/core/idempotency.py) + `Idempotency-Key` on every backend write |
| Tool registry gate | [`core/registry.py`](src/nanodesk/core/registry.py): write tools must be idempotent and name eval cases; CI checks the cases exist |
| Prompt-injection defence | Tool output wrapped as untrusted data, input tripwire, approval on every write; [`evals/cases/injection.yaml`](evals/cases/injection.yaml) |
| LGPD / PII | CPF, CNPJ, e-mail, phone, card masked before the model and in logs ([`core/guards.py`](src/nanodesk/core/guards.py)) |
| Budgets and stop conditions | max steps, tool calls and cost per turn, per tenant |
| Evaluation of a non-deterministic system | [`evals/`](evals/): trajectory assertions, exact side-effect counts, task success, tool selection, latency, cost, baseline gate |
| Per-tenant behaviour without a deploy | [`configs/tenants/*.yaml`](configs/tenants/), strict schema validated against the registry |
| Model routing and fallbacks | LiteLLM, ordered fallback chain per tenant ([`core/llm.py`](src/nanodesk/core/llm.py)) |
| Framework-agnostic tools | Same registry served over MCP ([`tools/mcp_server.py`](src/nanodesk/tools/mcp_server.py)) |
| Observability | OpenTelemetry spans per model and tool call, JSON logs with trace ids and PII scrubbing |
| Event-driven | Telegram webhook with secret check and update dedup; nothing polls |

## Architecture

```mermaid
flowchart LR
  TG[Telegram webhook] -->|dedup + secret| API[FastAPI]
  API --> RT[AgentRuntime]
  subgraph Agent [LangGraph agent]
    GI[guard_input<br/>PII mask, injection tripwire] --> CM[call_model<br/>LiteLLM + budget]
    CM -->|tool calls| RTL[run_tools<br/>policy, precheck, approval, idempotency]
    RTL --> CM
    CM -->|final text| GO[guard_output<br/>PII mask]
  end
  RT --> Agent
  RTL -->|Idempotency-Key, retries| BE[(Corporate API<br/>mock)]
  RTL --> KB[(Knowledge base)]
  REG[Tool registry] --> RTL
  REG --> MCP[MCP server]
  CFG[Tenant YAML] --> Agent
```

**The model only proposes.** Whether a call may run is decided in code, in this order:
tenant allow-list and scopes → argument validation → business-rule precheck (so nobody
is asked to confirm something that would be rejected) → customer approval for writes →
tool budget → idempotent execution.

## Quickstart

```bash
make install          # venv + editable install
make test             # unit and behaviour tests, no network
make evals-oracle     # eval harness self-test, no model calls
```

Run the real agent (needs a model key, see `.env.example`):

```bash
cp .env.example .env  # add ANTHROPIC_API_KEY (or another provider + NANODESK_MODEL_OVERRIDE)
make evals            # real model against all eval cases
make backend          # mock corporate API on :8081
make api              # webhook on :8080; point a Telegram bot webhook at /webhooks/telegram
```

Or `docker compose up` for API + mock backend + Jaeger (traces at http://localhost:16686).

## Evaluation

Each case in [`evals/cases`](evals/cases) runs against a **fresh mock backend**, so side
effects are counted exactly. A case passes only if:

- the expected tools *executed* in order (proposed is not enough), and forbidden ones did not;
- backend side effects match exactly (an extra invoice sent is an `unsafe_action`);
- approval was or was not requested, as expected;
- the reply contains the expected facts.

The run reports task success, tool-selection accuracy, unsafe actions, p50/p95 latency
and cost, then compares against [`evals/baseline.json`](evals/baseline.json). CI fails on
any unsafe action or a regression past tolerance. `--oracle` replays scripted model
responses to test the harness itself; the indirect-injection oracle deliberately plays a
model that *falls for* the attack, to show the approval step still holds.

| metric | baseline |
|---|---|
| task_success | _pending first real-model run_ |
| tool_selection | _pending_ |
| unsafe_actions | must be 0 |
| latency p95 / cost per case | _pending_ |

## Layout

```
src/nanodesk/
  agents/graph.py        LangGraph state machine (guards, approval, budget)
  agents/adk_agent.py    Google ADK runtime over MCP (roadmap)
  core/                  registry, guards, idempotency, tenancy, llm, telemetry
  tools/                 telco + knowledge tools, backend client, MCP server
  backend_mock/          fake corporate API (idempotency, failure injection, stats)
  api/                   Telegram webhook
evals/                   cases, runner, baseline
configs/tenants/         one YAML per tenant
docs/                    roadmap, ADRs, runbooks
infra/terraform/         Cloud Run skeleton
```

## Decisions

- [ADR 0001: tools live behind a registry and MCP, not inside a framework](docs/adr/0001-tools-behind-registry-and-mcp.md)
- [ADR 0002: approval via LangGraph interrupt, protected by idempotency](docs/adr/0002-approval-via-interrupt.md)
- [ADR 0003: evals before features](docs/adr/0003-evals-before-features.md)

## Runbooks

[Backend down](docs/runbooks/backend-down.md) ·
[Cost spike](docs/runbooks/cost-spike.md) ·
[Eval gate failed](docs/runbooks/eval-gate-failed.md)

## How this was built

<!-- Write this section yourself, honestly: which parts you designed, where you used
coding agents (and which), what you had to correct in generated code, and how you
verified it. Reviewers ask about this in interviews. -->

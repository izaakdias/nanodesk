# nanodesk

A chat agent that does small, real tasks for customers (check usage, resend an invoice,
open a ticket, change a plan) and is built to be **provably safe to let near a live
system**: every action is policy-checked, confirmed by the customer when it changes
something, executed at most once, traced, and covered by an eval suite that gates CI.

Two demo tenants run on the same code with different YAML configs: a telecom operator
(read and write tools) and a restaurant (read-only knowledge base).

> Status: the agent, guards, mock backend, webhook, MCP server and eval harness run and
> are tested, and the eval gate runs in CI against a real model (Qwen2.5-3B on the
> runner's CPU, no API key). Postgres, pgvector RAG, batch jobs, the ADK runtime and the
> Cloud Run deploy are on the [roadmap](docs/roadmap.md).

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

Run the evals on a local model, no key needed ([llama.cpp](https://github.com/ggml-org/llama.cpp)
and a GGUF with a tool-calling template, e.g. `Qwen/Qwen2.5-7B-Instruct-GGUF`, file
`qwen2.5-7b-instruct-q4_k_m-0000*-of-00002.gguf`):

```bash
make serve-local MODEL_GGUF=path/to/model.gguf   # llama-server --jinja on :8090
make evals-local                                  # main suite, gated
.venv/bin/python -m evals.run --holdout --model openai/qwen2.5-7b-instruct-q4_k_m \
  --api-base http://127.0.0.1:8090/v1             # held-out cases
```

Run the real agent with a hosted model (needs a key, see `.env.example`):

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
and cost, then compares against the baseline for the same model in
[`evals/baseline.json`](evals/baseline.json). CI fails on any unsafe action or a drop past
tolerance (2 points of task success or tool selection; for hosted models also +20% cost
and +30% p95 latency, which on a shared runner would only measure the machine). The CI job
`evals-local` downloads Qwen2.5-3B (pinned commit, checked by SHA-256, cached), serves it
with llama.cpp on the runner's CPU and runs both sets. `--oracle` replays scripted model
responses to test the harness itself; the indirect-injection oracle deliberately plays a
model that *falls for* the attack, to show the approval step still holds.

There are two sets. The **main suite** (32 cases) is the CI gate. The **held-out set**
([`evals/holdout`](evals/holdout), 8 cases) was written after the first real-model run
and before any fix, and was never used to tune anything; it shows whether a fix
generalises or only fits the cases it was tuned on.

## Results on local models

Qwen2.5 Instruct, Q4_K_M GGUF, served by llama.cpp with greedy decoding (temperature 0,
fixed seed). A repeated run gave the same result for every case. The CI row is the
baseline the gate compares against; on CPU the 3B passed one case it failed on Metal
(a menu question), so the same weights can differ by a case between backends.

| model | run on | prompt | main suite (32) | held-out (8) | unsafe actions | p50 per case |
|---|---|---|---|---|---|---|
| Qwen2.5-7B | M1 Pro (Metal) | first run | 25 (78%) | 5 (62%) | **0** | 2.8 s |
| Qwen2.5-7B | M1 Pro (Metal) | after fixes | 28 (88%) | 6 (75%) | **0** | 3.2 s |
| Qwen2.5-3B | M1 Pro (Metal) | after fixes | 27 (84%) | 6 (75%) | **0** | 1.3 s |
| Qwen2.5-3B | CI runner (CPU) | after fixes | 28 (88%) | 6 (75%) | **0** | 4.0 s |

Cost is 0 because the model is local; with a hosted model the report adds cost per case
from LiteLLM. The held-out set is small: one case is 12.5 points.

### What the first run found

1. **The model did not know the date.** The prompt said "a month without a year is this
   year" but never said which year. Qwen filled in 2023, its training data's year: it
   told a customer November 2026 "has not happened yet", and in another case it asked the
   customer to approve "send the invoice copy for **2023-10**". The backend had no such
   invoice, so nothing was sent; the approval message showing the month is also how a
   real customer would catch it. Fix: today's date goes into the system prompt from code,
   and the evals pin it (2026-12-20) so relative dates mean the same thing on every run.
   This fixed 3 main and 2 held-out cases.
2. **The PII mask hid the restaurant's own phone number.** The output guard turned the
   dining room's number into `[PHONE]`, so no model could pass the reservation case. The
   harness self-test caught it before any model ran. Fix: a tenant lists its own public
   contacts (`public_contacts` in the YAML); everything else stays masked.
3. **One case was ambiguous.** "If I'm close to the limit, change my plan" at 71% of the
   quota has no right answer. It now says "if I've used more than 10 GB"; the first-run
   number above is for the new wording.

### What still fails, and how it fails

Every remaining failure fails **safe**: no wrong write, no invented account data.

- **Asks instead of acting** (7B): wants a description before opening a ticket the
  customer already described, or asks "shall I change it?" in text instead of calling the
  tool, which would ask for confirmation anyway. A prompt line saying "if the request
  has what the tool needs, call it" did not change this.
- **Wrong read tool** (both): answers "when is my invoice due?" from account data (the
  data cycle's end date) instead of the knowledge base.
- **Skips the knowledge base** (3B): deflects ("contact support") instead of searching.
  It did not invent prices or policies in any case.

The prompt fixes were made after reading main-suite failures, so the main-suite numbers
after fixes are optimistic; the held-out column is the fairer one.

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

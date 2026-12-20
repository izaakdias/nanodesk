# Roadmap

Ordered so the most valued part (proof of reliability) exists early.

## Week 1 — skeleton ✅
- [x] Tool registry with publication gate
- [x] Mock corporate API (idempotency, failure injection, side-effect stats)
- [x] LangGraph agent: guards, approval via interrupt, budget, idempotent execution
- [x] Telegram webhook with dedup and secret check
- [x] Two tenants from YAML
- [x] Eval harness, oracle self-test, CI

## Week 2 — real numbers
- [x] First real-model run (Qwen2.5 7B and 3B, local); results table in the README
- [x] Grow to 40 cases (32 gated + 8 held out), including multi-turn and ambiguous requests
- [x] Eval gate in CI on a local model, no API key; one baseline per model
- [ ] Replay mode: record real (masked) conversations and re-score them on every change
- [ ] Per-case cost and latency budget in the report

## Week 3 — production shape
- [ ] Postgres: idempotency store, LangGraph checkpointer, conversation log
- [ ] pgvector RAG behind `KnowledgeBase.search`; grounding metric in evals
- [ ] Batch jobs: "send the invoice copy to these 40 customers" → plan, preview,
      one approval, queue (Cloud Tasks), per-item idempotency, final report
- [ ] Account linking (chat → customer) instead of the demo customer

## Week 4 — operations
- [ ] Langfuse (via OTLP) dashboards: cost per tenant, tool error rate, approval rate
- [ ] Model fallback chain across two providers, tested with a forced outage
- [ ] Config versioning: tenant config history and rollback

## Week 5 — reach
- [ ] Google ADK runtime over the MCP server; same evals, one comparison table
- [ ] Terraform apply to Cloud Run with Secret Manager; deploy from CI
- [ ] 2-minute demo video

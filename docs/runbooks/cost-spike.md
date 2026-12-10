# Runbook: model cost spike

**Symptoms**: `llm.cost_usd` per trace rising, `budget_stop` events increasing.

1. Find the tenant and model: group spans by `llm.model`.
2. Check for loops: many `model` events per turn usually means a tool keeps failing
   and the model keeps retrying. Look at `tool_rejected` reasons.
3. Lower `limits.max_steps` or `limits.max_cost_usd` in the tenant YAML (no deploy).
4. If a provider changed pricing or behaviour, move the tenant to its fallback model
   and run `python -m evals.run --model <fallback>` before making it permanent.

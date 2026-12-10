# ADR 0002: Approval via LangGraph interrupt, protected by idempotency

## Context
Mutating actions need the customer's confirmation, which arrives in a later webhook,
possibly on another instance.

## Decision
`run_tools` calls `interrupt()` with the list of pending actions. The checkpointer
persists the graph; a callback resumes it with `Command(resume=...)`. Rule prechecks run
before the interrupt so the customer is never asked to approve a doomed action.

## Consequences
- On resume LangGraph re-runs the node from the top. Code before `interrupt()` is
  side-effect free; execution after it is guarded by idempotency keys, so a replay
  never acts twice (tested in `tests/test_agent.py`).
- A new message while an approval is pending counts as "no".
- Production needs a durable checkpointer (Postgres, roadmap week 3).

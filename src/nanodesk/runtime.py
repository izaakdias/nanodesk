"""A small conversation API over the graph, shared by the webhook, the evals and the tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from nanodesk.agents.graph import AgentDeps, build_graph


@dataclass(frozen=True)
class Turn:
    reply: str | None
    pending_approval: dict[str, Any] | None
    state: dict[str, Any]

    @property
    def trace(self) -> list[dict[str, Any]]:
        return self.state.get("trace", [])


class AgentRuntime:
    def __init__(self, deps: AgentDeps, checkpointer: Any = None):
        self.deps = deps
        self.graph = build_graph(deps, checkpointer or InMemorySaver())

    @staticmethod
    def _config(thread_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    def _turn(self, thread_id: str) -> Turn:
        snap = self.graph.get_state(self._config(thread_id))
        pending = snap.interrupts[0].value if snap.interrupts else None
        values = dict(snap.values or {})
        return Turn(None if pending else values.get("reply"), pending, values)

    def pending(self, thread_id: str) -> dict[str, Any] | None:
        return self._turn(thread_id).pending_approval

    def send(self, *, thread_id: str, tenant_id: str, customer_id: str, text: str) -> Turn:
        if tenant_id not in self.deps.tenants:
            raise KeyError(f"unknown tenant {tenant_id!r}")
        # A new message while an approval is pending counts as "no" to that approval.
        if self.pending(thread_id):
            self.resolve(thread_id=thread_id, approved=False)
        snap = self.graph.get_state(self._config(thread_id))
        history = list((snap.values or {}).get("messages", []))
        self.graph.invoke(
            {
                "tenant_id": tenant_id,
                "customer_id": customer_id,
                "thread_id": thread_id,
                "messages": [*history, {"role": "user", "content": text}],
                "steps": 0,
                "tool_calls": 0,
                "cost_usd": 0.0,
                "blocked": None,
                "reply": None,
            },
            self._config(thread_id),
        )
        return self._turn(thread_id)

    def resolve(self, *, thread_id: str, approved: bool | list[str]) -> Turn:
        """Answer a pending approval: True/False for all actions, or a list of approved call ids."""
        if not self.pending(thread_id):
            return self._turn(thread_id)
        self.graph.invoke(Command(resume=approved), self._config(thread_id))
        return self._turn(thread_id)

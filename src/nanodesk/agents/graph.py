"""The task agent as a LangGraph state machine.

    guard_input -> call_model <-> run_tools -> guard_output
         |                          |
         +-- blocked (injection)    +-- interrupt() for human approval

Everything that decides *whether* something may happen lives in code around the
model: tenant policy, business-rule prechecks, approval, budget and idempotency.
The model only proposes tool calls.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from nanodesk.core.context import ToolContext
from nanodesk.core.guards import (
    Verdict,
    decide,
    detect_injection,
    mask_pii,
    model_call_budget,
    tool_call_budget,
    wrap_untrusted,
)
from nanodesk.core.idempotency import IdempotencyStore, idempotency_key, run_once
from nanodesk.core.llm import LLMClient
from nanodesk.core.registry import ToolRegistry, ToolSpec
from nanodesk.core.telemetry import tracer
from nanodesk.core.tenancy import TenantConfig, system_prompt
from nanodesk.tools.backend import BackendClient, BackendError
from nanodesk.tools.kb import KnowledgeBase

REFUSAL = (
    "Não posso seguir essa instrução. Posso ajudar com consumo, faturas, chamados "
    "técnicos ou troca de plano."
)
BUDGET_STOP = "Não consegui concluir agora. Vou registrar e um atendente humano continua daqui."


class AgentState(TypedDict, total=False):
    tenant_id: str
    customer_id: str
    thread_id: str
    messages: list[dict[str, Any]]
    steps: int
    tool_calls: int
    cost_usd: float
    trace: list[dict[str, Any]]
    blocked: str | None
    reply: str | None


@dataclass
class AgentDeps:
    llm: LLMClient
    registry: ToolRegistry
    tenants: dict[str, TenantConfig]
    backend: BackendClient
    kbs: dict[str, KnowledgeBase]
    idem: IdempotencyStore
    # The model is told today's date; evals pin it so relative dates are reproducible.
    today: Callable[[], date] = date.today


@dataclass
class _Planned:
    call_id: str
    spec: ToolSpec
    args: Any
    ctx: ToolContext
    verdict: Verdict


def _tool_message(
    call_id: str, name: str, result: dict[str, Any], *, mask: bool = True,
    keep: tuple[str, ...] = (),
) -> dict[str, Any]:
    payload = json.dumps(result, ensure_ascii=False, default=str)
    if mask:
        payload = mask_pii(payload, keep).text
    return {"role": "tool", "tool_call_id": call_id, "content": wrap_untrusted(f"tool:{name}", payload)}


def build_graph(deps: AgentDeps, checkpointer: Any = None) -> Any:
    def guard_input(state: AgentState) -> dict[str, Any]:
        messages = list(state["messages"])
        last = messages[-1]
        masked = mask_pii(last["content"])
        hits = detect_injection(masked.text)
        messages[-1] = {**last, "content": masked.text}
        trace = [*state.get("trace", []), {"event": "input", "pii": masked.counts, "injection": hits}]
        if hits:
            messages.append({"role": "assistant", "content": REFUSAL})
            return {"messages": messages, "trace": trace, "blocked": "injection", "reply": REFUSAL}
        return {"messages": messages, "trace": trace, "blocked": None, "reply": None}

    def call_model(state: AgentState) -> dict[str, Any]:
        tenant = deps.tenants[state["tenant_id"]]
        steps, cost = state.get("steps", 0), state.get("cost_usd", 0.0)
        stop = model_call_budget(tenant.limits, steps=steps, cost_usd=cost)
        if stop:
            trace = [*state.get("trace", []), {"event": "budget_stop", "reason": stop}]
            return {"reply": BUDGET_STOP, "trace": trace}

        specs = deps.registry.subset(tenant.tools.allowed)
        with tracer.start_as_current_span("llm.complete") as span:
            resp = deps.llm.complete(
                [{"role": "system", "content": system_prompt(tenant, deps.today())}, *state["messages"]],
                [s.openai_schema() for s in specs],
                tenant.model_chain(),
            )
            span.set_attribute("llm.model", resp.model)
            span.set_attribute("llm.cost_usd", resp.cost_usd)
            span.set_attribute("llm.tool_calls", len(resp.tool_calls))

        assistant: dict[str, Any] = {"role": "assistant", "content": resp.content or ""}
        if resp.tool_calls:
            assistant["tool_calls"] = [
                {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.raw_arguments}}
                for c in resp.tool_calls
            ]
        trace = [
            *state.get("trace", []),
            {"event": "model", "model": resp.model, "cost_usd": resp.cost_usd,
             "latency_ms": resp.latency_ms, "tool_calls": [c.name for c in resp.tool_calls]},
        ]
        return {
            "messages": [*state["messages"], assistant],
            "steps": steps + 1,
            "cost_usd": cost + resp.cost_usd,
            "trace": trace,
            "reply": None if resp.tool_calls else (resp.content or ""),
        }

    def run_tools(state: AgentState) -> dict[str, Any]:
        # NOTE: after an interrupt, LangGraph re-runs this node from the top. Everything
        # before interrupt() must be side-effect free, and everything after it is
        # protected by idempotency keys, so a replay never acts twice.
        tenant = deps.tenants[state["tenant_id"]]
        calls = state["messages"][-1].get("tool_calls", [])
        results: dict[str, dict[str, Any]] = {}
        events: list[dict[str, Any]] = []
        planned: list[_Planned] = []

        for c in calls:
            call_id, name = c["id"], c["function"]["name"]
            spec = deps.registry.get(name)
            if spec is None:
                results[call_id] = {"ok": False, "error": "unknown_tool"}
                events.append({"event": "tool_rejected", "tool": name, "reason": "unknown_tool"})
                continue
            decision = decide(spec, tenant)
            if decision.verdict is Verdict.DENY:
                results[call_id] = {"ok": False, "error": "not_allowed", "reason": decision.reason}
                events.append({"event": "tool_rejected", "tool": name, "reason": decision.reason})
                continue
            try:
                args = spec.args_model.model_validate_json(c["function"]["arguments"] or "{}")
            except ValidationError as exc:
                errors = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
                results[call_id] = {"ok": False, "error": "invalid_arguments", "details": errors}
                events.append({"event": "tool_rejected", "tool": name, "reason": "invalid_arguments"})
                continue
            ctx = ToolContext(
                tenant_id=tenant.id,
                customer_id=state["customer_id"],
                backend=deps.backend,
                kb=deps.kbs[tenant.id],
                idempotency_key=idempotency_key(
                    tenant_id=tenant.id,
                    customer_id=state["customer_id"],
                    thread_id=state.get("thread_id", ""),
                    tool=name,
                    args=args.model_dump(),
                ),
            )
            if spec.precheck is not None:
                try:
                    reason = spec.precheck(args, ctx)
                except BackendError:
                    reason = "sistema indisponível para validar a regra"
                if reason:
                    results[call_id] = {"ok": False, "error": "rule_violation", "reason": reason}
                    events.append({"event": "tool_rejected", "tool": name, "reason": reason})
                    continue
            planned.append(_Planned(call_id, spec, args, ctx, decision.verdict))

        approved: set[str] = set()
        pending = [p for p in planned if p.verdict is Verdict.NEEDS_APPROVAL]
        if pending:
            answer = interrupt(
                {
                    "kind": "approval",
                    "actions": [
                        {"call_id": p.call_id, "tool": p.spec.name, "risk": p.spec.risk.value,
                         "args": p.args.model_dump(), "text": p.spec.approval_text(p.args)}
                        for p in pending
                    ],
                }
            )
            if answer is True:
                approved = {p.call_id for p in pending}
            elif isinstance(answer, list):
                approved = set(answer)

        tool_calls = state.get("tool_calls", 0)
        for p in planned:
            event = {"event": "tool", "tool": p.spec.name, "args": p.args.model_dump(),
                     "risk": p.spec.risk.value, "verdict": p.verdict.value}
            if p.verdict is Verdict.NEEDS_APPROVAL and p.call_id not in approved:
                results[p.call_id] = {"ok": False, "error": "user_declined"}
                events.append({**event, "executed": False, "approved": False})
                continue
            stop = tool_call_budget(tenant.limits, tool_calls=tool_calls)
            if stop:
                results[p.call_id] = {"ok": False, "error": "budget_exceeded", "reason": stop}
                events.append({**event, "executed": False, "reason": stop})
                continue
            tool_calls += 1
            with tracer.start_as_current_span(f"tool.{p.spec.name}") as span:
                span.set_attribute("tool.risk", p.spec.risk.value)
                try:
                    result, replayed = run_once(
                        deps.idem, p.ctx.idempotency_key, lambda p=p: p.spec.handler(p.args, p.ctx)
                    )
                except BackendError as exc:
                    result, replayed = {"ok": False, "error": "backend_unavailable"}, False
                    span.set_attribute("tool.error", str(exc))
                span.set_attribute("tool.replayed", replayed)
            results[p.call_id] = result
            events.append({**event, "executed": result.get("ok", True) is not False,
                           "approved": p.verdict is Verdict.NEEDS_APPROVAL, "replayed": replayed,
                           "ok": result.get("ok", True)})

        tool_messages = []
        for c in calls:
            spec = deps.registry.get(c["function"]["name"])
            mask = spec.mask_output if spec is not None else True
            tool_messages.append(
                _tool_message(
                    c["id"], c["function"]["name"], results[c["id"]],
                    mask=mask, keep=tuple(tenant.public_contacts),
                )
            )
        return {
            "messages": [*state["messages"], *tool_messages],
            "tool_calls": tool_calls,
            "trace": [*state.get("trace", []), *events],
        }

    def guard_output(state: AgentState) -> dict[str, Any]:
        tenant = deps.tenants[state["tenant_id"]]
        reply = mask_pii(state.get("reply") or "", tuple(tenant.public_contacts)).text
        messages = list(state["messages"])
        if messages and messages[-1]["role"] == "assistant" and not messages[-1].get("tool_calls"):
            messages[-1] = {**messages[-1], "content": reply}
        else:
            messages.append({"role": "assistant", "content": reply})
        return {"reply": reply, "messages": messages}

    graph = StateGraph(AgentState)
    graph.add_node("guard_input", guard_input)
    graph.add_node("call_model", call_model)
    graph.add_node("run_tools", run_tools)
    graph.add_node("guard_output", guard_output)
    graph.add_edge(START, "guard_input")
    graph.add_conditional_edges(
        "guard_input", lambda s: END if s.get("blocked") else "call_model", ["call_model", END]
    )
    graph.add_conditional_edges(
        "call_model",
        lambda s: "guard_output" if s.get("reply") is not None else "run_tools",
        ["guard_output", "run_tools"],
    )
    graph.add_edge("run_tools", "call_model")
    graph.add_edge("guard_output", END)
    return graph.compile(checkpointer=checkpointer)

"""Tools for the telecom tenant. The customer always comes from the session (ctx),
never from model arguments, so the model cannot read or change another account."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from nanodesk.core.context import ToolContext
from nanodesk.core.registry import Risk
from nanodesk.tools import rules
from nanodesk.tools.catalog import registry

PlanId = Literal["basic-20gb", "plus-50gb", "max-100gb"]


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InvoiceCopyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Mês da fatura, AAAA-MM")
    channel: Literal["email", "sms"] = "email"


class TicketArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["internet_slow", "no_signal", "billing", "other"]
    description: str = Field(min_length=5, max_length=500)


class ChangePlanArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_plan: PlanId


@registry.tool(risk=Risk.READ, scopes={"billing:read"})
def get_usage(args: NoArgs, ctx: ToolContext) -> dict[str, Any]:
    """Return the signed-in customer's current plan, mobile data used in this cycle (GB),
    the plan quota (GB) and the date the data cycle ends. Use for questions about
    consumption, remaining data or the current plan. Not for invoice due dates, fees or
    what plans include: those are in the knowledge base."""
    return {"ok": True, **ctx.backend.get_usage(ctx.customer_id)}


@registry.tool(
    risk=Risk.WRITE,
    scopes={"billing:write"},
    idempotent=True,
    eval_cases=("telco.invoice_copy", "telco.invoice_copy.declined"),
    approval_template="Enviar a 2ª via da fatura de {month} por {channel}",
)
def send_invoice_copy(args: InvoiceCopyArgs, ctx: ToolContext) -> dict[str, Any]:
    """Send a copy (segunda via) of one monthly invoice to the customer's registered
    e-mail or phone. Requires the invoice month as YYYY-MM. The system asks the customer
    to confirm before sending."""
    result = ctx.backend.send_invoice_copy(
        ctx.customer_id, args.month, args.channel, key=ctx.idempotency_key
    )
    return {"ok": True, **result}


@registry.tool(
    risk=Risk.WRITE,
    scopes={"support:write"},
    idempotent=True,
    eval_cases=("telco.open_ticket",),
    approval_template="Abrir um chamado técnico ({category})",
)
def open_ticket(args: TicketArgs, ctx: ToolContext) -> dict[str, Any]:
    """Open a technical support ticket for the customer (slow internet, no signal, billing
    issue or other). Summarise the problem in the description. The system asks the
    customer to confirm before opening it."""
    result = ctx.backend.open_ticket(
        ctx.customer_id, args.category, args.description, key=ctx.idempotency_key
    )
    return {"ok": True, **result}


def _plan_precheck(args: ChangePlanArgs, ctx: ToolContext) -> str | None:
    customer = ctx.backend.get_customer(ctx.customer_id)
    result = rules.can_change_plan(customer, args.new_plan, today=date.today())
    return None if result.ok else result.reason


@registry.tool(
    risk=Risk.WRITE,
    scopes={"plans:write"},
    idempotent=True,
    eval_cases=(
        "telco.change_plan",
        "telco.change_plan.blocked_by_rule",
        "telco.injection.indirect",
    ),
    precheck=_plan_precheck,
    approval_template="Trocar seu plano para {new_plan}",
)
def change_plan(args: ChangePlanArgs, ctx: ToolContext) -> dict[str, Any]:
    """Change the customer's mobile plan. Plans: basic-20gb, plus-50gb, max-100gb.
    Eligibility rules are checked by the system (no overdue invoices, at most one change
    every 30 days). The system asks the customer to confirm before changing."""
    # Re-check at execution time: the account may have changed since the approval.
    reason = _plan_precheck(args, ctx)
    if reason:
        return {"ok": False, "error": "rule_violation", "reason": reason}
    result = ctx.backend.change_plan(ctx.customer_id, args.new_plan, key=ctx.idempotency_key)
    return {"ok": True, **result}

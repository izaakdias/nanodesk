"""Deterministic business rules. Plain functions, no model involved, fully unit-tested."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

PLANS: dict[str, int] = {"basic-20gb": 20, "plus-50gb": 50, "max-100gb": 100}
MIN_DAYS_BETWEEN_PLAN_CHANGES = 30


@dataclass(frozen=True)
class RuleResult:
    ok: bool
    reason: str = ""


def can_change_plan(customer: dict[str, Any], new_plan: str, *, today: date) -> RuleResult:
    if new_plan not in PLANS:
        return RuleResult(False, f"plano desconhecido: {new_plan}")
    if customer["plan"] == new_plan:
        return RuleResult(False, "o cliente já está neste plano")
    if customer.get("overdue_invoices", 0) > 0:
        return RuleResult(False, "há fatura em aberto; a troca de plano exige a conta em dia")
    last_change = date.fromisoformat(customer["last_plan_change"])
    days = (today - last_change).days
    if days < MIN_DAYS_BETWEEN_PLAN_CHANGES:
        wait = MIN_DAYS_BETWEEN_PLAN_CHANGES - days
        return RuleResult(False, f"o plano foi trocado há {days} dias; aguarde mais {wait} dias")
    return RuleResult(True)

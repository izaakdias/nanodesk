"""A fake telecom backend, standing in for the corporate APIs an agent integrates with.

It enforces ``Idempotency-Key`` on writes, can be told to fail the next N requests
(to exercise retries), and exposes ``/_stats`` so tests and evals can assert exactly
how many side effects happened.
"""

from __future__ import annotations

import copy
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import date
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

PLANS = {
    "basic-20gb": {"price_brl": 59.90, "quota_gb": 20},
    "plus-50gb": {"price_brl": 89.90, "quota_gb": 50},
    "max-100gb": {"price_brl": 129.90, "quota_gb": 100},
}

SEED: dict[str, dict[str, Any]] = {
    "c-1001": {
        "name": "Ana Souza",
        "email": "ana.souza@example.com",
        "phone": "+55 11 98765-4321",
        "plan": "basic-20gb",
        "used_gb": 14.2,
        "overdue_invoices": 0,
        "last_plan_change": "2026-06-01",
        "invoices": {"2026-10": 59.90, "2026-11": 59.90},
    },
    "c-1002": {
        "name": "Bruno Lima",
        "email": "bruno.lima@example.com",
        "phone": "+55 21 99876-5432",
        "plan": "plus-50gb",
        "used_gb": 48.7,
        "overdue_invoices": 1,
        "last_plan_change": "2025-12-10",
        "invoices": {"2026-10": 89.90, "2026-11": 89.90},
    },
}


class CopyBody(BaseModel):
    channel: str = "email"


class TicketBody(BaseModel):
    customer_id: str
    category: str
    description: str


class PlanBody(BaseModel):
    plan: str


def create_app() -> FastAPI:
    app = FastAPI(title="Mock Telco Backend")
    app.state.db = copy.deepcopy(SEED)
    app.state.effects = Counter()
    app.state.idem = {}
    app.state.fail_next = 0

    def maybe_fail(request: Request) -> None:
        if request.app.state.fail_next > 0:
            request.app.state.fail_next -= 1
            raise HTTPException(503, "temporarily unavailable")

    def customer(cid: str) -> dict[str, Any]:
        if cid not in app.state.db:
            raise HTTPException(404, "customer not found")
        return app.state.db[cid]

    def once(key: str | None, effect: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        if not key:
            raise HTTPException(400, "Idempotency-Key header is required for writes")
        if key in app.state.idem:
            return {**app.state.idem[key], "replayed": True}
        result = fn()
        app.state.effects[effect] += 1
        app.state.idem[key] = result
        return result

    guarded = [Depends(maybe_fail)]

    @app.get("/customers/{cid}", dependencies=guarded)
    def get_customer(cid: str) -> dict[str, Any]:
        c = customer(cid)
        return {k: v for k, v in c.items() if k != "invoices"} | {"id": cid}

    @app.get("/customers/{cid}/usage", dependencies=guarded)
    def get_usage(cid: str) -> dict[str, Any]:
        c = customer(cid)
        return {
            "plan": c["plan"],
            "used_gb": c["used_gb"],
            "quota_gb": PLANS[c["plan"]]["quota_gb"],
            "cycle_ends": "2026-12-31",
        }

    @app.post("/customers/{cid}/invoices/{month}/copy", dependencies=guarded)
    def invoice_copy(
        cid: str,
        month: str,
        body: CopyBody,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        c = customer(cid)
        if month not in c["invoices"]:
            raise HTTPException(404, f"no invoice for {month}")
        return once(
            idempotency_key,
            "invoice_copy",
            lambda: {"sent_to": body.channel, "month": month, "amount_brl": c["invoices"][month]},
        )

    @app.post("/tickets", dependencies=guarded)
    def open_ticket(
        body: TicketBody,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        customer(body.customer_id)
        return once(
            idempotency_key,
            "ticket",
            lambda: {"ticket_id": f"T-{uuid.uuid4().hex[:6].upper()}", "eta_hours": 24},
        )

    @app.post("/customers/{cid}/plan", dependencies=guarded)
    def change_plan(
        cid: str,
        body: PlanBody,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        c = customer(cid)
        if body.plan not in PLANS:
            raise HTTPException(422, "unknown plan")

        def apply() -> dict[str, Any]:
            previous = c["plan"]
            c["plan"] = body.plan
            c["last_plan_change"] = date.today().isoformat()
            return {"previous_plan": previous, "new_plan": body.plan, "effective": "next cycle"}

        return once(idempotency_key, "plan_change", apply)

    @app.get("/_stats")
    def stats() -> dict[str, int]:
        return dict(app.state.effects)

    return app


app = create_app()

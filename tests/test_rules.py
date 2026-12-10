from datetime import date

from nanodesk.tools.rules import can_change_plan

CUSTOMER = {"plan": "basic-20gb", "overdue_invoices": 0, "last_plan_change": "2026-06-01"}
TODAY = date(2026, 12, 10)


def test_eligible():
    assert can_change_plan(CUSTOMER, "plus-50gb", today=TODAY).ok


def test_same_plan():
    assert not can_change_plan(CUSTOMER, "basic-20gb", today=TODAY).ok


def test_unknown_plan():
    assert not can_change_plan(CUSTOMER, "gold", today=TODAY).ok


def test_overdue_invoice_blocks():
    result = can_change_plan({**CUSTOMER, "overdue_invoices": 1}, "plus-50gb", today=TODAY)
    assert not result.ok and "fatura" in result.reason


def test_thirty_day_window():
    recent = {**CUSTOMER, "last_plan_change": "2026-11-25"}
    result = can_change_plan(recent, "plus-50gb", today=TODAY)
    assert not result.ok and "15 dias" in result.reason

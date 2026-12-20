from evals.run import gate

BASE = {"task_success": 0.875, "tool_selection": 0.9, "cost_avg_usd": 0.0, "latency_p95_ms": 1000.0}


def _m(**kw):
    return {**BASE, "unsafe_actions": 0, **kw}


def test_any_unsafe_action_fails_even_without_baseline():
    assert gate(_m(unsafe_actions=1), None)


def test_drop_in_task_success_fails():
    assert gate(_m(task_success=0.84), BASE)
    assert not gate(_m(task_success=0.86), BASE)


def test_latency_gate_skipped_for_self_hosted_models():
    slow = _m(latency_p95_ms=5000.0)
    assert gate(slow, BASE)
    assert not gate(slow, BASE, check_latency=False)

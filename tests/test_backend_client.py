import pytest

from nanodesk.tools.backend import BackendError


def test_retries_transient_failures(backend, backend_app):
    backend_app.state.fail_next = 2
    assert backend.get_usage("c-1001")["plan"] == "basic-20gb"


def test_gives_up_after_max_attempts(backend, backend_app):
    backend_app.state.fail_next = 5
    with pytest.raises(BackendError) as err:
        backend.get_usage("c-1001")
    assert err.value.retryable


def test_same_key_acts_once(backend):
    first = backend.send_invoice_copy("c-1001", "2026-11", "email", key="k1")
    second = backend.send_invoice_copy("c-1001", "2026-11", "email", key="k1")
    assert second["replayed"] and second["month"] == first["month"]
    assert backend.stats() == {"invoice_copy": 1}


def test_retried_write_after_503_acts_once(backend, backend_app):
    backend_app.state.fail_next = 1
    backend.open_ticket("c-1001", "internet_slow", "lenta", key="k2")
    assert backend.stats() == {"ticket": 1}

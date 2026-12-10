"""HTTP client for the (mock) corporate backend: timeouts, retries, idempotency keys.

Retrying a POST is only safe because every mutating request carries the same
``Idempotency-Key`` on each attempt; the backend replays the first result.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

RETRYABLE_STATUS = {429, 502, 503, 504}


class BackendError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class BackendClient:
    def __init__(
        self,
        http: httpx.Client,
        *,
        attempts: int = 3,
        base_delay_s: float = 0.2,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.http = http
        self.attempts = attempts
        self.base_delay_s = base_delay_s
        self.sleep = sleep

    @classmethod
    def from_url(cls, base_url: str, timeout_s: float = 5.0, **kwargs: Any) -> BackendClient:
        return cls(httpx.Client(base_url=base_url, timeout=timeout_s), **kwargs)

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        last: BackendError | None = None
        for attempt in range(self.attempts):
            try:
                resp = self.http.request(method, path, json=json, headers=headers)
            except httpx.TransportError as exc:  # timeouts, connection resets
                last = BackendError(f"{method} {path}: {type(exc).__name__}", retryable=True)
            else:
                if resp.status_code in RETRYABLE_STATUS:
                    last = BackendError(
                        f"{method} {path} -> {resp.status_code}",
                        status=resp.status_code,
                        retryable=True,
                    )
                elif resp.status_code >= 400:
                    raise BackendError(
                        f"{method} {path} -> {resp.status_code}: {resp.text[:200]}",
                        status=resp.status_code,
                    )
                else:
                    return resp.json()
            if attempt < self.attempts - 1:
                self.sleep(self.base_delay_s * 2**attempt)
        assert last is not None
        raise last

    # --- endpoints ---------------------------------------------------------------

    def get_customer(self, customer_id: str) -> dict[str, Any]:
        return self._request("GET", f"/customers/{customer_id}")

    def get_usage(self, customer_id: str) -> dict[str, Any]:
        return self._request("GET", f"/customers/{customer_id}/usage")

    def send_invoice_copy(
        self, customer_id: str, month: str, channel: str, *, key: str
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/customers/{customer_id}/invoices/{month}/copy",
            json={"channel": channel},
            idempotency_key=key,
        )

    def open_ticket(
        self, customer_id: str, category: str, description: str, *, key: str
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/tickets",
            json={"customer_id": customer_id, "category": category, "description": description},
            idempotency_key=key,
        )

    def change_plan(self, customer_id: str, plan: str, *, key: str) -> dict[str, Any]:
        return self._request(
            "POST", f"/customers/{customer_id}/plan", json={"plan": plan}, idempotency_key=key
        )

    def stats(self) -> dict[str, int]:
        return self._request("GET", "/_stats")

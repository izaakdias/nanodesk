"""Idempotency for mutating tool calls.

The same key is used twice: the agent caches the result locally (so a replayed
graph node or a model that repeats a call does not act twice), and the key is
sent to the backend as ``Idempotency-Key`` (so a retried HTTP request does not
act twice either).
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from typing import Any, Protocol


def idempotency_key(
    *, tenant_id: str, customer_id: str, thread_id: str, tool: str, args: dict[str, Any]
) -> str:
    payload = json.dumps(
        {"t": tenant_id, "c": customer_id, "th": thread_id, "tool": tool, "args": args},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:32]


class IdempotencyStore(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def put(self, key: str, value: dict[str, Any]) -> None: ...


class InMemoryIdempotencyStore:
    """Process-local store. Production swaps this for Postgres (see roadmap)."""

    def __init__(self, ttl_seconds: float = 86_400, clock: Callable[[], float] = time.monotonic):
        self._ttl = ttl_seconds
        self._clock = clock
        self._data: dict[str, tuple[float, dict[str, Any]]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        item = self._data.get(key)
        if item is None:
            return None
        stored_at, value = item
        if self._clock() - stored_at > self._ttl:
            del self._data[key]
            return None
        return value

    def put(self, key: str, value: dict[str, Any]) -> None:
        self._data[key] = (self._clock(), value)


def run_once(
    store: IdempotencyStore, key: str, fn: Callable[[], dict[str, Any]]
) -> tuple[dict[str, Any], bool]:
    """Run ``fn`` unless a successful result for ``key`` exists. Returns (result, replayed)."""
    cached = store.get(key)
    if cached is not None:
        return cached, True
    result = fn()
    if result.get("ok", True) is not False:  # business rejections may be retried later
        store.put(key, result)
    return result, False

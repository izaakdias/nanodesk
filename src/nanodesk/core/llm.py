"""Model access through LiteLLM: one interface, any provider, ordered fallbacks.

``ScriptedLLM`` replays canned responses. Tests use it, and the eval runner's
``--oracle`` mode uses it to self-test the harness without spending tokens.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    raw_arguments: str


@dataclass(frozen=True)
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    cost_usd: float = 0.0
    latency_ms: float = 0.0


class LLMUnavailable(RuntimeError):
    pass


class LLMClient(Protocol):
    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], models: list[str]
    ) -> LLMResponse: ...


class LiteLLMClient:
    def __init__(
        self, timeout_s: float = 30.0, temperature: float = 0.0, api_base: str | None = None
    ):
        self.timeout_s = timeout_s
        self.temperature = temperature
        # Set for a self-hosted OpenAI-compatible server (llama.cpp, vLLM), with
        # models named "openai/<served-name>".
        self.api_base = api_base

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], models: list[str]
    ) -> LLMResponse:
        import litellm  # imported lazily: slow to import, unused by most tests

        last_error: Exception | None = None
        for model in models:
            started = time.perf_counter()
            try:
                resp = litellm.completion(
                    model=model,
                    messages=messages,
                    tools=tools or None,
                    temperature=self.temperature,
                    timeout=self.timeout_s,
                    **({"api_base": self.api_base, "api_key": "not-needed"} if self.api_base else {}),
                )
            except Exception as exc:  # provider down, rate limit, bad key...
                log.warning("model call failed, trying fallback", extra={"fields": {"model": model}})
                last_error = exc
                continue
            latency_ms = (time.perf_counter() - started) * 1000
            try:
                cost = float(litellm.completion_cost(completion_response=resp) or 0.0)
            except Exception:
                cost = 0.0
            msg = resp.choices[0].message
            calls = [
                ToolCall(id=tc.id, name=tc.function.name, raw_arguments=tc.function.arguments or "{}")
                for tc in (msg.tool_calls or [])
            ]
            return LLMResponse(msg.content, calls, model=model, cost_usd=cost, latency_ms=latency_ms)
        raise LLMUnavailable(f"all models failed: {models}") from last_error


# --- scripted responses ----------------------------------------------------------

Step = LLMResponse | Callable[[list[dict[str, Any]]], LLMResponse]


def say(text: str) -> LLMResponse:
    return LLMResponse(content=text, model="scripted")


def call(name: str, **args: Any) -> LLMResponse:
    return calls((name, args))


def calls(*pairs: tuple[str, dict[str, Any]]) -> LLMResponse:
    return LLMResponse(
        content=None,
        tool_calls=[
            ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=n, raw_arguments=json.dumps(a))
            for n, a in pairs
        ],
        model="scripted",
    )


class ScriptedLLM:
    def __init__(self, script: list[Step], fallback: str = "Certo."):
        self._script = list(script)
        self._fallback = fallback
        self.seen: list[list[dict[str, Any]]] = []

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], models: list[str]
    ) -> LLMResponse:
        self.seen.append(messages)
        if not self._script:
            return say(self._fallback)
        step = self._script.pop(0)
        return step(messages) if callable(step) else step

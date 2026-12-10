from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from nanodesk.backend_mock.app import create_app as create_backend
from nanodesk.core.llm import ScriptedLLM, Step
from nanodesk.runtime import AgentRuntime
from nanodesk.tools.backend import BackendClient
from nanodesk.wiring import build_runtime


@pytest.fixture
def backend_app():
    return create_backend()


@pytest.fixture
def backend(backend_app) -> BackendClient:
    return BackendClient(TestClient(backend_app), sleep=lambda _s: None)


@pytest.fixture
def make_runtime(backend) -> Callable[..., AgentRuntime]:
    def make(script: list[Step], **kwargs) -> AgentRuntime:
        return build_runtime(llm=ScriptedLLM(script), backend=backend, **kwargs)

    return make

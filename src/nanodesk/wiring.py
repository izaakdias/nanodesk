"""Builds a runtime from its parts. One place, used by the API, the evals and the tests."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path
from typing import Any

from nanodesk.agents.graph import AgentDeps
from nanodesk.core.idempotency import IdempotencyStore, InMemoryIdempotencyStore
from nanodesk.core.llm import LLMClient
from nanodesk.core.tenancy import load_tenants
from nanodesk.runtime import AgentRuntime
from nanodesk.tools.backend import BackendClient
from nanodesk.tools.catalog import registry
from nanodesk.tools.kb import KnowledgeBase

ROOT = Path(__file__).resolve().parents[2]
TENANTS_DIR = ROOT / "configs" / "tenants"


def _resolve(path: Path | str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def build_runtime(
    *,
    llm: LLMClient,
    backend: BackendClient,
    tenants_dir: Path | str = TENANTS_DIR,
    extra_kb: Iterable[Path | str] = (),
    idem: IdempotencyStore | None = None,
    checkpointer: Any = None,
    today: Callable[[], date] = date.today,
) -> AgentRuntime:
    tenants = load_tenants(_resolve(tenants_dir), registry)
    extras = [_resolve(p) for p in extra_kb]
    kbs = {
        tid: KnowledgeBase.from_paths(([_resolve(cfg.kb_dir)] if cfg.kb_dir else []) + extras)
        for tid, cfg in tenants.items()
    }
    deps = AgentDeps(
        llm=llm,
        registry=registry,
        tenants=tenants,
        backend=backend,
        kbs=kbs,
        idem=idem or InMemoryIdempotencyStore(),
        today=today,
    )
    return AgentRuntime(deps, checkpointer)

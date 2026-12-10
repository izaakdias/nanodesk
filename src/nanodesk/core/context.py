from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nanodesk.tools.backend import BackendClient
    from nanodesk.tools.kb import KnowledgeBase


@dataclass(frozen=True)
class ToolContext:
    """What a tool may know about the caller. Identity comes from the session,
    never from model-generated arguments, so the model cannot act on another account."""

    tenant_id: str
    customer_id: str
    backend: BackendClient
    kb: KnowledgeBase
    idempotency_key: str = ""

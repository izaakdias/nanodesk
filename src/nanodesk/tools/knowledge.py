from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from nanodesk.core.context import ToolContext
from nanodesk.core.registry import Risk
from nanodesk.tools.catalog import registry


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=3, max_length=200, description="Pergunta em linguagem natural")


@registry.tool(risk=Risk.READ, scopes={"kb:read"}, mask_output=False)
def search_kb(args: SearchArgs, ctx: ToolContext) -> dict[str, Any]:
    """Search the business's knowledge base (plans, prices, policies, opening hours, FAQ).
    Use it before answering any question about products or rules. Returns short passages
    with their source; quote only what the passages say."""
    hits = ctx.kb.search(args.query)
    return {"ok": True, "passages": hits} if hits else {"ok": True, "passages": [], "note": "no match"}

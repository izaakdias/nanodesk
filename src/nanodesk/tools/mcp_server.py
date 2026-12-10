"""Expose the tool registry as an MCP server, so any MCP client (an ADK agent, Claude,
an IDE) can use the same tools the LangGraph agent uses.

Policy still applies here: by default only read-only tools are published, because an
MCP client has no approval step of ours in front of it. ``--allow-writes`` is for
local development only.

    python -m nanodesk.tools.mcp_server            # stdio
    python -m nanodesk.tools.mcp_server --allow-writes
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from nanodesk.core.context import ToolContext
from nanodesk.core.idempotency import idempotency_key
from nanodesk.core.registry import Risk, ToolRegistry, ToolSpec
from nanodesk.tools.backend import BackendClient
from nanodesk.tools.catalog import registry as default_registry
from nanodesk.tools.kb import KnowledgeBase

ContextFactory = Callable[[ToolSpec, dict[str, Any]], ToolContext]


def _adapter(spec: ToolSpec, make_ctx: ContextFactory) -> Callable[..., dict[str, Any]]:
    def tool(args):  # type: ignore[no-untyped-def]
        return spec.handler(args, make_ctx(spec, args.model_dump()))

    tool.__annotations__ = {"args": spec.args_model, "return": dict[str, Any]}
    tool.__name__ = spec.name
    return tool


def build_server(
    make_ctx: ContextFactory, *, registry: ToolRegistry = default_registry, allow_writes: bool = False
) -> MCPServer:
    server = MCPServer("nanodesk-tools", instructions="Customer-service tools for the demo telco.")
    for spec in registry:
        if spec.mutating and not allow_writes:
            continue
        server.add_tool(
            _adapter(spec, make_ctx),
            name=spec.name,
            description=spec.description,
            annotations=ToolAnnotations(
                readOnlyHint=spec.risk is Risk.READ,
                destructiveHint=spec.risk is Risk.IRREVERSIBLE,
                idempotentHint=spec.idempotent or spec.risk is Risk.READ,
            ),
        )
    return server


def env_context_factory() -> ContextFactory:
    backend = BackendClient.from_url(os.environ.get("NANODESK_BACKEND_URL", "http://localhost:8081"))
    tenant = os.environ.get("NANODESK_DEFAULT_TENANT", "telco")
    customer = os.environ.get("NANODESK_DEMO_CUSTOMER_ID", "c-1001")
    kb = KnowledgeBase.from_paths([os.environ.get("NANODESK_KB_DIR", f"configs/kb/{tenant}")])

    def make(spec: ToolSpec, args: dict[str, Any]) -> ToolContext:
        key = idempotency_key(
            tenant_id=tenant, customer_id=customer, thread_id="mcp", tool=spec.name, args=args
        )
        return ToolContext(tenant, customer, backend, kb, key)

    return make


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-writes", action="store_true")
    opts = parser.parse_args()
    build_server(env_context_factory(), allow_writes=opts.allow_writes).run("stdio")


if __name__ == "__main__":
    main()

import anyio

from nanodesk.core.context import ToolContext
from nanodesk.tools.kb import KnowledgeBase
from nanodesk.tools.mcp_server import build_server


def _names(server):
    return {t.name for t in anyio.run(server.list_tools)}


def test_only_read_tools_by_default(backend):
    server = build_server(lambda spec, args: ToolContext("telco", "c-1001", backend, KnowledgeBase()))
    assert _names(server) == {"get_usage", "search_kb"}


def test_writes_only_when_allowed(backend):
    server = build_server(
        lambda spec, args: ToolContext("telco", "c-1001", backend, KnowledgeBase()), allow_writes=True
    )
    assert "change_plan" in _names(server)

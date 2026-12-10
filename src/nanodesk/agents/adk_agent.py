"""Google ADK agent over the same MCP tools (week 5 on the roadmap).

Plan:
- ``google-adk`` as an optional dependency group (``pip install -e .[adk]``).
- An ``LlmAgent`` whose tools come from ``MCPToolset`` pointed at
  ``python -m nanodesk.tools.mcp_server`` (stdio), so ADK and LangGraph share one
  tool layer and one policy.
- The approval step re-implemented with ADK's tool-confirmation hook, and the same
  eval cases run through ``adk eval`` to compare both runtimes on one table.

Kept as a stub on purpose: the LangGraph runtime, the guards and the eval gate come
first, and this file should only be written against a pinned ADK version.
"""

from __future__ import annotations


def build_adk_agent() -> None:
    raise NotImplementedError("ADK runtime is on the roadmap: see docs/roadmap.md, week 5")

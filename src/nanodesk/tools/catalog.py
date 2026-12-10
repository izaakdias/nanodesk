"""The default tool registry. Importing this module registers every built-in tool."""

from nanodesk.core.registry import ToolRegistry

registry = ToolRegistry()

from nanodesk.tools import knowledge, telco  # noqa: E402, F401  (registers tools)

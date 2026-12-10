# ADR 0001: Tools live behind a registry and MCP, not inside a framework

## Context
Roles ask for LangGraph, Google ADK, or "a comparable framework". Tool contracts,
safety rules and business logic outlive any one framework.

## Decision
Tools are plain functions registered in `ToolRegistry` with risk, scopes, idempotency
and eval coverage. The LangGraph agent consumes them directly; any other runtime
(ADK, an IDE, Claude) consumes them through the MCP server built from the same registry.

## Consequences
- Switching or adding a runtime does not touch tools, rules or evals.
- The MCP server needs its own policy: it exposes read-only tools unless explicitly
  started with `--allow-writes`, because MCP clients bypass our approval step.

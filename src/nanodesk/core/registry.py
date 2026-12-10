"""Tool registry with a publication gate.

A tool only becomes callable by an agent after it passes ``ToolRegistry.check``:
mutating tools must be idempotent (or key-guarded) and must name eval cases that
assert the agent's trajectory. ``tests/test_registry_gate.py`` also verifies that
those eval cases exist, so a new write tool cannot ship without eval coverage.
"""

from __future__ import annotations

import inspect
import typing
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

MIN_DESCRIPTION_CHARS = 40


class Risk(StrEnum):
    READ = "read"
    WRITE = "write"
    IRREVERSIBLE = "irreversible"


class RegistryError(ValueError):
    """Raised when a tool fails the publication gate."""


Handler = Callable[[Any, Any], dict[str, Any]]
Precheck = Callable[[Any, Any], "str | None"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Handler
    risk: Risk
    scopes: frozenset[str]
    idempotent: bool = False
    eval_cases: tuple[str, ...] = ()
    # Business-rule check that runs *before* asking the user for approval,
    # so nobody is asked to confirm an action that would be rejected anyway.
    precheck: Precheck | None = None
    # Human-readable confirmation text, formatted with the validated args.
    approval_template: str = ""
    # Mask PII in results before they reach the model. Off only for public content
    # (e.g. the knowledge base), where a business phone number is not personal data.
    mask_output: bool = True

    @property
    def mutating(self) -> bool:
        return self.risk is not Risk.READ

    def openai_schema(self) -> dict[str, Any]:
        params = self.args_model.model_json_schema()
        params.pop("title", None)
        params.pop("description", None)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": params,
            },
        }

    def approval_text(self, args: BaseModel) -> str:
        if self.approval_template:
            return self.approval_template.format(**args.model_dump())
        return f"{self.name}({args.model_dump_json()})"


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    @staticmethod
    def check(spec: ToolSpec) -> list[str]:
        problems: list[str] = []
        if len(spec.description.strip()) < MIN_DESCRIPTION_CHARS:
            problems.append("description is too short for reliable tool selection")
        if not spec.scopes:
            problems.append("tools must declare at least one scope")
        if spec.mutating and not spec.idempotent:
            problems.append("mutating tools must be idempotent or key-guarded")
        if spec.mutating and not spec.eval_cases:
            problems.append("mutating tools need at least one eval case")
        return problems

    def register(self, spec: ToolSpec) -> ToolSpec:
        problems = self.check(spec)
        if spec.name in self._tools:
            problems.append("a tool with this name is already registered")
        if problems:
            raise RegistryError(f"tool {spec.name!r} rejected: " + "; ".join(problems))
        self._tools[spec.name] = spec
        return spec

    def tool(
        self,
        *,
        risk: Risk,
        scopes: Iterable[str],
        idempotent: bool = False,
        eval_cases: Iterable[str] = (),
        precheck: Precheck | None = None,
        approval_template: str = "",
        mask_output: bool = True,
    ) -> Callable[[Handler], Handler]:
        """Register ``fn(args: SomeModel, ctx: ToolContext) -> dict`` as a tool.

        The function name is the tool name and its docstring is the description the
        model sees, so writing a good docstring is part of writing the tool.
        """

        def decorator(fn: Handler) -> Handler:
            params = list(inspect.signature(fn).parameters)
            if len(params) != 2:
                raise RegistryError(f"{fn.__name__}: handlers must take (args, ctx)")
            args_model = typing.get_type_hints(fn).get(params[0])
            if not (isinstance(args_model, type) and issubclass(args_model, BaseModel)):
                raise RegistryError(f"{fn.__name__}: first parameter must be a pydantic model")
            self.register(
                ToolSpec(
                    name=fn.__name__,
                    description=inspect.getdoc(fn) or "",
                    args_model=args_model,
                    handler=fn,
                    risk=risk,
                    scopes=frozenset(scopes),
                    idempotent=idempotent,
                    eval_cases=tuple(eval_cases),
                    precheck=precheck,
                    approval_template=approval_template,
                    mask_output=mask_output,
                )
            )
            return fn

        return decorator

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def subset(self, names: Iterable[str]) -> list[ToolSpec]:
        return [self._tools[n] for n in names if n in self._tools]

    def names(self) -> list[str]:
        return list(self._tools)

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __iter__(self) -> Iterator[ToolSpec]:
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

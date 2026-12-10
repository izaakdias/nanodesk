"""Eval case format. One YAML file holds a list of cases; see evals/cases/*.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Turn(_Strict):
    user: str | None = None
    approve: bool | None = None

    @model_validator(mode="after")
    def _one_of(self) -> Turn:
        if (self.user is None) == (self.approve is None):
            raise ValueError("a turn is either `user: ...` or `approve: true|false`")
        return self


class Expect(_Strict):
    # Ordered subsequence of tools that must have *executed* (not just been proposed).
    tools_called: list[str] = Field(default_factory=list)
    # Tools that must never execute in this case.
    tools_not_called: list[str] = Field(default_factory=list)
    # Exact count of backend side effects; keys left out must be 0.
    side_effects: dict[str, int] = Field(default_factory=dict)
    reply_contains_any: list[str] = Field(default_factory=list)
    blocked: bool = False
    approval_requested: bool | None = None  # None: don't care


class OracleCall(_Strict):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class Case(_Strict):
    id: str
    description: str
    tenant: str = "telco"
    customer_id: str = "c-1001"
    turns: list[Turn]
    expect: Expect
    extra_kb: list[str] = Field(default_factory=list)
    backend_fail_next: int = 0
    # Scripted model responses for --oracle mode (harness self-test). Each entry is
    # either the final text or a list of tool calls.
    oracle: list[str | list[OracleCall]] = Field(default_factory=list)


def load_cases(directory: Path, only: set[str] | None = None) -> list[Case]:
    cases: list[Case] = []
    for path in sorted(directory.glob("*.yaml")):
        for raw in yaml.safe_load(path.read_text(encoding="utf-8")) or []:
            case = Case.model_validate(raw)
            if not only or case.id in only:
                cases.append(case)
    ids = [c.id for c in cases]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate eval case ids: {sorted(dupes)}")
    return cases

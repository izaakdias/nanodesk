"""CI gate: every mutating tool must be covered by eval cases that actually exist."""

from evals.run import CASES_DIR
from evals.schema import load_cases
from nanodesk.tools.catalog import registry


def test_every_mutating_tool_has_existing_eval_cases():
    case_ids = {c.id for c in load_cases(CASES_DIR)}
    missing = {
        spec.name: [c for c in spec.eval_cases if c not in case_ids]
        for spec in registry
        if spec.mutating
    }
    assert not {k: v for k, v in missing.items() if v}, f"eval cases missing: {missing}"


def test_every_tool_in_a_case_exists():
    names = set(registry.names())
    for case in load_cases(CASES_DIR):
        referenced = set(case.expect.tools_called) | set(case.expect.tools_not_called)
        assert referenced <= names, f"{case.id} references unknown tools {referenced - names}"

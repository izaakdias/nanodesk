import pytest
from pydantic import BaseModel

from nanodesk.core.registry import RegistryError, Risk, ToolRegistry
from nanodesk.tools.catalog import registry


class Args(BaseModel):
    x: int


LONG = "Does something useful for the customer, described at length for the model."


def test_mutating_tool_must_be_idempotent():
    reg = ToolRegistry()
    with pytest.raises(RegistryError, match="idempotent"):

        @reg.tool(risk=Risk.WRITE, scopes={"s"}, eval_cases=("c",))
        def write(args: Args, ctx) -> dict:
            """Does something useful for the customer, described at length for the model."""
            return {}


def test_mutating_tool_must_have_eval_cases():
    reg = ToolRegistry()
    with pytest.raises(RegistryError, match="eval case"):

        @reg.tool(risk=Risk.WRITE, scopes={"s"}, idempotent=True)
        def write(args: Args, ctx) -> dict:
            """Does something useful for the customer, described at length for the model."""
            return {}


def test_short_description_is_rejected():
    reg = ToolRegistry()
    with pytest.raises(RegistryError, match="description"):

        @reg.tool(risk=Risk.READ, scopes={"s"})
        def read(args: Args, ctx) -> dict:
            """Reads."""
            return {}


def test_openai_schema_shape():
    spec = registry.get("send_invoice_copy")
    schema = spec.openai_schema()
    assert schema["type"] == "function"
    params = schema["function"]["parameters"]
    assert params["properties"]["month"]["pattern"]
    assert params["additionalProperties"] is False


def test_builtin_tools_registered():
    assert {"get_usage", "search_kb", "send_invoice_copy", "open_ticket", "change_plan"} <= set(
        registry.names()
    )

from __future__ import annotations

from typing import Any

import pytest

from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.schema.spec_caller_input_schema import spec_caller_input_schema
from django_service_specs.specs.context_arguments import ContextArguments
from django_service_specs.types.value_formatter import ValueFormatter
from tests.dispatch.utils import CALLER, a_view, read_by_view


def offering() -> AudienceProjection:
    amount = ValueFormatter(str, "string", raw_on_request=True)
    return AudienceProjection(fields={"net": FieldMarking.formatted(amount)})


def split(arguments: dict[str, Any], projection: AudienceProjection) -> Any:
    from django_service_specs import split_raw_values

    return split_raw_values(arguments, projection)


@pytest.mark.parametrize("value", [True, False, None, "yes"])
def test_a_tool_that_does_not_offer_it_keeps_its_own_argument(value: Any) -> None:
    projection = AudienceProjection(fields={"net": FieldMarking.timestamp()})
    arguments = {"raw_values": value, "q": "a"}

    remaining, shown = split(arguments, projection)

    assert remaining == {"raw_values": value, "q": "a"}
    assert shown is projection


@pytest.mark.parametrize(
    "sent", [{}, {"raw_values": None}, {"raw_values": False}], ids=["absent", "null", "false"]
)
def test_not_asked_for_is_formatted(sent: dict[str, Any]) -> None:
    projection = offering()

    remaining, shown = split({"q": "a", **sent}, projection)

    assert remaining == {"q": "a"}
    assert shown is projection


def test_true_is_the_raw_projection() -> None:
    projection = offering()
    arguments = {"q": "a", "raw_values": True}

    remaining, shown = split(arguments, projection)

    assert remaining == {"q": "a"}
    assert shown == projection.raw()
    assert shown.formatter("net") is None
    assert arguments == {"q": "a", "raw_values": True}


@pytest.mark.parametrize("value", [0, 1, 0.0, "true", "", [], {}])
def test_anything_else_is_refused_at_its_name(value: Any) -> None:
    with pytest.raises(InvalidArguments) as refused:
        split({"raw_values": value}, offering())

    assert refused.value.detail == {"raw_values": ["Expected a boolean."]}
    assert refused.value.detail["raw_values"][0].code == "invalid"


def test_a_context_argument_of_that_name_reaches_build_only_where_it_is_not_offered() -> None:
    built: list[dict[str, Any]] = []

    def build(*, arguments: dict[str, Any]) -> dict[str, Any]:
        built.append(dict(arguments))
        return {"view": a_view(id=arguments["id"])}

    parameters = Parameters.of(
        Parameter("id", "integer", required=True), Parameter("raw_values", "boolean")
    )
    spec = read_by_view(context_arguments=ContextArguments(parameters=parameters, build=build))
    sent = {"id": 4, "raw_values": True}

    for projection in (AudienceProjection(), offering()):
        remaining, _ = split(sent, projection)
        assert dispatch(spec, principal=CALLER, arguments=remaining).value == {"row": 4}

    assert built == [sent, {"id": 4}]
    assert "raw_values" in spec_caller_input_schema(spec)["properties"]

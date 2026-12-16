from __future__ import annotations

from typing import Any

import pytest

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.value_formatter import ValueFormatter


def schema_of(projection: AudienceProjection) -> Any:
    from django_service_specs import raw_values_schema

    return raw_values_schema(projection)


def listed(projection: AudienceProjection) -> list[str]:
    """The fields the description names, each with what it says of its unit."""
    return schema_of(projection)["description"].partition("Fields it changes: ")[2][:-1].split("; ")


def test_it_is_an_optional_boolean_that_says_when_to_ask() -> None:
    from tests.output.raw_values import invoice_projection

    schema = schema_of(invoice_projection())

    assert schema.keys() == {"type", "description"}
    assert schema["type"] == "boolean"
    assert schema["description"].startswith(
        "Send true to add, average, sort or chart the fields below, or to bind a widget to them"
    )


def test_it_names_every_field_it_changes_with_its_unit_and_no_other() -> None:
    from tests.output.raw_values import invoice_projection

    assert listed(invoice_projection()) == [
        "net (US dollars)",
        "fee (US dollars)",
        "due_at",
        "state",
        "total (Net)",
        "total.net (US dollars)",
        "customer.net (US dollars)",
        "lines.net (US dollars)",
    ]


def opted() -> ValueFormatter:
    return ValueFormatter(str, "string", raw_on_request=True)


def below(marking: FieldMarking | None) -> AudienceProjection:
    """An opted-in ``net`` under a ``total`` marked as given."""
    return AudienceProjection(
        fields={} if marking is None else {"total": marking},
        nested={"total": AudienceProjection(fields={"net": FieldMarking.formatted(opted())})},
    )


@pytest.mark.parametrize(
    ("marking", "names"),
    [
        (None, ["total.net"]),
        (FieldMarking.handle(), ["total.net"]),
        (
            FieldMarking(FieldAudience.HANDLE, formatter=ValueFormatter(str, "string")),
            ["total.net"],
        ),
        (FieldMarking.hidden(), None),
        (FieldMarking.formatted(ValueFormatter(str, "string")), None),
    ],
    ids=["unmarked", "handle", "formatted-handle", "hidden", "formatted"],
)
def test_it_agrees_with_what_the_projection_offers(
    marking: FieldMarking | None, names: list[str] | None
) -> None:
    projection = below(marking)

    assert projection.offers_raw_values() is (names is not None)
    if names is None:
        assert schema_of(projection) is None
    else:
        assert listed(projection) == names


def test_a_deep_field_is_named_by_its_whole_path() -> None:
    deep = AudienceProjection(nested={"order": below(None)})

    assert listed(deep) == ["order.total.net"]

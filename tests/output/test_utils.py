from __future__ import annotations

from typing import Any

import pytest

from django_service_specs.types.value_formatter import ValueFormatter


@pytest.mark.parametrize(
    ("schema", "unit"),
    [
        (None, None),
        ({"examples": ["$1"]}, None),
        ({"description": ""}, None),
        ({"description": "US dollars"}, "US dollars"),
        ({"description": "US dollars."}, "US dollars"),
    ],
)
def test_the_unit_is_the_formatters_description(
    schema: dict[str, Any] | None, unit: str | None
) -> None:
    from django_service_specs.output.utils import formatted_unit

    assert formatted_unit(ValueFormatter(str, "string", schema)) == unit


OBJECT = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}


@pytest.mark.parametrize(
    ("schema", "admitted", "refused"),
    [
        ({"type": "integer"}, 1, True),
        ({"type": "number"}, 1.5, "1.5"),
        ({"type": ["string", "null"]}, None, 1),
        ({"enum": ["a"]}, "a", "b"),
        ({"const": "a"}, "a", "b"),
        ({"anyOf": [{"type": "string"}, {"type": "null"}]}, "a", 1),
        ({"oneOf": [{"const": "a"}, {"const": "b"}]}, "a", "c"),
        ({"oneOf": [{"type": "string"}, {"const": "b"}]}, "a", "b"),
        ({"type": "array", "items": {"type": "string"}}, ["a"], [1]),
        (OBJECT, {"a": "x"}, {}),
        (OBJECT, {"a": "x"}, {"a": 1}),
    ],
)
def test_the_suites_schema_reader_refuses_what_json_schema_does(
    schema: dict[str, Any], admitted: Any, refused: Any
) -> None:
    from tests.output.raw_values import admits

    assert admits(schema, admitted)
    assert not admits(schema, refused)

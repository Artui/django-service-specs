from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from django_service_specs.output.annotate_output_schema import annotate_output_schema
from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.output.output import Output, OutputField
from django_service_specs.output.project_payload import project_payload
from django_service_specs.schema.output_schema import output_schema
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.value_formatter import ValueFormatter
from tests.dispatch.test_audience_projection_for_spec import of
from tests.output.raw_values import admits
from tests.output.test_project_payload import invoice_projection
from tests.output.utils import HANDLE_DESCRIPTION, INVOICE, PROJECTED_SCHEMA

LABELS = {"PENDING_REVIEW": "Awaiting review", 1: "Low"}
HIDDEN_ETAG = AudienceProjection(fields={"etag": FieldMarking.hidden()})
TIMESTAMP = ValueFormatter.timestamp()
LOCAL_TIME = {"examples": ["31 Jan 2026 14:05"], "type": "string"}
# Every keyword the drafts 3 to 2020-12 meta-schemas define, bar the annotations.
STANDARD_VALUE_KEYWORDS = frozenset(
    [
        "$anchor",
        "$defs",
        "$dynamicAnchor",
        "$dynamicRef",
        "$id",
        "$recursiveAnchor",
        "$recursiveRef",
        "$ref",
        "$schema",
        "$vocabulary",
        "additionalItems",
        "additionalProperties",
        "allOf",
        "anyOf",
        "const",
        "contains",
        "contentEncoding",
        "contentMediaType",
        "contentSchema",
        "definitions",
        "dependencies",
        "dependentRequired",
        "dependentSchemas",
        "disallow",
        "divisibleBy",
        "else",
        "enum",
        "exclusiveMaximum",
        "exclusiveMinimum",
        "extends",
        "format",
        "id",
        "if",
        "items",
        "maxContains",
        "maxItems",
        "maxLength",
        "maxProperties",
        "maximum",
        "minContains",
        "minItems",
        "minLength",
        "minProperties",
        "minimum",
        "multipleOf",
        "not",
        "oneOf",
        "pattern",
        "patternProperties",
        "prefixItems",
        "properties",
        "propertyNames",
        "required",
        "then",
        "type",
        "unevaluatedItems",
        "unevaluatedProperties",
        "uniqueItems",
    ]
)


def annotate(schema: dict[str, Any], projection: AudienceProjection, **kwargs: Any) -> Any:
    return annotate_output_schema(schema, projection, **kwargs)


def titled(subschema: dict[str, Any], labels: dict[Any, str] = LABELS) -> Any:
    """``subschema`` as a property whose choices ``labels`` names, annotated."""
    schema = {"type": "object", "properties": {"p": subschema}}
    projection = AudienceProjection(choice_labels={"p": labels})
    return annotate(schema, projection)["properties"]["p"]


def test_mirrors_the_payload_projection_at_every_depth() -> None:
    schema = output_schema(INVOICE)

    annotated = annotate(schema, invoice_projection(), handle_description=HANDLE_DESCRIPTION)

    assert annotated == PROJECTED_SCHEMA


def test_leaves_the_schema_it_was_given_alone() -> None:
    schema = output_schema(INVOICE)

    annotate(schema, invoice_projection(), handle_description=HANDLE_DESCRIPTION)

    assert schema == output_schema(INVOICE)


def test_a_hidden_property_leaves_properties_and_required() -> None:
    schema = {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "etag": {"type": "string"}},
        "required": ["id", "etag"],
    }

    assert annotate(schema, HIDDEN_ETAG) == {
        "type": "object",
        "properties": {"id": {"type": "integer"}},
        "required": ["id"],
    }


def test_required_is_dropped_when_nothing_required_is_left() -> None:
    schema = {"type": "object", "properties": {"etag": {"type": "string"}}, "required": ["etag"]}

    assert annotate(schema, HIDDEN_ETAG) == {"type": "object", "properties": {}}


def test_a_list_schema_is_annotated_through_its_items() -> None:
    item = {"type": "object", "properties": {"id": {"type": "integer"}, "etag": {"type": "string"}}}

    assert annotate({"type": "array", "items": item}, HIDDEN_ETAG) == {
        "type": "array",
        "items": {"type": "object", "properties": {"id": {"type": "integer"}}},
    }


def test_a_schema_without_properties_is_returned_as_it_is() -> None:
    schema = {"type": "string"}

    assert annotate(schema, HIDDEN_ETAG) is schema


class TestPassingThrough:
    """Each condition of the early return, held by its own case."""

    def test_no_schema_is_still_no_schema(self) -> None:
        assert annotate_output_schema(None, HIDDEN_ETAG) is None

    def test_an_empty_projection_returns_the_schema_itself(self) -> None:
        schema = {"type": "object", "properties": {"etag": {"type": "string"}}}

        assert annotate(schema, AudienceProjection()) is schema


class TestDescriptions:
    SCHEMA: dict[str, Any] = {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "number": {"type": "string"}},
    }

    def test_an_unlabelled_handle_says_nothing_by_default(self) -> None:
        """What a reader should do with an identifier depends on the reader."""
        projection = AudienceProjection(fields={"id": FieldMarking.handle()})

        assert annotate(self.SCHEMA, projection)["properties"]["id"] == {"type": "integer"}

    def test_an_unlabelled_handle_takes_the_wording_supplied(self) -> None:
        """The second condition of the marking's own wording."""
        projection = AudienceProjection(fields={"id": FieldMarking.handle()})

        annotated = annotate(self.SCHEMA, projection, handle_description="Pass it on.")

        assert annotated["properties"]["id"] == {"type": "integer", "description": "Pass it on."}

    def test_the_markings_own_wording_wins(self) -> None:
        projection = AudienceProjection(fields={"id": FieldMarking.handle("The invoice handle.")})

        annotated = annotate(self.SCHEMA, projection, handle_description="Pass it on.")

        assert annotated["properties"]["id"]["description"] == "The invoice handle."

    def test_the_handle_wording_is_for_handles_only(self) -> None:
        """The first condition of the marking's own wording: an unmarked field has none."""
        projection = AudienceProjection(fields={"id": FieldMarking.handle()})

        annotated = annotate(self.SCHEMA, projection, handle_description="Pass it on.")

        assert annotated["properties"]["number"] == {"type": "string"}

    def test_a_label_carries_its_wording(self) -> None:
        projection = AudienceProjection(
            fields={"number": FieldMarking.label("The invoice number.")}, label="number"
        )

        annotated = annotate(self.SCHEMA, projection, handle_description="Pass it on.")

        assert annotated["properties"]["number"] == {
            "type": "string",
            "description": "The invoice number.",
        }


AWAITING = {"const": "PENDING_REVIEW", "title": "Awaiting review"}


class TestChoices:
    @pytest.mark.parametrize(
        ("subschema", "expected"),
        [
            pytest.param(
                {"type": "string", "enum": ["PENDING_REVIEW", "X"]},
                {"type": "string", "oneOf": [AWAITING, {"const": "X"}]},
                id="enum",
            ),
            pytest.param(
                {"type": "string", "enum": ["X", "Y"]},
                {"type": "string", "enum": ["X", "Y"]},
                id="enum-with-no-labelled-value",
            ),
            # The shape an ``X | None`` reaches a schema in from elsewhere.
            pytest.param(
                {"anyOf": [{"enum": ["PENDING_REVIEW"]}, {"type": "null"}]},
                {"anyOf": [{"oneOf": [AWAITING]}, {"type": "null"}]},
                id="union-member-by-member",
            ),
            pytest.param(
                {"oneOf": [{"type": "null"}, {"const": "PENDING_REVIEW"}, {"const": "X"}]},
                {"oneOf": [{"type": "null"}, AWAITING, {"const": "X"}]},
                id="one-of-entry-gains-its-title-in-place",
            ),
            pytest.param(
                {"oneOf": [{"const": "PENDING_REVIEW", "title": "Pending"}]},
                {"oneOf": [{"const": "PENDING_REVIEW", "title": "Pending"}]},
                id="one-of-entry-keeps-the-title-it-has",
            ),
            pytest.param(
                {"type": "array", "items": {"enum": ["PENDING_REVIEW"]}, "uniqueItems": True},
                {"type": "array", "items": {"oneOf": [AWAITING]}, "uniqueItems": True},
                id="array-through-its-items",
            ),
            pytest.param({"type": "string"}, {"type": "string"}, id="no-choice-keyword"),
        ],
    )
    def test_a_labelled_value_keeps_its_constant_and_carries_its_display(
        self, subschema: dict[str, Any], expected: dict[str, Any]
    ) -> None:
        assert titled(subschema) == expected

    def test_a_handle_is_titled_like_any_choice(self) -> None:
        schema = {"type": "object", "properties": {"s": {"enum": ["PENDING_REVIEW"]}}}
        projection = AudienceProjection(
            fields={"s": FieldMarking.handle()}, choice_labels={"s": LABELS}
        )

        assert annotate(schema, projection)["properties"]["s"] == {"oneOf": [AWAITING]}

    def test_a_field_with_no_labels_is_left_alone(self) -> None:
        subschema = {"type": "string", "enum": ["PENDING_REVIEW"]}
        schema = {"type": "object", "properties": {"s": subschema, "t": subschema}}
        projection = AudienceProjection(choice_labels={"s": LABELS})

        assert annotate(schema, projection)["properties"]["t"] == subschema

    def test_a_boolean_is_not_the_number_python_says_it_equals(self) -> None:
        assert titled({"enum": [True, 1]}) == {
            "oneOf": [{"const": True}, {"const": 1, "title": "Low"}]
        }

    def test_a_null_with_a_display_is_titled(self) -> None:
        assert titled({"enum": [None, 1]}, {None: "Unknown", 1: "Low"}) == {
            "oneOf": [{"const": None, "title": "Unknown"}, {"const": 1, "title": "Low"}]
        }

    @pytest.mark.parametrize(
        "choices",
        [
            ((None, "Unknown"), (1, "Low")),
            ((1, "Low"), (2, "Low")),
            ((1, "1"), (2, "High")),
        ],
        ids=["null-with-a-display", "shared-display", "display-restating-its-value"],
    )
    def test_every_projected_row_matches_exactly_one_entry(
        self, choices: tuple[tuple[Any, str], ...]
    ) -> None:
        field = OutputField("p", "integer", choices=choices, nullable=True)
        projection = of(field)
        schema = annotate(output_schema(Output((field,))), projection)["properties"]["p"]

        for value, _display in choices:
            served = project_payload({"p": value}, projection)["p"]
            assert [entry["const"] for entry in schema["oneOf"]].count(served) == 1


class TestFormatters:
    """A formatter replaces what the property said about its value."""

    @staticmethod
    def formatted(
        subschema: dict[str, Any],
        marking: FieldMarking | None = None,
        **projection: Any,
    ) -> Any:
        """``subschema`` as the property ``due``, annotated."""
        fields = {"due": marking or FieldMarking.formatted(TIMESTAMP)}
        schema = {"type": "object", "properties": {"due": subschema}, "required": ["due"]}
        return annotate(schema, AudienceProjection(fields=fields, **projection))["properties"][
            "due"
        ]

    def test_a_formatted_field_is_described_as_what_it_produces(self) -> None:
        """A formatted local time is not the ``date-time`` the value was."""
        assert self.formatted({"type": "string", "format": "date-time"}) == LOCAL_TIME

    def test_a_title_and_a_description_survive(self) -> None:
        """Both annotate the field rather than its value."""
        subschema = {
            "type": "string",
            "format": "date-time",
            "title": "Due",
            "description": "When it is due.",
            "examples": ["2026-01-31T14:05:09Z"],
        }

        assert self.formatted(subschema) == {
            "title": "Due",
            "description": "When it is due.",
            **LOCAL_TIME,
        }

    def test_the_formatters_fragment_merges_over_what_is_carried(self) -> None:
        marking = FieldMarking.formatted(
            ValueFormatter(str, produces="string", schema={"title": "Due date"})
        )

        assert self.formatted({"type": "string", "title": "Due"}, marking) == {
            "title": "Due date",
            "type": "string",
        }

    def test_the_markings_description_still_wins(self) -> None:
        marking = FieldMarking.formatted(TIMESTAMP, "In the caller's zone.")

        assert self.formatted({"type": "string", "description": "UTC."}, marking) == {
            "description": "In the caller's zone.",
            **LOCAL_TIME,
        }

    def test_a_formatter_wins_over_the_choice_titles(self) -> None:
        """Everything the property said about its value goes, its titled choices with it."""
        subschema = {"type": "integer", "oneOf": [{"const": 1, "title": "Low"}]}
        marking = FieldMarking.formatted(ValueFormatter(str, produces="number"))

        assert self.formatted(subschema, marking, choice_labels={"due": {1: "Low"}}) == {
            "type": "number"
        }

    def test_the_formatters_own_values_are_not_titled(self) -> None:
        """What the formatter declares is what it produces."""
        produced = ValueFormatter(str, produces="string", schema={"enum": ["a", "b"]})
        marking = FieldMarking.formatted(produced)

        assert self.formatted(
            {"type": "string", "enum": ["a", "b"]}, marking, choice_labels={"due": {"a": "Alpha"}}
        ) == {"type": "string", "enum": ["a", "b"]}

    def test_a_hidden_field_is_dropped_whatever_formats_it(self) -> None:
        """The schema's mirror of the payload test of that name."""
        schema = {
            "type": "object",
            "properties": {"id": {"type": "integer"}, "due": {"type": "string"}},
            "required": ["id", "due"],
        }
        hidden = FieldMarking(FieldAudience.HIDDEN, formatter=TIMESTAMP)

        assert annotate(schema, AudienceProjection(fields={"due": hidden})) == {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        }

    def test_a_formatter_replaces_a_nested_object(self) -> None:
        subschema = {"type": "object", "properties": {"cost": {"type": "string"}}}
        child = AudienceProjection(fields={"cost": FieldMarking.hidden()})

        assert self.formatted(subschema, nested={"due": child}) == LOCAL_TIME

    def test_a_handle_is_never_formatted(self) -> None:
        subschema = {"type": "string", "format": "date-time"}
        marking = FieldMarking(FieldAudience.HANDLE, formatter=TIMESTAMP)

        assert self.formatted(subschema, marking) == subschema

    @pytest.mark.parametrize(
        "subschema",
        [
            # A null is never formatted.
            pytest.param({"type": ["string", "null"], "format": "date-time"}, id="type-list"),
            pytest.param({"type": "null"}, id="null-alone"),
            pytest.param(
                {"anyOf": [{"type": "string", "format": "date-time"}, {"type": "null"}]},
                id="any-of-member",
            ),
            pytest.param({"enum": ["a", "b", None]}, id="enum"),
            pytest.param({"type": "string", "enum": ["a", None]}, id="enum-beside-a-type"),
            pytest.param({"const": None}, id="const"),
            pytest.param(
                {"oneOf": [{"const": "a", "title": "Alpha"}, {"const": None}]},
                id="one-of-const",
            ),
            pytest.param(
                {"oneOf": [{"const": "a", "title": "Alpha"}, {"type": "null"}]},
                id="one-of-type",
            ),
            pytest.param(
                {"anyOf": [{"type": ["string", "null"]}, {"type": "integer"}]},
                id="inside-an-any-of-member-type",
            ),
            pytest.param(
                {"anyOf": [{"enum": ["a", None]}, {"type": "integer"}]},
                id="inside-an-any-of-member-enum",
            ),
            pytest.param({"anyOf": [{"type": "string"}, True]}, id="any-of-true"),
            pytest.param({"anyOf": [{"type": "string"}, {}]}, id="any-of-empty"),
            pytest.param({"oneOf": [{"type": "string"}, True]}, id="one-of-true"),
            pytest.param({"oneOf": [{"type": "string"}, {}]}, id="one-of-empty"),
        ],
    )
    def test_a_null_the_property_admits_stays_admitted(self, subschema: dict[str, Any]) -> None:
        assert self.formatted(subschema) == {**LOCAL_TIME, "type": ["string", "null"]}

    @pytest.mark.parametrize(
        "subschema",
        [
            # The negative of each spelling above.
            pytest.param({"type": ["string", "integer"]}, id="type-list"),
            pytest.param({"anyOf": [{"type": "string"}, {"type": "integer"}]}, id="any-of"),
            pytest.param({"oneOf": [{"const": "a"}, {"const": "b"}]}, id="one-of"),
            pytest.param({"enum": ["a", "b"]}, id="enum"),
            pytest.param({"type": "string", "const": "a"}, id="const"),
            pytest.param({"anyOf": [{"type": "string"}, False]}, id="any-of-false"),
            pytest.param({"anyOf": [{"type": "string"}, "string"]}, id="any-of-no-schema"),
            pytest.param({"oneOf": [{"type": "string"}, False]}, id="one-of-false"),
            pytest.param({"oneOf": [{"type": "string"}, "string"]}, id="one-of-no-schema"),
        ],
    )
    def test_a_property_admitting_no_null_admits_none_after_formatting(
        self, subschema: dict[str, Any]
    ) -> None:
        assert self.formatted(subschema) == LOCAL_TIME

    def test_a_schema_stating_nothing_about_its_value_still_admits_null(self) -> None:
        """An ``any`` field is described as ``{}``."""
        for subschema in ({}, {"title": "Extra"}):
            assert self.formatted(subschema)["type"] == ["string", "null"]

    @pytest.mark.parametrize(
        "keyword",
        [
            "title",
            "description",
            "examples",
            "default",
            "$comment",
            "deprecated",
            "readOnly",
            "writeOnly",
        ],
    )
    def test_an_annotation_alone_states_nothing_about_the_value(self, keyword: str) -> None:
        """Each annotation keyword describes the field, not its value."""
        assert self.formatted({keyword: "x"})["type"] == ["string", "null"]

    @pytest.mark.parametrize(
        "subschema",
        [
            {"x-a": 1},
            {"x-a": 1, "description": "d"},
            {"example": "x"},
            {"nullable": False},
            {"anyOf": [{"type": "string"}, {"x-a": 1}]},
            {"oneOf": [{"type": "string"}, {"x-a": 1, "title": "t"}]},
        ],
        ids=["extension", "extension-and-annotation", "example", "nullable", "any-of", "one-of"],
    )
    def test_a_keyword_outside_json_schema_states_nothing_about_the_value(
        self, subschema: dict[str, Any]
    ) -> None:
        """Only the keywords JSON Schema defines say something about a value."""
        assert self.formatted(subschema)["type"] == ["string", "null"]

    @pytest.mark.parametrize("keyword", sorted(STANDARD_VALUE_KEYWORDS))
    def test_a_standard_keyword_beside_an_extension_still_states_the_value(
        self, keyword: str
    ) -> None:
        """Whichever draft spells it, an extension beside it does not open the field to a null."""
        assert self.formatted({keyword: [], "x-a": 1})["type"] == "string"

    def test_an_any_field_with_an_extension_sends_a_null_its_schema_admits(self) -> None:
        field = OutputField(
            "due", "any", json_schema_extra={"x-a": 1}, marking=FieldMarking.timestamp()
        )
        output, projection = Output((field,)), of(field)
        due = annotate(output_schema(output), projection)["properties"]["due"]

        for value in (None, "2026-01-31T14:05:09"):
            served = project_payload({"due": value}, projection)
            assert admits(due, served["due"]), served

    def test_a_field_that_cannot_be_null_refuses_the_null_beside_an_extension(self) -> None:
        field = OutputField(
            "due", "string", json_schema_extra={"x-a": 1}, marking=FieldMarking.timestamp()
        )
        output, projection = Output((field,)), of(field)
        due = annotate(output_schema(output), projection)["properties"]["due"]

        assert admits(due, project_payload({"due": "2026-01-31T14:05:09"}, projection)["due"])
        assert not admits(due, None)

    @pytest.mark.parametrize(
        "subschema",
        [
            {"$ref": "#/$defs/Status"},
            {"allOf": [{"$ref": "#/$defs/Status"}], "description": "s"},
            {"not": {"type": "null"}},
            {"properties": {"a": {"type": "string"}}, "required": ["a"]},
            {"format": "date-time"},
            {"items": {"type": "string"}},
            {"anyOf": [{"$ref": "#/$defs/A"}, {"$ref": "#/$defs/B"}]},
        ],
        ids=["ref", "allOf", "not", "properties", "format", "items", "anyOf-of-refs"],
    )
    def test_a_schema_stating_its_value_another_way_admits_no_null(
        self, subschema: dict[str, Any]
    ) -> None:
        """A reference, a composition, a negation or a shape says something about the value."""
        assert self.formatted(subschema)["type"] == "string"

    @pytest.mark.parametrize(
        ("declared", "subschema", "expected"),
        [
            # The type now admits a null, so an ``enum`` the formatter lists beside it must too.
            pytest.param(
                {"enum": ("a", "b")},
                {"type": ["string", "null"]},
                {"enum": ["a", "b", None], "type": ["string", "null"]},
                id="enum",
            ),
            pytest.param(
                {"enum": ["a", None]},
                {"type": ["string", "null"]},
                {"enum": ["a", None], "type": ["string", "null"]},
                id="enum-already-listing-none",
            ),
            pytest.param(
                {"enum": ["a", "b"]},
                {"type": "string"},
                {"enum": ["a", "b"], "type": "string"},
                id="enum-on-a-field-admitting-no-null",
            ),
            pytest.param(
                {"const": "n/a"},
                {"type": ["string", "null"]},
                {"enum": ["n/a", None], "type": ["string", "null"]},
                id="const",
            ),
            pytest.param(
                {"const": "a", "enum": ["a", "b"]},
                {"type": ["string", "null"]},
                {"enum": ["a", None], "type": ["string", "null"]},
                id="const-and-enum",
            ),
            pytest.param(
                {"const": None},
                {"type": ["string", "null"]},
                {"const": None, "type": ["string", "null"]},
                id="const-none",
            ),
            pytest.param(
                {"const": "a"},
                {"type": "string"},
                {"const": "a", "type": "string"},
                id="const-on-a-field-admitting-no-null",
            ),
        ],
    )
    def test_a_formatters_own_values_admit_the_null_its_field_does(
        self, declared: dict[str, Any], subschema: dict[str, Any], expected: dict[str, Any]
    ) -> None:
        produced = ValueFormatter(str, produces="string", schema=deepcopy(declared))

        assert self.formatted(subschema, FieldMarking.formatted(produced)) == expected
        assert produced.schema == declared

    def test_every_projected_row_meets_the_projected_schema(self) -> None:
        field = OutputField(
            "due", "string", format="date-time", nullable=True, marking=FieldMarking.timestamp()
        )
        output = Output((field,))
        projection = of(field)
        due = annotate(output_schema(output), projection)["properties"]["due"]
        json_type = {str: "string", type(None): "null"}

        for value in ("2026-01-31T14:05:09", None):
            served = project_payload({"due": value}, projection)["due"]
            assert json_type[type(served)] in due["type"]


class TestRawValues:
    """One schema for a call that asked for raw values and one that did not."""

    def test_an_opted_in_field_is_either_side_under_its_own_description(self) -> None:
        from tests.output.raw_values import invoice, invoice_projection

        schema = annotate(output_schema(invoice()), invoice_projection(), raw_values=True)

        assert schema["properties"]["net"] == {
            "title": "Net",
            "anyOf": [
                {"type": "string", "description": "US dollars.", "examples": ["$9.99"]},
                {
                    "type": "string",
                    "description": (
                        "Unformatted, sent when raw_values is true. Formatted: US dollars."
                    ),
                },
            ],
        }
        assert schema["properties"]["fee"]["description"] == "What the bank took."
        assert [side["type"] for side in schema["properties"]["fee"]["anyOf"]] == [
            ["string", "null"],
            ["number", "null"],
        ]
        assert schema["properties"]["due_at"]["anyOf"][1] == {
            "type": ["string", "null"],
            "format": "date-time",
            "description": "Unformatted, sent when raw_values is true.",
        }

    def test_the_raw_side_of_a_choice_titles_its_values(self) -> None:
        from tests.output.raw_values import invoice, invoice_projection

        schema = annotate(output_schema(invoice()), invoice_projection(), raw_values=True)

        assert schema["properties"]["state"]["anyOf"][1]["oneOf"] == [
            {"const": "PENDING_REVIEW", "title": "Awaiting review"},
            {"const": "PAID", "title": "Paid"},
        ]

    def test_a_field_inside_a_list_of_rows_is_either_side_too(self) -> None:
        from tests.output.raw_values import invoice, invoice_projection

        schema = annotate(output_schema(invoice()), invoice_projection(), raw_values=True)

        net = schema["properties"]["lines"]["items"]["properties"]["net"]
        assert [side.get("examples") for side in net["anyOf"]] == [["$9.99"], None]

    def test_the_raw_side_of_an_object_is_its_raw_payload_and_says_each_unit(self) -> None:
        from tests.output.raw_values import invoice, invoice_projection

        schema = annotate(output_schema(invoice()), invoice_projection(), raw_values=True)

        raw = schema["properties"]["total"]["anyOf"][1]
        assert raw["required"] == ["net", "iban", "note"]
        assert raw["properties"] == {
            "net": {
                "type": "string",
                "description": "Unformatted, sent when raw_values is true. Formatted: US dollars.",
            },
            "iban": {"type": "string"},
            "note": {"type": "string"},
        }

    @pytest.mark.parametrize("own", ["The net", "The net."])
    def test_a_nested_raw_fields_unit_follows_its_own_description(self, own: str) -> None:
        from tests.output.raw_values import dollars, summed

        schema = {"properties": {"total": {"properties": {"net": {"type": "string"}}}}}
        net = AudienceProjection(fields={"net": FieldMarking.formatted(dollars(), own)})
        projection = AudienceProjection(
            fields={"total": FieldMarking.formatted(summed())}, nested={"total": net}
        )

        raw = annotate(schema, projection, raw_values=True)["properties"]["total"]["anyOf"][1]

        assert raw["properties"]["net"]["description"] == (
            "The net. Unformatted, sent when raw_values is true. Formatted: US dollars."
        )

    @pytest.mark.parametrize("which", ["ROW", "NULLS"])
    def test_both_payloads_meet_it(self, which: str) -> None:
        from tests.output import raw_values
        from tests.output.raw_values import admits, invoice, invoice_projection

        projection = invoice_projection()
        schema = annotate(output_schema(invoice()), projection, raw_values=True)
        row = getattr(raw_values, which)

        formatted, raw = project_payload(row, projection), project_payload(row, projection.raw())

        assert formatted != raw
        assert admits(schema, formatted)
        assert admits(schema, raw)

    @pytest.mark.parametrize(
        "wrong",
        [
            {"net": 9.99},
            {"fee": True},
            {"state": 1},
            {"number": None},
            {"total": {"net": 1, "iban": "****5678", "note": "n"}},
            {"total": {"net": "9.99", "iban": 12345678, "note": "n"}},
            {"total": {"net": "9.99", "iban": "****5678"}},
            {"lines": [{"net": None, "iban": "****5678", "note": "n"}]},
        ],
    )
    def test_a_wrongly_typed_value_is_refused(self, wrong: dict[str, Any]) -> None:
        from tests.output.raw_values import RAW_ROW, admits, invoice, invoice_projection

        schema = annotate(output_schema(invoice()), invoice_projection(), raw_values=True)

        assert admits(schema, RAW_ROW)
        assert not admits(schema, {**RAW_ROW, **wrong})

    def test_without_it_the_formatted_side_is_the_whole_field(self) -> None:
        from tests.output.raw_values import (
            FORMATTED_ROW,
            RAW_ROW,
            admits,
            invoice,
            invoice_projection,
        )

        schema = annotate(output_schema(invoice()), invoice_projection())

        assert schema["properties"]["net"] == {
            "title": "Net",
            "type": "string",
            "description": "US dollars.",
            "examples": ["$9.99"],
        }
        assert admits(schema, FORMATTED_ROW)
        assert not admits(schema, RAW_ROW)

    def test_nothing_opted_in_changes_nothing(self) -> None:
        schema, projection = output_schema(INVOICE), invoice_projection()

        assert annotate(schema, projection, raw_values=True) == annotate(schema, projection)

from __future__ import annotations

import json

from django_service_specs import output_field_roles
from django_service_specs.dispatch.audience_projection_for_spec import audience_projection_for_spec
from django_service_specs.output.annotate_output_schema import annotate_output_schema
from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.output.output import Output, OutputField
from django_service_specs.schema.output_schema import output_schema
from django_service_specs.schema.spec_output_schema import spec_output_schema
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.value_formatter import ValueFormatter
from tests.dispatch.test_audience_projection_for_spec import Declares, listing
from tests.dispatch.utils import OPEN, RENAME, notes_of
from tests.output.utils import INVOICE

ANNOTATED = (
    '{"type": "object", "properties": {"id": {"type": "integer", "description": "Pass to '
    'refund."}, "number": {"type": "string"}, "due": {"examples": ["31 Jan 2026 14:05"], '
    '"type": ["string", "null"]}, "took": {"examples": ["1h 30m"], "type": "string"}, "total": '
    '{"examples": ["EUR 1.00"], "type": "string"}, "created": {"type": "string", "format": '
    '"date-time"}}, "required": ["id", "number", "due", "took", "total", "created"]}'
)
PAGED = (
    '{"type": "object", "properties": {"items": {"type": "array", "items": '
    + ANNOTATED
    + '}, "page": {"type": "integer"}, "totalPages": {"type": "integer"}, "hasNext": {"type": '
    '"boolean"}}, "required": ["items", "page", "totalPages", "hasNext"]}'
)


def money() -> ValueFormatter:
    return ValueFormatter(
        lambda amount: f"EUR {amount}",
        produces="string",
        schema={"examples": ["EUR 1.00"]},
        kind="amount",
    )


def ledger() -> Output:
    return Output(
        (
            OutputField("id", "integer", marking=FieldMarking.handle("Pass to refund.")),
            OutputField("number", "string", marking=FieldMarking.label()),
            OutputField("etag", "string", marking=FieldMarking.hidden()),
            OutputField(
                "due",
                "string",
                format="date-time",
                nullable=True,
                marking=FieldMarking.formatted(ValueFormatter.timestamp()),
            ),
            OutputField(
                "took",
                "string",
                format="duration",
                marking=FieldMarking.formatted(ValueFormatter.duration()),
            ),
            OutputField("total", "string", marking=FieldMarking.formatted(money())),
            OutputField("created", "string", format="date-time"),
        )
    )


def spec_of(*fields: OutputField) -> SelectorSpec:
    return listing(Declares(Output(fields)))


def test_a_row_names_its_label_its_handles_and_its_kinds() -> None:
    assert output_field_roles(listing(Declares(ledger()))) == {
        "id": {"role": "handle"},
        "number": {"role": "label"},
        "due": {"role": "content", "kind": "moment"},
        "took": {"role": "content", "kind": "duration"},
        "total": {"role": "content", "kind": "amount"},
        "created": {"role": "content", "kind": "moment"},
    }


def test_the_roles_are_plain_json() -> None:
    roles = output_field_roles(listing(Declares(ledger())))
    assert json.loads(json.dumps(roles)) == roles
    assert type(roles["number"]["role"]) is str


def test_the_projected_schemas_are_byte_identical_with_kinds_declared() -> None:
    spec = listing(Declares(ledger()))
    projection = audience_projection_for_spec(spec)
    assert json.dumps(annotate_output_schema(output_schema(ledger()), projection)) == ANNOTATED
    assert json.dumps(spec_output_schema(spec, projection=projection, paginate=True)) == PAGED


def test_a_formatter_kind_wins_over_the_format() -> None:
    stamp = ValueFormatter(str, produces="string", kind="amount")
    field = OutputField("at", "string", format="date-time", marking=FieldMarking.formatted(stamp))
    assert output_field_roles(spec_of(field)) == {"at": {"role": "content", "kind": "amount"}}


def test_an_unformatted_field_takes_its_kind_from_its_format() -> None:
    assert output_field_roles(
        spec_of(
            OutputField("on", "string", format="date"),
            OutputField("at", "string", format="date-time"),
            OutputField("took", "string", format="duration"),
            OutputField("ref", "string", format="uuid"),
        )
    ) == {
        "on": {"role": "content", "kind": "moment"},
        "at": {"role": "content", "kind": "moment"},
        "took": {"role": "content", "kind": "duration"},
    }


def test_a_formatted_field_without_a_kind_has_none_whatever_its_format() -> None:
    plain = FieldMarking.formatted(ValueFormatter(str, produces="string"))
    assert (
        output_field_roles(spec_of(OutputField("at", "string", format="date-time", marking=plain)))
        == {}
    )


def test_a_hidden_field_is_left_out_whatever_its_format() -> None:
    hidden = OutputField("at", "string", format="date-time", marking=FieldMarking.hidden())
    assert output_field_roles(spec_of(hidden)) == {}


def test_a_handle_has_no_kind_from_either_source() -> None:
    marking = FieldMarking(FieldAudience.HANDLE, formatter=ValueFormatter.timestamp())
    handle = OutputField("at", "string", format="date-time", marking=marking)
    assert output_field_roles(spec_of(handle)) == {"at": {"role": "handle"}}


def test_a_label_keeps_its_kind() -> None:
    label = OutputField("at", "string", format="date-time", marking=FieldMarking.label())
    assert output_field_roles(spec_of(label)) == {"at": {"role": "label", "kind": "moment"}}


def test_only_the_rows_top_level_is_described() -> None:
    assert output_field_roles(listing(Declares(INVOICE))) == {
        "id": {"role": "handle"},
        "number": {"role": "label"},
        "kind": {"role": "handle"},
    }


def test_a_given_projection_decides_the_roles() -> None:
    spec = listing(Declares(ledger()))
    projection = audience_projection_for_spec(
        spec, overrides={"created": FieldMarking.hidden(), "number": FieldMarking.handle()}
    )
    roles = output_field_roles(spec, projection=projection)
    assert "created" not in roles
    assert roles["number"] == {"role": "handle"}
    assert roles["id"] == {"role": "handle"}


def test_an_empty_projection_still_reads_kinds_from_formats() -> None:
    spec = spec_of(OutputField("at", "string", format="date-time"))
    roles = output_field_roles(spec, projection=AudienceProjection())
    assert roles == {"at": {"role": "content", "kind": "moment"}}


def test_an_unmarked_output_has_nothing_to_say() -> None:
    assert output_field_roles(spec_of(OutputField("title", "string"))) == {}


def test_a_spec_with_no_output_has_nothing_to_say() -> None:
    assert output_field_roles(listing(None)) == {}


def test_an_unmarked_date_time_is_a_moment_under_the_default_projection() -> None:
    spec = spec_of(OutputField("at", "string", format="date-time"))
    assert output_field_roles(spec) == {"at": {"role": "content", "kind": "moment"}}


def test_a_spec_declaring_affordances_has_no_affordances_key() -> None:
    spec = SelectorSpec(
        kind=SelectorKind.LIST,
        selector=notes_of,
        permissions=OPEN,
        presenter=Declares(ledger()),
        affordances={"rename": RENAME},
    )
    assert "affordances" not in output_field_roles(spec)

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from django_service_specs.dispatch.audience_projection_for_spec import audience_projection_for_spec
from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.output.project_payload import project_payload
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.file_result import FileResult
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.value_formatter import ValueFormatter
from tests.dispatch.utils import OPEN, notes_of
from tests.output.utils import PROJECTED_ROW, ROW, InvoicePresenter

LABELS = {"PENDING_REVIEW": "Awaiting review"}
SHOUTED = ValueFormatter(lambda value: str(value).upper(), produces="string")


def invoice_projection() -> AudienceProjection:
    spec = SelectorSpec(
        kind=SelectorKind.LIST, selector=notes_of, permissions=OPEN, presenter=InvoicePresenter()
    )
    return audience_projection_for_spec(spec)


def test_drops_hidden_fields_at_every_depth_and_keeps_choice_values() -> None:
    assert project_payload(ROW, invoice_projection()) == PROJECTED_ROW


def test_leaves_the_payload_it_was_given_alone() -> None:
    payload = deepcopy(ROW)

    project_payload(payload, invoice_projection())

    assert payload == ROW


def test_projects_each_row_of_a_list() -> None:
    assert project_payload([ROW, ROW], invoice_projection()) == [PROJECTED_ROW, PROJECTED_ROW]


@pytest.mark.parametrize("value", ["PENDING_REVIEW", ["PENDING_REVIEW"], "VOID"])
def test_a_choice_keeps_its_stored_value(value: Any) -> None:
    """The value another tool's input takes; the display is the schema's ``title``."""
    projection = AudienceProjection(choice_labels={"status": LABELS})

    assert project_payload({"status": value}, projection) == {"status": value}


def test_an_empty_projection_returns_the_payload_itself() -> None:
    payload = {"a": 1}

    assert project_payload(payload, AudienceProjection()) is payload


@pytest.mark.parametrize("payload", [None, "text", 3])
def test_a_payload_that_is_not_an_object_passes_through(payload: Any) -> None:
    projection = AudienceProjection(fields={"a": FieldMarking.hidden()})

    assert project_payload(payload, projection) == payload


class TestFormatters:
    def test_a_formatted_field_is_rendered_through_its_formatter(self) -> None:
        projection = AudienceProjection(fields={"name": FieldMarking.formatted(SHOUTED)})

        assert project_payload({"name": "ada", "other": "ada"}, projection) == {
            "name": "ADA",
            "other": "ada",
        }

    def test_a_null_is_not_formatted(self) -> None:
        projection = AudienceProjection(fields={"name": FieldMarking.formatted(SHOUTED)})

        assert project_payload({"name": None}, projection) == {"name": None}

    def test_a_formatter_wins_over_the_choice_displays(self) -> None:
        """Declared beats derived: the transform written by hand is the one asked for."""
        projection = AudienceProjection(
            fields={"status": FieldMarking.formatted(SHOUTED)}, choice_labels={"status": LABELS}
        )

        assert project_payload({"status": "pending_review"}, projection) == {
            "status": "PENDING_REVIEW"
        }

    def test_a_formatter_wins_over_a_nested_projection(self) -> None:
        projection = AudienceProjection(
            fields={"line": FieldMarking.formatted(SHOUTED)},
            nested={"line": AudienceProjection(fields={"cost": FieldMarking.hidden()})},
        )

        assert project_payload({"line": {"cost": 1}}, projection) == {"line": "{'COST': 1}"}

    def test_a_handle_is_never_formatted(self) -> None:
        """Declaring both is honoured as the handle."""
        projection = AudienceProjection(
            fields={"kind": FieldMarking(FieldAudience.HANDLE, formatter=SHOUTED)},
            choice_labels={"kind": LABELS},
        )

        assert project_payload({"kind": "pending_review"}, projection) == {"kind": "pending_review"}

    def test_a_hidden_field_is_dropped_whatever_formats_it(self) -> None:
        projection = AudienceProjection(
            fields={"etag": FieldMarking(FieldAudience.HIDDEN, formatter=SHOUTED)}
        )

        assert project_payload({"etag": "w/1"}, projection) == {}


def test_a_file_result_passes_through_a_projection() -> None:
    result = FileResult(b"a,b", filename="a.csv")

    assert project_payload(result, invoice_projection()) is result


@pytest.mark.parametrize("formatted", [False, True], ids=["unformatted", "asked-for-raw"])
def test_a_hidden_field_in_a_tuple_of_rows_is_dropped(formatted: bool) -> None:
    counted = ValueFormatter(lambda rows: f"{len(rows)} rows", "string", raw_on_request=True)
    projection = AudienceProjection(
        fields={"rows": FieldMarking.formatted(counted)} if formatted else {},
        nested={"rows": AudienceProjection(fields={"token": FieldMarking.hidden()})},
    )
    payload = {"rows": ({"token": "t", "note": "n"},)}

    assert project_payload(payload, projection.raw()) == {"rows": [{"note": "n"}]}
    if formatted:
        assert project_payload(payload, projection) == {"rows": "1 rows"}

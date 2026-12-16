from __future__ import annotations

from copy import deepcopy
from typing import Any, NamedTuple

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


class Note(NamedTuple):
    id: int
    token: str


class Page(NamedTuple):
    rows: Any
    total: int


class Thread(NamedTuple):
    id: int
    token: str
    replies: Any


HIDES_TOKEN = AudienceProjection(fields={"token": FieldMarking.hidden()})


@pytest.mark.parametrize(
    ("payload", "projection", "projected"),
    [
        pytest.param(Note(1, "t"), HIDES_TOKEN, {"id": 1}, id="top-level"),
        pytest.param([Note(1, "t")], HIDES_TOKEN, [{"id": 1}], id="in-a-list"),
        pytest.param((Note(1, "t"),), HIDES_TOKEN, [{"id": 1}], id="in-a-tuple"),
        pytest.param(
            {"note": Note(1, "t")},
            AudienceProjection(nested={"note": HIDES_TOKEN}),
            {"note": {"id": 1}},
            id="nested",
        ),
        pytest.param(
            Page([Note(1, "t")], 1),
            AudienceProjection(nested={"rows": HIDES_TOKEN}),
            {"rows": [{"id": 1}], "total": 1},
            id="known-by-its-nested-field-alone",
        ),
    ],
)
def test_a_named_tuple_row_is_an_object_without_its_hidden_fields(
    payload: Any, projection: AudienceProjection, projected: Any
) -> None:
    assert project_payload(payload, projection) == projected


def test_a_named_tuple_known_by_its_labelled_choice_alone_keeps_the_stored_value() -> None:
    projection = AudienceProjection(choice_labels={"token": {"t": "Token"}})

    assert project_payload(Note(1, "t"), projection) == {"id": 1, "token": "t"}


@pytest.mark.parametrize("row", [{"id": 1, "token": "t"}, Note(1, "t")])
def test_a_named_tuple_with_no_known_field_is_a_list_of_projected_rows(row: Any) -> None:
    assert project_payload(Page([row], 1), HIDES_TOKEN) == [[{"id": 1}], 1]


@pytest.mark.parametrize("row", [{"id": 1, "token": "t"}, Note(1, "t")])
def test_rows_in_an_unknown_field_of_a_named_tuple_row_lose_their_hidden_fields(row: Any) -> None:
    assert project_payload(Thread(7, "t", [row]), HIDES_TOKEN) == {"id": 7, "replies": [{"id": 1}]}


@pytest.mark.parametrize(
    ("value", "kept"),
    [
        ({"id": 1, "token": "t"}, {"id": 1}),
        ({"id": 1, "by": {"token": "t", "key": "k"}}, {"id": 1, "by": {"token": "t"}}),
    ],
    ids=["its-own-hidden-field", "one-hidden-a-level-down"],
)
def test_a_page_taken_for_a_row_sends_nothing_its_rows_hide(value: Any, kept: Any) -> None:
    by = AudienceProjection(fields={"key": FieldMarking.hidden()})
    row = AudienceProjection(
        fields={"token": FieldMarking.hidden()},
        nested={"rows": AudienceProjection(fields={"sku": FieldMarking.hidden()}), "by": by},
    )

    assert project_payload(Page([value], 1), row) == {"rows": [kept], "total": 1}


@pytest.mark.parametrize(
    ("child", "reply"),
    [
        pytest.param({}, {"id": 1}, id="unmarked-is-dropped"),
        pytest.param({"token": FieldMarking.handle()}, {"id": 1, "token": "t"}, id="marked"),
    ],
)
def test_a_nested_field_named_like_a_hidden_outer_one_is_kept_where_it_is_marked(
    child: dict[str, FieldMarking], reply: dict[str, Any]
) -> None:
    projection = AudienceProjection(
        fields={"token": FieldMarking.hidden()}, nested={"replies": AudienceProjection(child)}
    )
    payload = {"id": 1, "token": "t"}

    assert project_payload(Thread(7, "x", [payload]), projection) == {"id": 7, "replies": [reply]}
    as_dict = {"id": 7, "token": "x", "replies": [payload]}
    assert project_payload(as_dict, projection) == {"id": 7, "replies": [payload]}


@pytest.mark.parametrize(
    ("raw_on_request", "child", "sent"),
    [
        pytest.param(False, {}, "****", id="a-possible-mask-is-kept"),
        pytest.param(True, {}, "t", id="one-that-may-show-raw-is-not-carried"),
        pytest.param(False, {"token": FieldMarking.handle()}, "t", id="the-nested-mark-wins"),
    ],
)
def test_a_page_taken_for_a_row_keeps_its_rows_masks(
    raw_on_request: bool, child: dict[str, FieldMarking], sent: str
) -> None:
    mask = ValueFormatter(lambda _: "****", "string", raw_on_request=raw_on_request)
    projection = AudienceProjection(
        fields={"token": FieldMarking.formatted(mask)}, nested={"rows": AudienceProjection(child)}
    )
    projected = project_payload(Page([{"id": 1, "token": "t"}], 1), projection)

    assert projected == {"rows": [{"id": 1, "token": sent}], "total": 1}


@pytest.mark.parametrize("page", [Page([Note(1, "t")], 1), {"rows": [Note(1, "t")], "total": 1}])
def test_a_formatter_on_a_pages_shared_field_is_handed_its_rows_as_they_are(page: Any) -> None:
    written = ValueFormatter(lambda rows: rows[0].token, "string")
    projection = AudienceProjection(
        fields={"token": FieldMarking.hidden(), "rows": FieldMarking.formatted(written)}
    )

    assert project_payload(page, projection) == {"rows": "t", "total": 1}


def test_a_nested_formatter_is_handed_its_value_as_the_page_holds_it() -> None:
    written = FieldMarking.formatted(ValueFormatter(lambda by: by["token"], "string"))
    projection = AudienceProjection(
        nested={"rows": AudienceProjection(fields={"by": written}), "by": HIDES_TOKEN}
    )
    page = Page([{"by": {"token": "t"}}], 1)

    assert project_payload(page, projection) == {"rows": [{"by": "t"}], "total": 1}
    assert project_payload(page._asdict(), projection) == {"rows": [{"by": "t"}], "total": 1}


def test_a_nested_output_hides_below_it_what_either_output_hides() -> None:
    replies = AudienceProjection(nested={"by": HIDES_TOKEN, "only": HIDES_TOKEN})
    outer_by = AudienceProjection(fields={"sku": FieldMarking.hidden()})
    projection = AudienceProjection(nested={"replies": replies, "by": outer_by})
    reply = {"by": {"token": "t", "sku": 2, "n": 3}, "only": {"token": "t", "n": 3}}

    projected = project_payload(Thread(7, "x", [reply]), projection)

    assert projected["replies"] == [{"by": {"n": 3}, "only": {"n": 3}}]


def test_a_nested_mark_wins_over_the_outer_one_a_level_down_too() -> None:
    keeps_token = AudienceProjection(fields={"token": FieldMarking.handle()})
    replies = AudienceProjection(nested={"by": keeps_token})
    projection = AudienceProjection(nested={"replies": replies, "by": HIDES_TOKEN})
    reply = {"by": {"token": "t"}}

    assert project_payload(Thread(7, "x", [reply]), projection)["replies"] == [reply]


def test_rows_of_one_call_are_each_projected_by_their_own_outer_output() -> None:
    """The merged projections are kept per outer output, not per field name."""
    open_rows = AudienceProjection(nested={"rows": AudienceProjection()})
    closed_rows = AudienceProjection(fields=HIDES_TOKEN.fields, nested=open_rows.nested)
    projection = AudienceProjection(nested={"a": open_rows, "b": closed_rows})
    page = Page([{"id": 1, "token": "t"}], 1)

    assert project_payload({"a": page, "b": page}, projection) == {
        "a": {"rows": [{"id": 1, "token": "t"}], "total": 1},
        "b": {"rows": [{"id": 1}], "total": 1},
    }


def test_what_an_unknown_key_of_an_object_holds_is_left_as_it_is() -> None:
    payload = {"meta": {"token": "t"}}

    assert project_payload(payload, HIDES_TOKEN) == payload

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

import django_service_specs
from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.output.project_payload import project_payload
from django_service_specs.types.value_formatter import ValueFormatter
from tests.output.test_project_payload import Note, Page, Thread, invoice_projection
from tests.output.utils import ROW

LABELS = {"PENDING_REVIEW": "Awaiting review"}
SHOUTED = ValueFormatter(lambda value: str(value).upper(), produces="string")


def speak(payload: Any, projection: AudienceProjection) -> Any:
    return django_service_specs.spoken_choices(payload, projection)


def test_speaks_each_choice_of_the_projected_row_at_every_depth() -> None:
    projection = invoice_projection()

    assert speak(project_payload(ROW, projection), projection) == {
        "id": 7,
        "number": "INV-1",
        "status": "Awaiting review",
        "kind": "PAID",
        "tags": ["Awaiting review", "Paid"],
        "lines": [{"sku": "S1"}],
        "customer": {"name": "Ada"},
        "priority": "Low",
        "urgency": None,
        "note": "hi",
    }


def test_leaves_the_payload_it_was_given_alone() -> None:
    payload = deepcopy(ROW)

    speak(payload, invoice_projection())

    assert payload == ROW


def test_speaks_each_row_of_a_list() -> None:
    projection = AudienceProjection(choice_labels={"status": LABELS})

    assert (
        speak([{"status": "PENDING_REVIEW"}] * 2, projection) == [{"status": "Awaiting review"}] * 2
    )


def test_a_field_with_no_labels_and_an_unknown_value_pass_through() -> None:
    projection = AudienceProjection(choice_labels={"status": LABELS})

    assert speak({"status": "VOID", "other": "PENDING_REVIEW"}, projection) == {
        "status": "VOID",
        "other": "PENDING_REVIEW",
    }


@pytest.mark.parametrize(
    "value",
    [["PENDING_REVIEW"], ("PENDING_REVIEW",), {"PENDING_REVIEW"}, frozenset({"PENDING_REVIEW"})],
    ids=["list", "tuple", "set", "frozenset"],
)
def test_each_member_of_a_collection_is_spoken(value: Any) -> None:
    projection = AudienceProjection(choice_labels={"tags": LABELS})

    assert speak({"tags": value}, projection) == {"tags": ["Awaiting review"]}


def test_a_handle_keeps_its_value() -> None:
    projection = AudienceProjection(
        fields={"kind": FieldMarking.handle()}, choice_labels={"kind": LABELS}
    )

    assert speak({"kind": "PENDING_REVIEW"}, projection) == {"kind": "PENDING_REVIEW"}


def test_a_formatted_field_keeps_what_its_formatter_produced() -> None:
    projection = AudienceProjection(
        fields={"status": FieldMarking.formatted(SHOUTED)},
        choice_labels={"status": {"PENDING_REVIEW": "Awaiting review"}},
    )

    assert speak({"status": "PENDING_REVIEW"}, projection) == {"status": "PENDING_REVIEW"}


def test_a_nested_projection_wins_over_labels_on_the_same_name() -> None:
    projection = AudienceProjection(
        choice_labels={"line": LABELS},
        nested={"line": AudienceProjection(choice_labels={"state": LABELS})},
    )

    assert speak({"line": {"state": "PENDING_REVIEW"}}, projection) == {
        "line": {"state": "Awaiting review"}
    }


def test_an_empty_projection_returns_the_payload_itself() -> None:
    payload = {"status": "PENDING_REVIEW"}

    assert speak(payload, AudienceProjection()) is payload


@pytest.mark.parametrize("payload", [None, "text", 3])
def test_a_payload_that_is_not_an_object_passes_through(payload: Any) -> None:
    projection = AudienceProjection(choice_labels={"status": LABELS})

    assert speak(payload, projection) == payload


@pytest.mark.parametrize(
    ("value", "labels", "spoken"),
    [
        pytest.param(True, {1: "One"}, True, id="a-boolean-is-not-the-number-one"),
        pytest.param(1, {True: "Yes"}, 1, id="the-number-one-is-not-a-boolean"),
        pytest.param([True, 1], {1: "One"}, [True, "One"], id="member-by-member"),
        pytest.param(False, {False: "No"}, "No", id="a-boolean-choice-is-spoken"),
    ],
)
def test_a_value_is_matched_as_the_schema_matches_it(
    value: Any, labels: dict[Any, str], spoken: Any
) -> None:
    projection = AudienceProjection(choice_labels={"flag": labels})
    assert speak({"flag": value}, projection) == {"flag": spoken}


SPEAKS_TOKEN = AudienceProjection(choice_labels={"token": {"t": "Token"}})


@pytest.mark.parametrize(
    ("payload", "projection", "spoken"),
    [
        pytest.param(({"token": "t"},), SPEAKS_TOKEN, [{"token": "Token"}], id="a-tuple-of-rows"),
        pytest.param(
            {"rows": ({"token": "t"},)},
            AudienceProjection(nested={"rows": SPEAKS_TOKEN}),
            {"rows": [{"token": "Token"}]},
            id="a-nested-tuple-of-rows",
        ),
        pytest.param(Note(1, "t"), SPEAKS_TOKEN, {"id": 1, "token": "Token"}, id="a-named-tuple"),
        pytest.param(Page([Note(1, "t")], 1), SPEAKS_TOKEN, [[{"id": 1, "token": "Token"}], 1]),
        pytest.param(
            Thread(7, "t", [{"token": "t"}]),
            SPEAKS_TOKEN,
            {"id": 7, "token": "Token", "replies": [{"token": "Token"}]},
            id="rows-in-an-unknown-field",
        ),
    ],
)
def test_rows_in_a_tuple_and_named_tuple_rows_are_spoken(
    payload: Any, projection: AudienceProjection, spoken: Any
) -> None:
    assert speak(payload, projection) == spoken


def test_what_an_unknown_key_of_an_object_holds_is_not_spoken() -> None:
    payload = {"meta": {"token": "t"}}

    assert speak(payload, SPEAKS_TOKEN) == payload


def test_a_projected_named_tuple_is_spoken_as_the_object_it_became() -> None:
    projected = project_payload(Thread(7, "t", [{"token": "t"}]), SPEAKS_TOKEN)

    assert speak(projected, SPEAKS_TOKEN) == {
        "id": 7,
        "token": "Token",
        "replies": [{"token": "t"}],
    }

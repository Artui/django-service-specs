from __future__ import annotations

from typing import Any

import pytest
from django.contrib.auth import get_user_model

from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.dispatch.present import present
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.output.output import Output, OutputField
from django_service_specs.output.presenter import Presenter
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.value_formatter import ValueFormatter
from tests.dispatch.utils import OPEN, notes_of
from tests.dispatch_app.models import Note


class MarkedNote(Presenter):
    """A handle, a label, and plumbing an agent audience is not shown."""

    def output(self) -> Output:
        return Output(
            (
                OutputField("id", "integer", marking=FieldMarking.handle()),
                OutputField("title", "string", marking=FieldMarking.label()),
                OutputField("owner_id", "integer", marking=FieldMarking.hidden()),
            )
        )

    def present(self, value: Any) -> Any:
        return {"id": value.pk, "title": value.title, "owner_id": value.owner_id}


def test_constructors_name_the_audience() -> None:
    assert FieldMarking() == FieldMarking(FieldAudience.CONTENT, None)
    assert FieldMarking.handle("opaque") == FieldMarking(FieldAudience.HANDLE, "opaque")
    assert FieldMarking.hidden() == FieldMarking(FieldAudience.HIDDEN)
    assert FieldMarking.label() == FieldMarking(FieldAudience.LABEL)


def test_a_marking_formats_nothing_by_default() -> None:
    assert FieldMarking().formatter is None
    assert FieldMarking.handle().formatter is None


def test_the_formatter_is_the_third_field() -> None:
    """In djangorestframework-services' order."""
    money = ValueFormatter(str, produces="string")

    marking = FieldMarking(FieldAudience.LABEL, "The amount.", money)

    assert (marking.audience, marking.description, marking.formatter) == (
        FieldAudience.LABEL,
        "The amount.",
        money,
    )


def test_formatted_is_content_through_its_formatter() -> None:
    money = ValueFormatter(str, produces="string")

    assert FieldMarking.formatted(money, "In euros.") == FieldMarking(
        FieldAudience.CONTENT, "In euros.", money
    )


def test_timestamp_is_content_through_a_timestamp_formatter() -> None:
    marking = FieldMarking.timestamp("%Y-%m-%d", "The due date.")

    assert (marking.audience, marking.description) == (FieldAudience.CONTENT, "The due date.")
    assert marking.formatter is not None
    assert marking.formatter.json_schema() == {"examples": ["2026-01-31"], "type": "string"}
    assert marking.formatter.apply("2026-01-31T10:00:00") == "2026-01-31"


def test_timestamp_defaults_to_the_timestamp_formatters_format() -> None:
    marking = FieldMarking.timestamp()

    assert marking.formatter is not None
    assert marking.formatter.schema == ValueFormatter.timestamp().schema


def test_audience_is_a_json_friendly_string() -> None:
    assert FieldAudience.HANDLE == "handle"


@pytest.mark.django_db
def test_a_caller_naming_no_audience_is_presented_every_field() -> None:
    """``present`` names none: a hidden field is still served to whoever calls it."""
    ada = get_user_model().objects.create_user(username="ada")
    note = Note.objects.create(owner=ada, title="Draft")
    spec = SelectorSpec(
        kind=SelectorKind.LIST, selector=notes_of, permissions=OPEN, presenter=MarkedNote()
    )

    presented = present(spec, dispatch(spec, principal=ada, arguments={}))

    assert presented == [{"id": note.pk, "title": "Draft", "owner_id": ada.pk}]


def test_a_timestamp_marking_opts_in_by_keyword_alone() -> None:
    asked = FieldMarking.timestamp(raw_on_request=True).formatter
    default = FieldMarking.timestamp().formatter

    assert asked is not None and asked.raw_on_request is True
    assert default is not None and default.raw_on_request is False
    with pytest.raises(TypeError):
        FieldMarking.timestamp("%d", None, True)  # ty: ignore[too-many-positional-arguments]

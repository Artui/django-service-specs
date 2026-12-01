from __future__ import annotations

# --8<-- [start:portable]
from typing import Any

from django import forms

from django_service_specs import (
    DataclassPresenter,
    FormValidator,
    Parameter,
    Parameters,
    SelectorKind,
    SelectorSpec,
    ServiceSpec,
    spec_input_schema,
)
from docs.examples.declaring import IsSignedIn, NoteRow, notes_of
from tests.dispatch_app.models import Note


class NoteForm(forms.Form):
    title = forms.CharField(max_length=100)


def add_note(*, user: Any, data: dict[str, Any]) -> Note:
    return Note.objects.create(owner=user, title=data["title"])


add_note_spec = ServiceSpec(
    service=add_note,
    permissions=[IsSignedIn()],
    validator=FormValidator(NoteForm),
    presenter=DataclassPresenter(NoteRow),
    metadata={"json_schema": {"input": {"title": "Add a note"}}},
)

list_notes_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=notes_of,
    permissions=[IsSignedIn()],
    reads=Parameters.of(Parameter("search", "string")),
    presenter=DataclassPresenter(NoteRow),
)

add_note_input = spec_input_schema(add_note_spec)
# --8<-- [end:portable]

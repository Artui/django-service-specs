from __future__ import annotations

from typing import Any

import pytest
from django.contrib.auth import get_user_model

from django_service_specs import dispatch, present
from docs.examples import portable_spec
from tests.dispatch_app.models import Note

pytestmark = pytest.mark.django_db


@pytest.fixture
def ada() -> Any:
    return get_user_model().objects.create_user(username="ada")


def test_the_write_creates_a_note_through_the_form(ada: Any) -> None:
    result = dispatch(portable_spec.add_note_spec, principal=ada, arguments={"title": "Draft"})
    assert present(portable_spec.add_note_spec, result) == {
        "id": Note.objects.get().pk,
        "title": "Draft",
    }


def test_the_read_lists_the_callers_notes(ada: Any) -> None:
    Note.objects.create(owner=ada, title="Draft")
    result = dispatch(portable_spec.list_notes_spec, principal=ada, arguments={"search": "raf"})
    assert [row["title"] for row in present(portable_spec.list_notes_spec, result)] == ["Draft"]


def test_the_declared_fragment_reaches_the_advertised_input() -> None:
    assert portable_spec.add_note_input["title"] == "Add a note"
    assert portable_spec.add_note_input["properties"]["title"]["type"] == "string"

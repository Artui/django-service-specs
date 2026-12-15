from __future__ import annotations

import pytest
from django.core.exceptions import ImproperlyConfigured

from django_service_specs import AdditionalInputRequired, check_requested_input, dispatch
from docs.examples.quickstart import rename_note_spec
from docs.examples.stopping_a_call import CONFIRMED_RENAME
from tests.dispatch.utils import make_user
from tests.dispatch_app.models import Note

pytestmark = pytest.mark.django_db


def test_a_step_that_raises_stops_the_call_and_saves_nothing() -> None:
    ada = make_user("ada")
    note = Note.objects.create(owner=ada, title="Plan")
    with pytest.raises(AdditionalInputRequired, match="rename") as asked:
        dispatch(CONFIRMED_RENAME, principal=ada, arguments={"pk": note.pk, "title": "Done"})
    note.refresh_from_db()
    assert note.title == "Plan"
    check_requested_input(CONFIRMED_RENAME, asked.value.schema)
    with pytest.raises(ImproperlyConfigured, match="confirmation"):
        check_requested_input(rename_note_spec, asked.value.schema)


def test_a_step_that_returns_lets_the_call_run() -> None:
    ada = make_user("ada")
    note = Note.objects.create(owner=ada, title="Plan")
    arguments = {"pk": note.pk, "title": "Done", "confirmation": f"rename {note.pk}"}
    dispatch(CONFIRMED_RENAME, principal=ada, arguments=arguments)
    note.refresh_from_db()
    assert note.title == "Done"


def test_the_original_spec_is_unchanged_and_runs_without_the_step() -> None:
    ada = make_user("ada")
    note = Note.objects.create(owner=ada, title="Plan")
    assert not rename_note_spec.preconditions
    assert "confirmation" not in [p.name for p in rename_note_spec.reads]
    dispatch(rename_note_spec, principal=ada, arguments={"pk": note.pk, "title": "Done"})
    note.refresh_from_db()
    assert note.title == "Done"

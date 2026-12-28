from __future__ import annotations

import importlib
import json
import logging
import pickle
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

import django_service_specs
from django_service_specs import (
    RESERVED_POOL_SEEDS,
    UNSET,
    ActingFor,
    ChildCollectionChange,
    DataclassValidator,
    DispatchError,
    FieldAudience,
    Grant,
    Impersonating,
    InvalidArguments,
    NotPermitted,
    Parameter,
    Parameters,
    PrincipalUnavailable,
    SelectorKind,
    SelectorSpec,
    ServerArguments,
    ServiceConflict,
    ServiceError,
    ServiceNotFound,
    ServiceSpec,
    ServiceValidationError,
    SpecRegistry,
    Unrestricted,
    ValidationContext,
    authorize,
    base_pool,
    check_arguments,
    check_server_arguments,
    coerce_flat,
    dispatch,
    kernel_spec,
    present,
    server_owned_keys,
    spec_caller_input_schema,
    spec_input_schema,
    spec_output_schema,
    update_from_input,
)
from django_service_specs.mutations.utils import ROW_ERROR_READERS
from docs.examples import (
    arguments,
    async_dispatch,
    declaring,
    declaring_writes,
    deleting,
    dispatching,
    quickstart,
    registry,
    relations,
    row_errors,
    transport,
)
from tests.adapter_app.models import Author, Book
from tests.dispatch_app.models import Note
from tests.test_init import OPTIONAL_LIBRARY_ADAPTERS

ROOT = Path(__file__).resolve().parents[2]


def make_user(username: str, **extra: Any) -> Any:
    return get_user_model().objects.create_user(username=username, **extra)


def section(path: Path, name: str) -> str:
    """The text between a snippet section's markers, as the docs build includes it."""
    text = path.read_text()
    start = text.index(f"# --8<-- [start:{name}]\n") + len(f"# --8<-- [start:{name}]\n")
    return text[start : text.index(f"# --8<-- [end:{name}]")]


ANYONE = "tests.dispatch.impersonation.POLICY"


@pytest.fixture
def ada() -> Any:
    return make_user("ada")


@pytest.fixture
def bob() -> Any:
    return make_user("bob")


@pytest.mark.django_db
class TestQuickstart:
    def test_the_owner_renames_their_note(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Draft")
        assert quickstart.rename(ada, {"pk": note.pk, "title": "Final"}) == {
            "id": note.pk,
            "title": "Final",
        }
        note.refresh_from_db()
        assert note.title == "Final"

    def test_another_user_is_refused_on_the_row(self, ada: Any, bob: Any) -> None:
        note = Note.objects.create(owner=ada, title="Draft")
        with pytest.raises(NotPermitted) as refused:
            quickstart.rename(bob, {"pk": note.pk, "title": "Mine now"})
        assert refused.value.message == "Only the note's owner may rename it."
        note.refresh_from_db()
        assert note.title == "Draft"

    def test_a_missing_note_is_reported_rather_than_raised(self, ada: Any) -> None:
        assert quickstart.rename(ada, {"pk": 404, "title": "Final"}) is None

    def test_a_refused_principal_learns_nothing_about_which_rows_exist(self) -> None:
        # Class-level authorization runs before resolution.
        with pytest.raises(NotPermitted):
            quickstart.rename(AnonymousUser(), {"pk": 404, "title": "Final"})

    def test_an_undeclared_argument_is_refused_before_anything_runs(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Draft")
        with pytest.raises(InvalidArguments) as refused:
            quickstart.rename(ada, {"pk": note.pk, "title": "Final", "colour": "red"})
        assert refused.value.detail == {"colour": ["Unknown argument."]}

    def test_the_readme_carries_this_example_verbatim(self) -> None:
        readme = (ROOT / "README.md").read_text()
        after = readme[readme.index("## Quickstart") :]
        block = re.search(r"```python\n(.*?)```", after, re.DOTALL)
        assert block is not None
        example = section(ROOT / "docs" / "examples" / "quickstart.py", "quickstart")
        # One line differs, on purpose: the example imports its model from the suite's own app.
        run_from = "from tests.dispatch_app.models import Note"
        shown_as = "from notes.models import Note"
        assert example.count(run_from) == 1
        assert block.group(1).strip() == example.replace(run_from, shown_as).strip()


class TestDeclaring:
    def test_a_read_takes_exactly_its_reads(self) -> None:
        params = declaring.list_notes_spec.parameters()
        assert [p.name for p in params] == ["search", "ordering"]
        ordering = params.get("ordering")
        assert ordering is not None
        assert ordering.choices == ("title", "-title")
        assert ordering.default == "title"

    def test_the_presenter_declares_a_handle_and_a_label(self) -> None:
        output = declaring.list_notes_spec.output()
        assert output is not None
        assert [(f.name, f.type, f.marking.audience) for f in output if f.marking] == [
            ("id", "integer", FieldAudience.HANDLE),
            ("title", "string", FieldAudience.LABEL),
        ]

    def test_the_dataclass_validator_declares_what_the_page_says(self) -> None:
        params = DataclassValidator(declaring.AuthorIn).parameters()
        name, books = params.get("name"), params.get("books")
        assert name is not None and name.required and name.type == "string"
        assert books is not None and books.type == "array" and not books.required
        assert isinstance(books.items, Parameters)
        rows = {p.name: p for p in books.items}
        assert list(rows) == ["title", "price", "status", "published_on", "pk"]
        assert (rows["price"].type, rows["price"].format, rows["price"].required) == (
            "string",
            "decimal",
            True,
        )
        assert rows["status"].choices == ("draft", "published")
        assert rows["status"].default == "draft"
        assert (rows["published_on"].format, rows["published_on"].nullable) == ("date", True)
        assert (rows["pk"].type, rows["pk"].nullable, rows["pk"].required) == (
            "integer",
            True,
            False,
        )

    def test_a_patch_leaves_every_unsent_field_unset(self) -> None:
        validator = DataclassValidator(declaring.AuthorPatch)
        assert [p.required for p in validator.parameters()] == [False, False]
        assert validator.validate({}, ValidationContext(None)) == {"name": UNSET, "books": UNSET}

    def test_a_dataclass_validator_refuses_a_partial_call(self) -> None:
        validator = DataclassValidator(declaring.AuthorPatch)
        with pytest.raises(ImproperlyConfigured, match="cannot validate a partial call"):
            validator.validated({}, ValidationContext(None, partial=True))


@pytest.mark.django_db
class TestDeclaringWrites:
    def test_a_many_call_takes_the_list_and_its_reads_alone(self) -> None:
        params = declaring_writes.add_notes_spec.parameters()
        assert [p.name for p in params] == ["archived", "items"]

    def test_every_failing_row_is_refused_at_its_index(self, ada: Any) -> None:
        with pytest.raises(InvalidArguments) as refused:
            dispatch(
                declaring_writes.add_notes_spec,
                principal=ada,
                arguments={"items": [{"title": "Fine"}, {"title": 3}, {}]},
            )
        assert refused.value.detail == {
            "items": {
                1: {"title": ["Expected a string."]},
                2: {"title": ["This field is required."]},
            }
        }
        assert not Note.objects.exists()  # no row ran: every row is checked first

    def test_the_service_runs_once_over_every_row_with_the_read_beside_them(self, ada: Any) -> None:
        result = dispatch(
            declaring_writes.add_notes_spec,
            principal=ada,
            arguments={"items": [{"title": "Apples"}, {"title": "Pears"}], "archived": True},
        )
        assert result.kind == "list"
        assert result.data == [declaring_writes.NoteIn("Apples"), declaring_writes.NoteIn("Pears")]
        assert sorted(Note.objects.filter(archived=True).values_list("title", flat=True)) == [
            "Apples",
            "Pears",
        ]

    def test_an_empty_list_is_refused_at_the_list(self, ada: Any) -> None:
        with pytest.raises(InvalidArguments) as refused:
            dispatch(declaring_writes.add_notes_spec, principal=ada, arguments={"items": []})
        assert refused.value.detail == {"items": ["Ensure this field has at least 1 elements."]}

    def test_a_list_past_its_maximum_is_refused_before_any_row_is_read(self, ada: Any) -> None:
        # Every row is malformed, and none is addressed: the list is refused whole.
        with pytest.raises(InvalidArguments) as refused:
            dispatch(
                declaring_writes.add_notes_spec,
                principal=ada,
                arguments={"items": [{"title": 3}] * 201},
            )
        assert refused.value.detail == {
            "items": ["Ensure this field has no more than 200 elements."]
        }
        assert not Note.objects.exists()

    def test_the_schema_states_both_lengths(self) -> None:
        schema = spec_input_schema(declaring_writes.add_notes_spec)
        assert (
            schema["properties"]["items"]["minItems"],
            schema["properties"]["items"]["maxItems"],
        ) == (1, 200)

    def test_another_argument_beside_the_list_is_refused(self, ada: Any) -> None:
        with pytest.raises(InvalidArguments) as refused:
            dispatch(
                declaring_writes.add_notes_spec,
                principal=ada,
                arguments={"items": [{"title": "Apples"}], "title": "Pears"},
            )
        assert refused.value.detail == {"title": ["Unknown argument."]}

    def test_a_service_returning_rows_is_presented_row_by_row(self, ada: Any, bob: Any) -> None:
        apples = Note.objects.create(owner=ada, title="Apples")
        pears = Note.objects.create(owner=ada, title="Pears")
        Note.objects.create(owner=bob, title="Plums")
        spec = declaring_writes.archive_all_spec

        result = dispatch(spec, principal=ada, arguments={})

        assert spec.parameters().names() == frozenset()  # the input is left alone
        assert result.kind == "list"
        assert present(spec, result) == [
            {"id": apples.pk, "title": "Apples"},
            {"id": pears.pk, "title": "Pears"},
        ]

    def test_a_service_returning_rows_is_an_array_of_its_item_never_paged(self) -> None:
        spec = declaring_writes.archive_all_spec
        item = {
            "type": "object",
            "properties": {"id": {"type": "integer"}, "title": {"type": "string"}},
            "required": ["id", "title"],
        }
        assert spec_output_schema(spec) == {"type": "array", "items": item}
        assert spec_output_schema(spec, paginate=True) == {"type": "array", "items": item}

    def test_returns_many_is_refused_beside_many_and_beside_an_output_selector(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="returns_many=True with many=True"):
            declaring_writes.add_notes_spec.derive(returns_many=True)
        with pytest.raises(ImproperlyConfigured, match="beside an output_selector_spec"):
            declaring_writes.archive_all_spec.derive(
                presenter=None, output_selector_spec=declaring.list_notes_spec
            )

    def test_the_owner_is_the_providers_and_is_not_asked_of_the_caller(
        self, ada: Any, bob: Any
    ) -> None:
        spec = declaring_writes.create_note_spec
        assert "owner_id" in server_owned_keys(spec)
        result = dispatch(spec, principal=ada, arguments={"title": "Mine"})
        assert result.value.owner_id == ada.pk
        assert isinstance(result.data, declaring_writes.NoteCreate)
        # A caller naming another owner is overruled by the provider.
        sent = dispatch(spec, principal=ada, arguments={"title": "Also mine", "owner_id": bob.pk})
        assert sent.value.owner_id == ada.pk

    def test_a_dict_input_declares_an_object_and_is_refused_under_its_key(self, ada: Any) -> None:
        spec = declaring_writes.record_review_spec
        scores = spec.parameters().get("scores")
        assert scores is not None and scores.type == "object"
        ok = dispatch(
            spec, principal=ada, arguments={"title": "Paper", "scores": {"rigour": 4, "style": 2}}
        )
        assert ok.value == declaring_writes.ReviewIn("Paper", {"rigour": 4, "style": 2})
        with pytest.raises(InvalidArguments) as refused:
            dispatch(
                spec,
                principal=ada,
                arguments={"title": "Paper", "scores": {"rigour": "high"}},
            )
        assert refused.value.detail == {"scores": {"rigour": ["Expected an integer."]}}

    def test_a_read_the_providers_requires_is_asked_of_the_caller(self, ada: Any) -> None:
        spec = declaring_writes.file_in_project_spec
        # The provider may fill `project`, yet it is handed only the caller's reads.
        with pytest.raises(InvalidArguments) as refused:
            dispatch(spec, principal=ada, arguments={})
        assert refused.value.detail == {"project": ["This field is required."]}
        sent = dispatch(spec, principal=ada, arguments={"project": "  Apollo "})
        assert sent.value == "apollo"


@pytest.mark.django_db
class TestCallContext:
    def test_the_check_and_the_service_share_the_transport_s_dict(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Old")

        context = dispatching.archive_from_back_office(ada, note.pk)

        assert context == {"client": "back-office", "archived": [note.pk]}
        note.refresh_from_db()
        assert note.archived

    def test_a_call_handed_no_context_gets_an_empty_one(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Old")
        with pytest.raises(NotPermitted, match="Only the back office"):
            dispatch(dispatching.archive_note_spec, principal=ada, arguments={"pk": note.pk})

    def test_a_stage_reads_the_stamp_and_a_stamp_goes_in_as_the_plain_string(
        self, ada: Any
    ) -> None:
        note = Note.objects.create(owner=ada, title="Old")

        heading, context = dispatching.heading_for_an_agent(ada, note.pk)

        assert heading == "Old"
        assert type(context["transport"]) is str
        assert context == {"client": "back-office", "transport": "agent"}

    def test_a_caller_that_stamps_nothing_reads_as_in_process(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Old")

        result = dispatch(dispatching.note_heading_spec, principal=ada, arguments={"pk": note.pk})

        assert result.value == "Note: Old"

    def test_a_third_party_transport_stamps_its_own_string(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Old")

        result = dispatch(
            dispatching.note_heading_spec,
            principal=ada,
            arguments={"pk": note.pk},
            call_context={"transport": "worker"},
        )

        assert result.value == "Note: Old"

    def test_a_built_context_holds_every_standard_key_and_the_stamp_wins(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Old")
        run_context = {"client": "back-office", "transport": "rest"}

        heading, context = dispatching.heading_for_a_tool_call(ada, note.pk, run_context)

        assert heading == "Old"
        assert context == {
            "request": None,
            "view": None,
            "format": None,
            "action": "note_heading",
            "client": "back-office",
            "transport": "agent",
        }
        assert run_context == {"client": "back-office", "transport": "rest"}

    def test_a_catch_all_is_never_handed_it(self, ada: Any) -> None:
        seen: dict[str, Any] = {}
        spec = ServiceSpec(
            service=lambda **kwargs: seen.update(kwargs), permissions=[Unrestricted()]
        )
        dispatch(spec, principal=ada, arguments={}, call_context={"client": "back-office"})
        assert "user" in seen
        assert "call_context" not in seen

    def test_it_is_a_reserved_name(self) -> None:
        assert "call_context" in RESERVED_POOL_SEEDS


@pytest.mark.django_db
class TestDispatching:
    def test_a_list_is_presented_row_by_row(self, ada: Any, bob: Any) -> None:
        first = Note.objects.create(owner=ada, title="Apples")
        second = Note.objects.create(owner=ada, title="Pears")
        Note.objects.create(owner=bob, title="Plums")
        assert dispatching.list_notes(ada) == [
            {"id": second.pk, "title": "Pears"},
            {"id": first.pk, "title": "Apples"},
        ]

    def test_a_row_outside_the_selector_is_not_found(self, ada: Any, bob: Any) -> None:
        mine = Note.objects.create(owner=ada, title="Mine")
        theirs = Note.objects.create(owner=bob, title="Theirs")
        assert dispatching.show_note(ada, mine.pk) == (200, {"id": mine.pk, "title": "Mine"})
        assert dispatching.show_note(ada, theirs.pk) == (404, {"detail": "Not found."})

    def test_present_refuses_a_not_found_result(self, ada: Any) -> None:
        result = dispatch(dispatching.note_spec, principal=ada, arguments={"pk": 404})
        assert result.kind == "not_found"
        with pytest.raises(ValueError, match="nothing to present"):
            present(dispatching.note_spec, result)

    def test_a_grant_skips_the_class_level_check_and_not_the_row(self, ada: Any, bob: Any) -> None:
        note = Note.objects.create(owner=ada, title="Draft")
        result = dispatching.rename_from_a_view(ada, {"pk": note.pk, "title": "Final"})
        assert result.kind == "instance" and result.value.title == "Final"
        # ``target_checked`` was not claimed, so the object-level check still runs.
        with pytest.raises(NotPermitted):
            dispatching.rename_from_a_view(bob, {"pk": note.pk, "title": "Mine now"})

    def test_a_check_declaring_arguments_refuses_by_what_the_call_names(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Mine")
        spec = dispatching.lockable_note_spec
        assert dispatch(spec, principal=ada, arguments={"pk": note.pk}).value == note
        # Refused before the lookup, so a locked pk is refused whether or not it exists.
        with pytest.raises(NotPermitted, match="That note is locked."):
            dispatch(spec, principal=ada, arguments={"pk": 7})

    def test_the_lock_check_refuses_a_call_it_is_handed_no_arguments_for(self, ada: Any) -> None:
        """``None`` is a transport calling ``authorize()`` without them."""
        with pytest.raises(NotPermitted, match="That note is locked."):
            authorize(dispatching.lockable_note_spec, ada)

    def test_a_wrapped_rule_taking_arguments_keyword_only_is_handed_them(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Mine")
        spec = dispatching.shared_lock_note_spec
        assert dispatch(spec, principal=ada, arguments={"pk": note.pk}).value == note
        with pytest.raises(NotPermitted):
            dispatch(spec, principal=ada, arguments={"pk": 7})

    @pytest.mark.parametrize(("own", "admitted"), [(7, False), (8, True)])
    def test_a_wrapper_naming_the_keyword_decides_by_its_own_value(
        self, ada: Any, own: int, admitted: bool
    ) -> None:
        spec = ServiceSpec(service=lambda: None, permissions=[dispatching.UnlessLocked(own)])
        for called in (7, 8):
            if admitted:
                authorize(spec, ada, arguments={"pk": called})
            else:
                with pytest.raises(NotPermitted):
                    authorize(spec, ada, arguments={"pk": called})

    def test_combined_checks_admit_the_owner_or_staff_and_never_the_suspended(
        self, ada: Any, bob: Any
    ) -> None:
        note = Note.objects.create(owner=ada, title="Mine")
        spec, arguments = dispatching.open_note_spec, {"pk": note.pk}
        assert dispatch(spec, principal=ada, arguments=arguments).value == note
        with pytest.raises(NotPermitted, match="Only its owner or staff may open a note."):
            dispatch(spec, principal=bob, arguments=arguments)
        bob.is_staff = True
        assert dispatch(spec, principal=bob, arguments=arguments).value == note
        bob.username = "mallory"
        with pytest.raises(NotPermitted, match="Suspended accounts may open nothing."):
            dispatch(spec, principal=bob, arguments=arguments)

    def test_an_overlay_sits_beneath_the_spec_s_provider(self, ada: Any) -> None:
        result = dispatching.stamp_from_a_view(ada, {"title": "From the caller"})
        assert result.value == "From the caller via web on api"

    def test_a_grant_covers_one_principal_and_never_crosses_a_queue(
        self, ada: Any, bob: Any
    ) -> None:
        grant = Grant(spec=quickstart.rename_note_spec, principal=ada)
        with pytest.raises(NotPermitted, match="does not cover"):
            dispatch(
                quickstart.rename_note_spec,
                principal=bob,
                arguments={"pk": 1, "title": "x"},
                grant=grant,
            )
        with pytest.raises(TypeError, match="cannot be serialized"):
            pickle.dumps(grant)

    def test_a_resolved_target_is_shown_then_acted_on_without_a_second_lookup(
        self, ada: Any
    ) -> None:
        note = Note.objects.create(owner=ada, title="Draft")
        assert dispatching.rename_page(ada, note.pk) == note
        with CaptureQueriesContext(connection) as queries:
            renamed = dispatching.rename_page(ada, note.pk, "Final")
        assert renamed == {"id": note.pk, "title": "Final"}
        looked_up = [q["sql"] for q in queries if q["sql"].startswith("SELECT")]
        assert len(looked_up) == 1  # resolve_target's lookup, and no second one from dispatch

    def test_a_page_admits_by_a_seed_before_the_form(self, ada: Any, bob: Any) -> None:
        ada.groups.add(Group.objects.create(name="chess"))
        form = dispatching.club_note_page(ada, "chess")
        # Built with the keyword its __init__ takes, from the seed dispatch reads.
        assert form.fields["title"].help_text == "Posted to chess."
        assert not form.is_bound
        result = dispatching.club_note_page(ada, "chess", "Openings")
        assert result.kind == "instance" and result.value.title == "chess: Openings"
        with pytest.raises(NotPermitted, match="Members of this club only."):
            dispatching.club_note_page(bob, "chess")
        with pytest.raises(NotPermitted, match="Members of this club only."):
            dispatching.club_note_page(ada, "go")

    def test_a_page_admitting_by_a_seed_resolves_it_once_for_the_call(
        self, ada: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """From the class-level check to the service: ``resolve_seeds`` resolved it, once."""
        ada.groups.add(Group.objects.create(name="chess"))
        asked: list[str] = []

        def counted(club: str) -> Any:
            def resolve() -> str:
                asked.append(club)
                return club

            return dispatching.DEFAULT_POOL_SEEDS.extend(club=resolve)

        monkeypatch.setattr(dispatching, "club_seeds", counted)
        result = dispatching.club_note_page(ada, "chess", "Openings")
        assert result.value.title == "chess: Openings"
        assert asked == ["chess"]

    def test_a_post_that_fails_re_renders_the_form_with_the_dict_dispatch_ran_with(
        self, ada: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ada.groups.add(Group.objects.create(name="chess"))
        contexts: dict[str, Any] = {}
        for name in ("dispatch", "form_keywords"):
            real = getattr(dispatching, name)

            def record(*args: Any, _name: str = name, _real: Any = real, **kwargs: Any) -> Any:
                contexts[_name] = kwargs["call_context"]
                return _real(*args, **kwargs)

            monkeypatch.setattr(dispatching, name, record)
        form = dispatching.club_note_page(ada, "chess", "")
        # Refused by the form itself, not by the shape check ahead of it.
        assert form.is_bound and form.errors["title"] == ["This field is required."]
        assert form.fields["title"].help_text == "Posted to chess."
        assert contexts["form_keywords"] is contexts["dispatch"]

    def test_a_page_checks_a_form_scoped_by_a_seed_before_it_posts(
        self, ada: Any, bob: Any
    ) -> None:
        ada.groups.add(Group.objects.create(name="chess"))
        # The form is built with the club seed; without it.
        assert dispatching.check_club_note(ada, "chess", "Openings") == {"title": "Openings"}
        with pytest.raises(InvalidArguments) as refused:
            dispatching.check_club_note(ada, "chess", "")
        assert refused.value.detail == {"title": ["This field is required."]}
        with pytest.raises(NotPermitted, match="Members of this club only."):
            dispatching.check_club_note(bob, "chess", "Openings")
        assert not Note.objects.exists()

    def test_the_club_a_check_admitted_is_the_club_the_call_runs_in(self, ada: Any) -> None:
        ada.groups.add(Group.objects.create(name="chess"))
        clubs = iter(["chess", "go"])  # a second read would answer differently

        result = dispatching.post_to_a_club_checked_first(ada, lambda: next(clubs), "Openings")

        assert result.value.title == "chess: Openings"
        assert next(clubs) == "go"

    def test_resolve_target_refuses_and_reports_as_dispatch_would(self, ada: Any, bob: Any) -> None:
        note = Note.objects.create(owner=ada, title="Draft")
        with pytest.raises(NotPermitted):
            dispatching.rename_page(bob, note.pk)
        assert dispatching.rename_page(ada, note.pk + 1) is None

    def test_binding_outside_dispatch_returns_only_the_validators_values(self, ada: Any) -> None:
        note = Note.objects.create(owner=ada, title="Draft")
        bound = dispatching.bind_rename(ada, note, {"pk": note.pk, "title": "Final"})
        assert bound == {"title": "Final"}
        with pytest.raises(InvalidArguments) as refused:
            dispatching.bind_rename(ada, note, {"pk": note.pk})
        assert refused.value.detail == {"title": ["This field is required."]}

    def test_a_charge_follows_whether_the_call_was_admitted(self, ada: Any) -> None:
        charged: list[int] = []

        def charge() -> None:
            charged.append(1)

        # Admitted and well-formed, then admitted with a refused row: both are charged.
        checked = dispatching.spend_a_call_on_the_admitted(ada, {"items": [{"title": "a"}]}, charge)
        assert checked == {"items": [{"title": "a"}]}
        refused = dispatching.spend_a_call_on_the_admitted(
            ada, {"items": [{"title": "a"}, {"title": 3}]}, charge
        )
        assert refused == {"items": {1: {"title": ["Expected a string."]}}}
        assert len(charged) == 2
        dispatching.spend_a_call_on_the_admitted(ada, {"items": 3}, charge)
        assert len(charged) == 2
        with pytest.raises(NotPermitted):
            dispatching.spend_a_call_on_the_admitted(
                AnonymousUser(), {"items": [{"title": "a"}]}, charge
            )
        assert len(charged) == 2

    def test_an_import_is_refused_before_its_rows_are_read(self, ada: Any) -> None:
        read: list[int] = []

        def rows(*titles: str) -> Callable[[], list[dict[str, Any]]]:
            def read_rows() -> list[dict[str, Any]]:
                read.append(1)
                return [{"title": title} for title in titles]

            return read_rows

        with pytest.raises(NotPermitted):
            dispatching.import_notes(AnonymousUser(), rows("a"))
        assert read == []
        assert [note.title for note in dispatching.import_notes(ada, rows("a", "b"))] == ["a", "b"]
        with pytest.raises(InvalidArguments):
            dispatching.import_notes(ada, rows())
        assert len(read) == 2

    def test_a_chain_reads_the_notes_of_its_last_link(self, ada: Any, bob: Any) -> None:
        mine = Note.objects.create(owner=ada, title="Mine")
        Note.objects.create(owner=bob, title="Theirs")
        assert list(dispatching.notes_of(user=ActingFor((bob, ada)))) == [mine]
        assert list(dispatching.notes_of(user=ada)) == [mine]

    def test_a_queued_chain_is_resolved_again_and_dispatched(self, ada: Any, bob: Any) -> None:
        spec = ServiceSpec(service=lambda *, user: user, permissions=[Unrestricted()])
        result = dispatching.run_queued(spec, [("client", "bob"), ("user", ada.pk)], {})
        assert result.value == ActingFor((bob, ada))
        with pytest.raises(PrincipalUnavailable):
            dispatching.run_queued(spec, [("client", "nobody"), ("user", ada.pk)], {})

    def test_the_policy_refuses_staff_superusers_and_the_actor_themselves(
        self, ada: Any, bob: Any
    ) -> None:
        assert not dispatching.may_impersonate(bob, ada)
        kind = ContentType.objects.get_for_model(Note)
        # ``has_perm`` reads the app label off the content type.
        ContentType.objects.filter(pk=kind.pk).update(app_label="support")
        bob.user_permissions.add(
            Permission.objects.create(content_type=kind, codename="impersonate", name="i")
        )
        bob = get_user_model().objects.get(pk=bob.pk)
        assert dispatching.may_impersonate(bob, ada)
        assert not dispatching.may_impersonate(bob, bob)
        users = get_user_model().objects
        assert not dispatching.may_impersonate(bob, users.create_user("c", is_staff=True))
        assert not dispatching.may_impersonate(bob, users.create_user("d", is_superuser=True))

    def test_an_impersonated_call_runs_as_its_subject_where_the_policy_allows(
        self, ada: Any, bob: Any
    ) -> None:
        Note.objects.create(owner=ada, title="Mine")
        Note.objects.create(owner=bob, title="Theirs")
        with pytest.raises(NotPermitted):
            dispatching.titles_as(bob, ada)
        with override_settings(SERVICE_SPECS_IMPERSONATION_POLICY=ANYONE):
            assert dispatching.titles_as(bob, ada) == ["Mine"]
            with pytest.raises(NotPermitted):
                dispatch(
                    dispatching.erase_account_spec, principal=Impersonating(bob, ada), arguments={}
                )
            ada.refresh_from_db()
            dispatch(dispatching.erase_account_spec, principal=ada, arguments={})
        assert not get_user_model().objects.filter(username="ada").exists()

    def test_a_service_records_the_actor_a_queued_call_carried(
        self, ada: Any, bob: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        note = Note.objects.create(owner=ada, title="Old")
        spec = ServiceSpec(
            service=dispatching.retitle,
            permissions=[Unrestricted()],
            reads=Parameters.of(Parameter("title", "string", required=True)),
            instance_selector_spec=SelectorSpec(kind=SelectorKind.RETRIEVE, selector=lambda: note),
        )
        pairs = json.loads(json.dumps(dispatching.pairs_of(Impersonating(bob, ada))))
        with (
            caplog.at_level(logging.INFO, logger="support.audit"),
            override_settings(SERVICE_SPECS_IMPERSONATION_POLICY=ANYONE),
        ):
            dispatching.run_queued_as(spec, pairs, {"title": "New"})
            dispatch(spec, principal=ada, arguments={"title": "Newer"})
        assert caplog.messages == [
            f"Note {note.pk} retitled as ada by bob",
            f"Note {note.pk} retitled as ada by ada",
        ]

    def test_a_listing_leaves_out_the_specs_whose_checks_declare_arguments(self, ada: Any) -> None:
        specs = [dispatching.note_spec, dispatching.owned_note_spec]
        assert dispatching.listed_before_any_call(specs) == [dispatching.note_spec]
        # The check does read them: with the call's, it answers.
        note = Note.objects.create(owner=ada, title="Draft")
        result = dispatch(dispatching.owned_note_spec, principal=ada, arguments={"pk": note.pk})
        assert result.kind != "not_found"

    def test_a_listing_hides_what_a_call_with_no_arguments_is_refused(self, ada: Any) -> None:
        specs = [dispatching.note_spec, dispatching.owned_note_spec, dispatching.add_note_spec]
        assert dispatching.offered_to(ada, specs) == specs
        # Refused the class question; the spec whose check reads the arguments is left to the call.
        assert dispatching.offered_to(AnonymousUser(), specs) == [dispatching.owned_note_spec]
        Note.objects.bulk_create(Note(owner=ada, title=title) for title in "abc")
        assert dispatching.offered_to(ada, specs) == specs[:2]
        with pytest.raises(NotPermitted):
            dispatch(dispatching.add_note_spec, principal=ada, arguments={})

    def test_a_call_is_refused_at_enqueue_as_dispatch_would_refuse_it(self, ada: Any) -> None:
        queue: list[Any] = []
        dispatching.enqueue_rename(ada, {"pk": 1, "title": "Final"}, queue)
        assert queue == [(ada.pk, {"pk": 1, "title": "Final"})]
        with pytest.raises(InvalidArguments) as refused:
            dispatching.enqueue_rename(ada, {"title": "Final"}, queue)
        assert refused.value.detail == {"pk": ["This field is required."]}
        with pytest.raises(NotPermitted):
            dispatching.enqueue_rename(AnonymousUser(), {"pk": 1, "title": "Final"}, queue)
        assert len(queue) == 1

    def test_a_spec_that_cannot_hold_is_refused_where_it_is_registered(self) -> None:
        # Without a seed of its name, every call would fail on ``tenant``.
        bare = dispatching.ToolRegistry()
        with pytest.raises(ImproperlyConfigured, match=r"\['tenant'\], which nothing fills"):
            bare.register("tenant", dispatching.tenant_name_spec)
        assert bare.tools == {}
        seeded = dispatching.ToolRegistry(
            dispatching.DEFAULT_POOL_SEEDS.extend(tenant=lambda: "acme")
        )
        seeded.register("tenant", dispatching.tenant_name_spec)
        seeded.register("rename", quickstart.rename_note_spec)
        assert set(seeded.tools) == {"tenant", "rename"}

    def test_an_array_read_with_no_items_over_a_typed_keyword_is_refused(self) -> None:
        registry = dispatching.ToolRegistry()
        with pytest.raises(ImproperlyConfigured, match=r"\['pks'\].*items"):
            registry.register("notes", dispatching.any_pks_spec)
        assert registry.tools == {}
        registry.register("notes", dispatching.integer_pks_spec)
        assert set(registry.tools) == {"notes"}

    def test_a_registry_may_refuse_a_field_its_service_never_reads(self) -> None:
        advertising = dispatching.AdvertisingToolRegistry()
        with pytest.raises(ImproperlyConfigured, match=r"would advertise \['note'\]"):
            advertising.register("retitle", dispatching.retitle_spec)
        assert advertising.tools == {}
        advertising.register("rename", quickstart.rename_note_spec)
        # The answer is the registry's to act on: the plain one registers it, and it runs.
        plain = dispatching.ToolRegistry()
        plain.register("retitle", dispatching.retitle_spec)
        assert set(plain.tools) == {"retitle"}
        result = dispatching.dispatch(
            dispatching.retitle_spec,
            principal=make_user("ada"),
            arguments={"title": "kept", "note": "dropped"},
        )
        assert result.value == "kept"

    def test_a_server_argument_outranks_the_caller_and_a_withheld_one_is_never_read(
        self, ada: Any, bob: Any
    ) -> None:
        beta = Note.objects.create(owner=ada, title="Beta")
        alpha = Note.objects.create(owner=ada, title="Alpha")
        Note.objects.create(owner=bob, title="Bob's")
        tool = dispatching.notes_tool(ada)
        # Bob's pk and a descending order are both dropped.
        assert list(tool({"author_pk": bob.pk, "ordering": "-title"}).value) == [alpha, beta]
        assert list(tool({"ordering": "null", "search": "be"}).value) == [beta]
        with pytest.raises(InvalidArguments) as refused:
            tool({"rogue": 1})
        assert refused.value.detail == {"rogue": ["Unknown argument."]}

    def test_the_tool_hands_binding_and_dispatch_the_one_dict_of_the_call(
        self, ada: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        contexts: dict[str, Any] = {}
        for name in ("apply_server_arguments", "dispatch"):
            real = getattr(dispatching, name)

            def record(*args: Any, _name: str = name, _real: Any = real, **kwargs: Any) -> Any:
                contexts[_name] = kwargs["call_context"]
                return _real(*args, **kwargs)

            monkeypatch.setattr(dispatching, name, record)
        dispatching.notes_tool(ada)({"search": "be"})
        # A dict, not two Nones: each helper would mint its own for a call handed none.
        assert isinstance(contexts["dispatch"], dict)
        assert contexts["apply_server_arguments"] is contexts["dispatch"]

    def test_the_caller_is_offered_only_what_the_server_does_not_answer(self, ada: Any) -> None:
        server = ServerArguments(values={"author_pk": ada.pk}, withheld=frozenset({"ordering"}))
        schema = spec_input_schema(dispatching.notes_by_spec)
        assert sorted(schema["properties"]) == ["author_pk", "ordering", "search"]
        assert dispatching.offered(schema, server) == ["search"]

    def test_a_binding_nobody_could_satisfy_fails_where_the_tool_is_built(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="which no call could then do without"):
            check_server_arguments(
                dispatching.notes_by_spec, ServerArguments(withheld=frozenset({"author_pk"}))
            )

    def test_a_withheld_path_is_neither_offered_nor_taken(self, ada: Any) -> None:
        sent = {"address": {"city": "Riga", "verified": True}}
        moved = dispatching.move_as_a_caller(ada, sent).value
        assert moved.address == dispatching.Address(city="Riga", verified=False)
        assert sent["address"]["verified"] is True
        schema = spec_caller_input_schema(
            dispatching.move_spec, server_arguments=dispatching.unverified
        )
        assert list(schema["properties"]["address"]["properties"]) == ["city"]

    def test_a_seed_reaches_the_service_and_no_caller_can_supply_it(self, ada: Any) -> None:
        result = dispatching.create_signed_note(ada, "Hello")
        assert result.value.title == "Hello, by ada"
        with pytest.raises(InvalidArguments) as refused:
            dispatch(
                dispatching.sign_note_spec,
                principal=ada,
                arguments={"title": "Hello", "signature": "someone else"},
                pool_seeds=dispatching.seeds,
            )
        assert refused.value.detail == {"signature": ["Unknown argument."]}

    def test_a_reflected_read_is_filled_by_its_seed_and_never_by_a_caller(self, ada: Any) -> None:
        Note.objects.create(owner=ada, title="Mine, by ada")
        Note.objects.create(owner=ada, title="Theirs, by bob")
        result = dispatching.my_signed_notes(ada)
        assert [note.title for note in result.value] == ["Mine, by ada"]
        with pytest.raises(InvalidArguments) as refused:
            dispatch(
                dispatching.signed_notes_spec,
                principal=ada,
                arguments={"signature": "bob"},
                pool_seeds=dispatching.seeds,
            )
        assert refused.value.detail == {"signature": ["Unknown argument."]}

    def test_a_field_named_like_a_seed_is_the_caller_s_and_the_seed_keeps_its_value(
        self, ada: Any
    ) -> None:
        result = dispatching.create_countersigned_note(ada, "Hello", "bob")
        assert result.value.title == "Hello, by bob for ada"

    def test_a_spec_declaring_a_seeds_name_is_refused(self, ada: Any) -> None:
        clashing = SelectorSpec(
            kind=SelectorKind.LIST,
            selector=lambda *, signature: Note.objects.none(),
            permissions=[declaring.IsSignedIn()],
            reads=Parameters.of(Parameter("signature", "string")),
        )
        with pytest.raises(ImproperlyConfigured, match="registered pool seed"):
            dispatch(clashing, principal=ada, arguments={}, pool_seeds=dispatching.seeds)

    def test_a_dispatchers_own_name_cannot_be_registered(self) -> None:
        with pytest.raises(ValueError, match="reserved pool seed"):
            dispatching.seeds.extend(user=lambda: None)

    def test_a_transport_builds_its_pool_under_the_call_s_request_seed(self, ada: Any) -> None:
        request = SimpleNamespace(META={"REMOTE_ADDR": "10.0.0.7"})
        pool = dispatching.pool_for(ada, request)
        assert pool["request"] == "10.0.0.7"
        assert pool["user"] is ada
        # The context the resolver read is no entry of the pool.
        assert set(pool) == {"user", "impersonator", "progress", "request"}
        with pytest.raises(TypeError, match="'request'"):
            base_pool(user=ada, seeds=dispatching.request_seeds, request=request)

    def test_a_service_reports_to_the_transports_reporter(self, ada: Any) -> None:
        Note.objects.create(owner=ada, title="One")
        Note.objects.create(owner=ada, title="Two")
        calls: list[tuple[Any, ...]] = []

        def report(
            progress: float,
            total: float | None = None,
            message: str | None = None,
            meta: Any = None,
        ) -> None:
            calls.append((progress, total, message))

        assert dispatching.retitle_all_reporting(ada, "Done", report) == 2
        assert calls == [(1, 2, "retitling notes"), (2, 2, "retitling notes")]
        assert set(Note.objects.values_list("title", flat=True)) == {"Done"}

    def test_with_no_reporter_the_service_runs_unchanged(self, ada: Any) -> None:
        Note.objects.create(owner=ada, title="One")
        result = dispatch(dispatching.retitle_all_spec, principal=ada, arguments={"title": "Done"})
        assert result.value == 1


@pytest.mark.django_db(transaction=True)
class TestAsyncDispatch:
    def test_the_sync_entry_point_drives_an_async_service(self) -> None:
        ada = make_user("ada")
        note = Note.objects.create(owner=ada, title="Draft")
        result = dispatch(
            async_dispatch.arename_note_spec,
            principal=ada,
            arguments={"pk": note.pk, "title": "Final"},
        )
        assert present(async_dispatch.arename_note_spec, result) == {
            "id": note.pk,
            "title": "Final",
        }
        note.refresh_from_db()
        assert note.title == "Final"

    async def test_a_worker_dispatches_by_identifier(self) -> None:
        ada = await get_user_model().objects.acreate(username="ada")
        note = await Note.objects.acreate(owner=ada, title="Draft")
        renamed = await async_dispatch.rename_from_a_worker(
            ada.pk, {"pk": note.pk, "title": "Final"}
        )
        assert renamed == {"id": note.pk, "title": "Final"}
        await note.arefresh_from_db()
        assert note.title == "Final"

    async def test_a_missing_or_deactivated_principal_is_refused(self) -> None:
        gone = await get_user_model().objects.acreate(username="gone", is_active=False)
        for identifier in (gone.pk, 404, "not a key"):
            with pytest.raises(PrincipalUnavailable):
                await async_dispatch.rename_from_a_worker(identifier, {"pk": 1, "title": "x"})

    async def test_the_object_level_check_runs_on_the_async_path(self) -> None:
        ada = await get_user_model().objects.acreate(username="ada")
        bob = await get_user_model().objects.acreate(username="bob")
        note = await Note.objects.acreate(owner=ada, title="Draft")
        with pytest.raises(NotPermitted):
            await async_dispatch.rename_from_a_worker(bob.pk, {"pk": note.pk, "title": "x"})


class TestArguments:
    def test_every_problem_comes_back_in_one_tree(self) -> None:
        assert arguments.refusal(arguments.ARGUMENTS) == arguments.REFUSED

    def test_the_arguments_a_call_left_out_are_named_and_a_row_s_are_not(self) -> None:
        assert arguments.left_out({"books": "x"}) == ("name",)
        assert arguments.left_out({"name": "x", "books": "x"}) == ()
        assert arguments.left_out(arguments.ARGUMENTS) == ()
        assert arguments.left_out({"name": "Ursula"}) == ()

    def test_each_message_carries_its_code(self) -> None:
        assert arguments.codes(arguments.refusal(arguments.ARGUMENTS)) == arguments.CODES

    def test_a_message_with_no_code_reads_as_invalid(self) -> None:
        # A Validator's own plain string, as DRF reads a message raised with no code.
        assert arguments.codes({"title": ["Too dull."]}) == {"title": ["invalid"]}

    def test_the_tree_serializes_with_its_row_keys_as_strings(self) -> None:
        assert json.loads(json.dumps(arguments.REFUSED))["books"].keys() == {"1", "2"}

    def test_ignore_drops_an_undeclared_key_at_every_level(self) -> None:
        assert arguments.lenient(arguments.SENT) == arguments.KEPT

    def test_a_flat_transport_reads_strings_as_typed_json(self) -> None:
        assert arguments.from_argv(arguments.ARGV) == arguments.TYPED

    def test_an_array_is_bounded_where_it_declares_no_maximum(self) -> None:
        with pytest.raises(InvalidArguments) as refused:
            check_arguments(arguments.IDS, {"ids": list(range(1001))})
        assert refused.value.detail == arguments.TOO_LONG
        assert check_arguments(arguments.IDS, {"ids": list(range(1000))})["ids"][-1] == 999

    def test_a_declared_length_bounds_it_both_ways(self) -> None:
        with pytest.raises(InvalidArguments) as refused:
            check_arguments(arguments.PAGE, {"ids": []})
        assert refused.value.detail == arguments.TOO_SHORT
        with pytest.raises(InvalidArguments) as refused:
            check_arguments(arguments.PAGE, {"ids": list(range(51))})
        assert refused.value.detail == {"ids": ["Ensure this field has no more than 50 elements."]}

    def test_a_setting_of_none_bounds_no_array(self) -> None:
        assert len(arguments.unbounded({"ids": list(range(1001))})["ids"]) == 1001

    def test_a_boolean_has_four_spellings(self) -> None:
        with pytest.raises(InvalidArguments) as refused:
            arguments.from_argv({"published": "yes"})
        assert refused.value.detail == {"published": ["Enter true, false, 1 or 0."]}

    def test_a_nested_parameter_has_no_flat_spelling(self) -> None:
        with pytest.raises(InvalidArguments) as refused:
            coerce_flat(arguments.AUTHOR, {"books": "The Dispossessed"})
        assert refused.value.detail == {
            "books": ["This argument has nested parameters, which a flat transport cannot send."]
        }

    def test_neither_error_family_subclasses_the_other(self) -> None:
        assert not issubclass(DispatchError, ServiceError)
        assert not issubclass(ServiceError, DispatchError)
        for refusal in (InvalidArguments, NotPermitted, PrincipalUnavailable):
            assert issubclass(refusal, DispatchError)
            assert not issubclass(refusal, ServiceError)


def _conflicting(*, title: str) -> None:
    raise ServiceConflict(f"{title!r} is taken.")


def _invalid(*, title: str) -> None:
    raise ServiceValidationError({"title": ["Too dull."]})


def _invalid_as_a_whole(*, title: str) -> None:
    raise ServiceValidationError("Pick another day.")


def _missing(*, title: str) -> None:
    raise ServiceNotFound("No such shelf.")


def _refusing(*, title: str) -> None:
    raise ServiceError("Not today.")


def _raising(exc: Exception) -> Any:
    def service(*, title: str) -> None:
        raise exc

    return service


@pytest.mark.django_db
class TestTransport:
    def test_each_outcome_has_its_own_answer(self, ada: Any, bob: Any) -> None:
        spec = quickstart.rename_note_spec
        note = Note.objects.create(owner=ada, title="Draft")
        answer = transport.answer
        assert answer(spec, ada, {"pk": note.pk, "title": "Final"}) == (
            200,
            {"id": note.pk, "title": "Final"},
        )
        assert answer(spec, ada, {"pk": note.pk}) == (400, {"title": ["This field is required."]})
        assert answer(spec, bob, {"pk": note.pk, "title": "x"}) == (
            403,
            {"detail": "Only the note's owner may rename it."},
        )
        assert answer(spec, ada, {"pk": 404, "title": "x"}) == (404, {"detail": "Not found."})

    @pytest.mark.parametrize(
        ("service", "expected"),
        [
            (_invalid, (400, {"title": ["Too dull."]})),
            (_invalid_as_a_whole, (400, {"non_field_errors": ["Pick another day."]})),
            (_missing, (404, {"detail": "No such shelf."})),
            (_conflicting, (409, {"detail": "'Final' is taken."})),
            (_refusing, (422, {"detail": "Not today."})),
        ],
    )
    def test_the_operations_own_refusals(self, ada: Any, service: Any, expected: Any) -> None:
        spec = ServiceSpec(
            service=service,
            permissions=[declaring.IsSignedIn()],
            validator=DataclassValidator(quickstart.Rename),
        )
        assert transport.answer(spec, ada, {"title": "Final"}) == expected

    @pytest.mark.parametrize(
        ("refusal", "expected"),
        [
            (InvalidArguments({"title": ["Too dull."]}), (400, {"title": ["Too dull."]})),
            (NotPermitted("No."), (403, {"detail": "No."})),
            (PrincipalUnavailable(), (403, {"detail": "The acting principal is unavailable."})),
            (ServiceValidationError({"title": ["Too dull."]}), (400, {"title": ["Too dull."]})),
            (
                ServiceValidationError("Pick another day."),
                (400, {"non_field_errors": ["Pick another day."]}),
            ),
            (
                ServiceValidationError(["One.", "Two."]),
                (400, {"non_field_errors": ["One.", "Two."]}),
            ),
            (ServiceNotFound("No such shelf."), (404, {"detail": "No such shelf."})),
            (ServiceConflict("Taken."), (409, {"detail": "Taken."})),
            (ServiceError("Not today."), (422, {"detail": "Not today."})),
            # A base may be raised bare, so the ladder answers it below its subclasses.
            (DispatchError("Not dispatched."), (400, {"detail": "Not dispatched."})),
        ],
        ids=lambda value: f"{type(value).__name__}-{value}" if isinstance(value, Exception) else "",
    )
    def test_the_ladder_answers_each_refusal_with_djangorestframework_services_status(
        self, ada: Any, refusal: Any, expected: Any
    ) -> None:
        spec = ServiceSpec(
            service=_raising(refusal),
            permissions=[declaring.IsSignedIn()],
            validator=DataclassValidator(quickstart.Rename),
        )
        assert transport.answer(spec, ada, {"title": "Final"}) == expected


@pytest.mark.django_db
class TestRelations:
    BOOKS = [{"title": "The Dispossessed", "price": "9.99"}, {"title": "Lathe", "price": 12.5}]

    def _create(self, user: Any) -> Any:
        return dispatch(
            relations.create_author_spec,
            principal=user,
            arguments={"name": "Ursula", "books": self.BOOKS},
        )

    def test_a_create_writes_the_author_and_its_books(self, ada: Any) -> None:
        result = self._create(ada)
        # The service's ``data`` is the instance the dataclass Validator built.
        assert isinstance(result.data, declaring.AuthorIn)
        author = result.value
        first, second = author.books.all()
        assert result.service_result.get_child_change("books") == ChildCollectionChange(
            relation="books", created=(first.pk, second.pk)
        )
        assert present(relations.create_author_spec, result) == {
            "id": author.pk,
            "name": "Ursula",
            "books": [
                {"id": first.pk, "title": "The Dispossessed", "price": "9.99", "status": "draft"},
                {"id": second.pk, "title": "Lathe", "price": "12.50", "status": "draft"},
            ],
        }

    def test_an_update_reconciles_the_books_by_primary_key(self, ada: Any) -> None:
        author = self._create(ada).value
        kept, dropped = author.books.all()
        result = dispatch(
            relations.update_author_spec,
            principal=ada,
            arguments={
                "pk": author.pk,
                "books": [
                    {"pk": kept.pk, "title": "The Dispossessed", "price": "10.99"},
                    {"title": "Always Coming Home", "price": "8"},
                ],
            },
        )
        added = Book.objects.get(title="Always Coming Home")
        assert result.service_result.get_child_change("books") == ChildCollectionChange(
            relation="books", created=(added.pk,), updated=(kept.pk,), deleted=(dropped.pk,)
        )
        assert not Book.objects.filter(pk=dropped.pk).exists()
        author.refresh_from_db()
        assert author.name == "Ursula"
        assert result.service_result.changed_fields == ()
        assert [b["price"] for b in present(relations.update_author_spec, result)["books"]] == [
            "10.99",
            "8.00",
        ]

    def test_an_omitted_relation_is_left_alone(self, ada: Any) -> None:
        author = self._create(ada).value
        result = dispatch(
            relations.update_author_spec,
            principal=ada,
            arguments={"pk": author.pk, "name": "Ursula K. Le Guin"},
        )
        assert result.service_result.changed_fields == ("name",)
        assert not result.service_result.get_child_change("books")
        assert Book.objects.filter(author=author).count() == 2

    def test_an_explicit_empty_list_removes_every_row(self, ada: Any) -> None:
        author = self._create(ada).value
        result = dispatch(
            relations.update_author_spec,
            principal=ada,
            arguments={"pk": author.pk, "books": []},
        )
        assert len(result.service_result.get_child_change("books").deleted) == 2
        assert Book.objects.filter(author=author).count() == 0

    def test_the_create_dataclass_would_empty_an_update(self, ada: Any) -> None:
        # Why the page gives updates their own dataclass.
        author = self._create(ada).value
        data = declaring.author_validator.validate(
            {"name": "Ursula"}, ValidationContext(ada, author)
        )
        assert data["books"] == []
        change = update_from_input(author, data, relations=relations.BOOKS)
        assert len(change.get_child_change("books").deleted) == 2
        assert Book.objects.filter(author=author).count() == 0

    def test_a_row_the_author_does_not_own_is_refused_at_its_index(self, ada: Any) -> None:
        author = self._create(ada).value
        someone_else = Author.objects.create(name="Someone else")
        theirs = Book.objects.create(author=someone_else, title="Theirs", price="1.00")
        with pytest.raises(ServiceValidationError) as refused:
            dispatch(
                relations.update_author_spec,
                principal=ada,
                arguments={
                    "pk": author.pk,
                    "books": [{"pk": theirs.pk, "title": "Mine", "price": 1}],
                },
            )
        assert list(refused.value.detail) == ["books"]
        assert list(refused.value.detail["books"]) == [0]
        assert list(refused.value.detail["books"][0]) == ["non_field_errors"]
        theirs.refresh_from_db()
        assert theirs.title == "Theirs"

    def test_a_malformed_row_is_refused_before_the_service_runs(self, ada: Any) -> None:
        author = self._create(ada).value
        with pytest.raises(InvalidArguments) as refused:
            dispatch(
                relations.update_author_spec,
                principal=ada,
                arguments={
                    "pk": author.pk,
                    "books": [
                        {"title": "Fine", "price": "1"},
                        {"title": "Lost", "price": "1", "status": "lost"},
                    ],
                },
            )
        assert refused.value.detail == {
            "books": {
                1: {"status": ["Select a valid choice. lost is not one of the available choices."]}
            }
        }
        assert Book.objects.filter(author=author).count() == 2

    def test_a_delete_cascades_through_the_same_map_and_names_each_row(self, ada: Any) -> None:
        author = self._create(ada).value
        books = tuple(sorted(author.books.values_list("pk", flat=True)))
        result = dispatch(deleting.delete_author_spec, principal=ada, arguments={"pk": author.pk})
        assert result.kind == "instance"
        assert tuple(sorted(result.value)) == books
        assert not Author.objects.filter(pk=author.pk).exists()
        assert not Book.objects.filter(pk__in=books).exists()

    def test_delete_model_takes_the_books_first_and_returns_nothing(self, ada: Any) -> None:
        author = self._create(ada).value
        books = list(author.books.values_list("pk", flat=True))
        assert books
        result = dispatch(deleting.retire_author_spec, principal=ada, arguments={"pk": author.pk})
        assert result.value is None
        assert not Author.objects.filter(pk=author.pk).exists()
        assert not Book.objects.filter(pk__in=books).exists()


@pytest.fixture
def row_error_registered() -> Iterator[None]:
    """The example's registration, undone after the test so it reaches no other."""
    before = dict(ROW_ERROR_READERS)
    row_errors.ready()
    yield
    ROW_ERROR_READERS.clear()
    ROW_ERROR_READERS.update(before)


@pytest.mark.django_db
class TestRowErrors:
    def test_a_registered_refusal_lands_at_its_row_and_keeps_its_class(
        self, row_error_registered: None
    ) -> None:
        books = [{"title": "Fine", "price": "1"}, {"title": "LOUD", "price": "1"}]
        with pytest.raises(row_errors.CatalogueRefusal) as refused:
            row_errors.create_author(data={"name": "Ada", "books": books})
        assert refused.value.detail == {"books": {1: {"title": ["No titles in capitals."]}}}

    def test_registering_it_again_changes_nothing(self, row_error_registered: None) -> None:
        row_errors.ready()
        assert ROW_ERROR_READERS[row_errors.CatalogueRefusal] is row_errors.read_refusal


class TestRegistry:
    def test_views_are_snapshots_in_the_order_asked_for(self) -> None:
        assert [e.name for e in registry.agent_tools] == ["list_notes", "rename_note"]
        assert [e.name for e in registry.command_line] == ["create_author", "list_notes"]
        assert [e.name for e in registry.registry.queries()] == ["list_notes"]
        assert registry.registry.specs()["rename_note"] is quickstart.rename_note_spec

    def test_a_later_registration_does_not_reach_an_earlier_view(self) -> None:
        source = SpecRegistry(registry.registry.all())
        view = source.by_tag("notes")
        source.register("show_note", dispatching.note_spec, tags=("notes",))
        assert "show_note" in source and "show_note" not in view

    def test_an_operation_with_no_permissions_is_refused_at_registration(self) -> None:
        undeclared = SelectorSpec(kind=SelectorKind.LIST, selector=Note.objects.none)
        with pytest.raises(ImproperlyConfigured, match=r"permissions=\[Unrestricted\(\)\]"):
            SpecRegistry().register("undeclared", undeclared)

    def test_chained_tags_intersect(self) -> None:
        writes = registry.registry.by_tag("catalogue").by_tag("write")
        assert [e.name for e in writes] == ["create_author", "update_author"]
        assert len(registry.registry.by_tag()) == 0

    def test_an_unknown_name_in_a_subset_is_refused(self) -> None:
        with pytest.raises(KeyError, match="not registered"):
            registry.registry.subset("list_notez")

    def test_merging_two_registries_that_share_a_name_is_refused(self) -> None:
        other = SpecRegistry()
        other.register("list_notes", declaring.list_notes_spec)
        with pytest.raises(ValueError, match="already registered"):
            registry.registry.merge(other)

    def test_only_a_spec_can_be_registered(self) -> None:
        with pytest.raises(TypeError, match="expected a ServiceSpec or SelectorSpec"):
            SpecRegistry().register("loose", quickstart.rename_note)

    def test_a_declaration_of_another_library_s_is_kept_and_compiled_once(self) -> None:
        assert registry.entry is not None
        assert registry.entry.spec is registry.listing
        assert kernel_spec(registry.listing) is registry.compiled
        assert [e.name for e in registry.mixed.queries()] == ["legacy_notes", "list_notes"]

    def test_a_variant_replaces_the_base_s_reads_and_leaves_the_base_alone(self) -> None:
        assert registry.search_only.parameters().names() == {"search"}
        assert declaring.list_notes_spec.parameters().names() == {"search", "ordering"}
        assert registry.search_only.selector is declaring.list_notes_spec.selector

    def test_the_variant_serves_under_the_operation_s_own_name_in_its_own_registry(self) -> None:
        swapped = registry.command_line_registry.get("list_notes")
        assert swapped is not None
        assert swapped.spec is registry.search_only
        assert swapped.tags == {"notes", "read"}
        assert [e.name for e in registry.command_line_registry] == [
            e.name for e in registry.registry
        ]
        source = registry.registry.get("list_notes")
        assert source is not None and source.spec is declaring.list_notes_spec

    @pytest.mark.django_db
    def test_the_variant_runs_and_refuses_the_argument_it_no_longer_takes(self, ada: Any) -> None:
        Note.objects.create(title="Apples", owner=ada)
        result = dispatch(registry.search_only, principal=ada, arguments={"search": "app"})
        assert [note.title for note in result.value] == ["Apples"]
        with pytest.raises(InvalidArguments):
            dispatch(registry.search_only, principal=ada, arguments={"ordering": "-title"})

    def test_replace_refuses_a_name_that_is_not_registered(self) -> None:
        with pytest.raises(KeyError, match="not registered"):
            registry.registry.replace("list_notez", registry.search_only)

    def test_a_name_is_registered_once(self) -> None:
        with pytest.raises(ValueError, match="already registered"):
            SpecRegistry(registry.registry.all()).register("list_notes", declaring.list_notes_spec)


def _documented() -> list[tuple[str, str]]:
    """``(exported name, dotted path)`` for every ``:::`` entry in the reference page."""
    text = (ROOT / "docs" / "reference.md").read_text()
    paths = re.findall(r"^::: ([\w.]+)$", text, re.MULTILINE)
    return [(path.rsplit(".", 1)[1], path) for path in paths]


def _exporter(path: str) -> ModuleType:
    """Where a documented name is public: its optional adapter's subpackage, else the root."""
    for adapter in OPTIONAL_LIBRARY_ADAPTERS:
        if path.startswith(f"{adapter}."):
            return importlib.import_module(adapter)
    return django_service_specs


class TestReference:
    def test_every_public_name_has_a_reference_entry(self) -> None:
        # The root's names and, since the root cannot re-export them.
        public = set(django_service_specs.__all__) - {"__version__"}
        for adapter in OPTIONAL_LIBRARY_ADAPTERS:
            public |= set(importlib.import_module(adapter).__all__)
        assert sorted(name for name, _ in _documented()) == sorted(public)

    def test_every_entry_names_the_object_the_package_exports(self) -> None:
        for name, path in _documented():
            module = importlib.import_module(path.rpartition(".")[0])
            assert getattr(module, name) is getattr(_exporter(path), name)

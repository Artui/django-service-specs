from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any, cast

import pytest
from asgiref.sync import async_to_sync
from django import forms
from django.core.exceptions import ImproperlyConfigured
from django.http import Http404
from django.shortcuts import get_object_or_404
from typing_extensions import TypedDict

from django_service_specs.adapters.forms.form_validator import FormValidator
from django_service_specs.authorization.not_permitted import NotPermitted
from django_service_specs.authorization.principal_unavailable import PrincipalUnavailable
from django_service_specs.dispatch.adispatch import adispatch
from django_service_specs.dispatch.authorize import authorize
from django_service_specs.dispatch.check_call import check_call
from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.dispatch.dispatch_result import DispatchResult
from django_service_specs.dispatch.grant import Grant
from django_service_specs.dispatch.resolve_seeds import resolve_seeds
from django_service_specs.dispatch.resolve_target import resolve_target
from django_service_specs.dispatch.resolved_target import ResolvedTarget
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.pool.pool_seeds import DEFAULT_POOL_SEEDS
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.utils import (
    CONTEXT_ARGUMENTS,
    OPEN,
    PK,
    TENANT_SEEDS,
    Arguing,
    AskedWith,
    Offered,
    OwnerOnly,
    Record,
    Refuse,
    Scoped,
    Tenancy,
    Titled,
    Viewing,
    a_view,
    building,
    make_user,
    note_by_pk,
    notes_of,
)
from tests.dispatch_app.models import Note
from tests.specs.utils import Foreign

pytestmark = pytest.mark.django_db

REQUIRED = ["This field is required."]


@pytest.fixture
def ada() -> Any:
    return make_user("ada")


@pytest.fixture
def bob() -> Any:
    return make_user("bob")


class _NoteForm(forms.Form):
    title = forms.CharField()


class _Counting:
    """A RETRIEVE target selector that counts its calls."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, *, pk: int) -> Any:
        self.calls += 1
        return Note.objects.filter(pk=pk)


def _update(
    check: Any = None, *, allow_none: bool = False, selector: Callable[..., Any] = note_by_pk
) -> ServiceSpec:
    return ServiceSpec(
        service=Record(),
        permissions=[check] if check is not None else OPEN,
        validator=FormValidator(_NoteForm),
        instance_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE, selector=selector, reads=PK, allow_none=allow_none
        ),
    )


def _bulk(check: Any = None) -> ServiceSpec:
    return ServiceSpec(
        service=Record(),
        permissions=[check] if check is not None else OPEN,
        collection_selector_spec=SelectorSpec(kind=SelectorKind.LIST, selector=notes_of),
    )


def _create(check: Any = None) -> ServiceSpec:
    return ServiceSpec(
        service=Record(),
        permissions=[check] if check is not None else OPEN,
        validator=FormValidator(_NoteForm),
    )


def _found(resolved: Any) -> tuple[Any, Grant]:
    assert isinstance(resolved, tuple), resolved
    return resolved


# --- the same answer as dispatch -------------------------------------------------------


def test_a_row_is_the_row_dispatch_acts_on(ada: Any) -> None:
    note = Note.objects.create(owner=ada, title="mine")
    spec = _update()
    target, grant = _found(resolve_target(spec, principal=ada, arguments={"pk": note.pk}))
    assert target == note
    result = dispatch(spec, principal=ada, arguments={"pk": note.pk, "title": "T"})
    assert result.instance == target


class _ServerPk(TypedDict):
    pk: int


def test_a_read_the_lookup_s_kwargs_provider_fills_is_not_demanded_as_dispatch_does_not(
    ada: Any,
) -> None:
    note = Note.objects.create(owner=ada, title="mine")

    def server() -> _ServerPk:
        return {"pk": note.pk}

    spec = ServiceSpec(
        service=Record(),
        permissions=OPEN,
        validator=FormValidator(_NoteForm),
        instance_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE, selector=note_by_pk, reads=PK, kwargs=server
        ),
    )
    target, _ = _found(resolve_target(spec, principal=ada, arguments={}))
    assert target == note
    assert dispatch(spec, principal=ada, arguments={"title": "T"}).instance == note


def test_a_missing_row_is_dispatch_s_not_found(ada: Any) -> None:
    spec = _update()
    resolved = resolve_target(spec, principal=ada, arguments={"pk": 404})
    assert resolved == DispatchResult(kind="not_found")
    assert dispatch(spec, principal=ada, arguments={"pk": 404, "title": "T"}) == resolved


def test_a_missing_row_allow_none_lets_through_is_none(ada: Any) -> None:
    spec = _update(allow_none=True)
    target, grant = _found(resolve_target(spec, principal=ada, arguments={"pk": 404}))
    assert target is None
    result = dispatch(spec, principal=ada, arguments={"pk": 404, "title": "T"})
    assert (result.kind, result.instance) == ("instance", None)


def test_an_object_check_refuses_with_its_own_message_as_dispatch_does(ada: Any, bob: Any) -> None:
    theirs = Note.objects.create(owner=bob, title="theirs")
    spec = _update(Scoped())
    with pytest.raises(NotPermitted) as resolving:
        resolve_target(spec, principal=ada, arguments={"pk": theirs.pk})
    with pytest.raises(NotPermitted) as dispatching:
        dispatch(spec, principal=ada, arguments={"pk": theirs.pk, "title": "T"})
    assert resolving.value.message == dispatching.value.message == "Not within your scope."


def test_an_empty_collection_is_returned_as_a_set(ada: Any) -> None:
    spec = _bulk()
    target, grant = _found(resolve_target(spec, principal=ada, arguments={}))
    assert list(target) == []
    assert target.model is Note
    assert list(dispatch(spec, principal=ada, arguments={}).instance) == []


def test_a_collection_selector_s_none_under_allow_none_resolves_the_empty_list(ada: Any) -> None:
    check = Scoped()
    spec = ServiceSpec(
        service=Record(),
        permissions=[check],
        collection_selector_spec=SelectorSpec(
            kind=SelectorKind.LIST, selector=lambda: None, allow_none=True
        ),
    )
    target, grant = _found(resolve_target(spec, principal=ada, arguments={}))
    assert target == []
    assert check.scopes == [[]]


def test_a_collection_selector_raising_http404_resolves_not_found(ada: Any) -> None:
    check = Scoped()

    def notes(*, pk: int) -> Any:
        return Note.objects.filter(owner=get_object_or_404(Note, pk=pk).owner)

    spec = ServiceSpec(
        service=Record(),
        permissions=[check],
        collection_selector_spec=SelectorSpec(kind=SelectorKind.LIST, selector=notes, reads=PK),
    )

    resolved = resolve_target(spec, principal=ada, arguments={"pk": 404})

    assert (resolved, check.scopes) == (DispatchResult(kind="not_found"), [])


def test_a_collection_selector_s_extend_queryset_http404_passes_through(ada: Any) -> None:
    def refuse(*, queryset: Any) -> Any:
        raise Http404("shaping")

    spec = ServiceSpec(
        service=Record(),
        permissions=[Scoped()],
        collection_selector_spec=SelectorSpec(
            kind=SelectorKind.LIST, selector=lambda: Note.objects.all(), extend_queryset=refuse
        ),
    )

    with pytest.raises(Http404, match="shaping"):
        resolve_target(spec, principal=ada, arguments={})


def test_a_create_resolves_nothing(ada: Any) -> None:
    spec = _create()
    target, grant = _found(resolve_target(spec, principal=ada, arguments={}))
    assert target is None
    assert dispatch(spec, principal=ada, arguments={"title": "T"}).instance is None


def test_a_target_read_left_out_is_refused_as_dispatch_refuses_it(ada: Any) -> None:
    spec = _update()
    with pytest.raises(InvalidArguments) as resolving:
        resolve_target(spec, principal=ada, arguments={})
    with pytest.raises(InvalidArguments) as dispatching:
        dispatch(spec, principal=ada, arguments={"title": "T"})
    assert resolving.value.detail == dispatching.value.detail == {"pk": REQUIRED}


def test_arguments_that_are_no_mapping_are_refused_by_the_shape_check(ada: Any) -> None:
    arguments: Any = [1]
    with pytest.raises(InvalidArguments) as caught:
        resolve_target(_update(), principal=ada, arguments=arguments)
    assert caught.value.detail == {"non_field_errors": ["Expected an object."]}


# --- the scope check -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("make", "arguments", "scope"),
    [
        (_bulk, {}, []),
        (_create, {}, None),
        (lambda check: _update(check, allow_none=True), {"pk": 404}, None),
    ],
    ids=["a-set", "a-create", "an-allow-none-miss"],
)
def test_the_scope_check_refuses_with_its_own_message(
    ada: Any, make: Callable[[Any], ServiceSpec], arguments: dict[str, Any], scope: Any
) -> None:
    check = Scoped(refuse_scope=True)
    with pytest.raises(NotPermitted) as caught:
        resolve_target(make(check), principal=ada, arguments=arguments)
    assert caught.value.message == "Not within your scope."
    assert check.scopes == [scope]


@pytest.mark.parametrize(
    ("make", "arguments", "scope"),
    [
        (_bulk, {}, []),
        (_create, {}, None),
        (lambda check: _update(check, allow_none=True), {"pk": 404}, None),
    ],
    ids=["a-set", "a-create", "an-allow-none-miss"],
)
def test_a_grant_that_checked_a_target_does_not_skip_the_checks_on_what_it_finds(
    ada: Any, make: Callable[[Any], ServiceSpec], arguments: dict[str, Any], scope: Any
) -> None:
    # resolve_target looks its target up itself.
    check = Scoped(refuse_scope=True)
    spec = make(check)
    grant = Grant(spec, ada, target_checked=True)
    with pytest.raises(NotPermitted):
        resolve_target(spec, principal=ada, arguments=arguments, grant=grant)
    assert check.scopes == [scope]


@pytest.mark.parametrize(
    ("make", "arguments", "target"),
    [
        (_bulk, {}, []),
        (_create, {"title": "T"}, None),
        (lambda check: _update(check, allow_none=True), {"pk": 404, "title": "T"}, None),
    ],
    ids=["a-set", "a-create", "an-allow-none-miss"],
)
def test_dispatch_handed_the_target_with_a_grant_that_checked_it_skips_the_scope_check(
    ada: Any, make: Callable[[Any], ServiceSpec], arguments: dict[str, Any], target: Any
) -> None:
    check = Scoped(refuse_scope=True)
    spec = make(check)
    grant = Grant(spec, ada, target_checked=True)
    dispatch(spec, principal=ada, arguments=arguments, grant=grant, target=target)
    assert check.scopes == []


class _ServerPk(TypedDict, total=False):
    pk: int


def test_a_filled_target_read_the_caller_sends_never_reaches_the_lookup(ada: Any, bob: Any) -> None:
    # The provider leaves the key out, as one that fills it for some users only would.
    theirs = Note.objects.create(owner=bob, title="theirs")

    def scoped() -> _ServerPk:
        return {}

    spec = ServiceSpec(
        service=Record(),
        permissions=OPEN,
        instance_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE, selector=note_by_pk, reads=PK, kwargs=scoped
        ),
    )
    for call in (resolve_target, dispatch):
        with pytest.raises(InvalidArguments) as caught:
            call(spec, principal=ada, arguments={"pk": theirs.pk})
        assert caught.value.detail == {"pk": REQUIRED}


# --- dispatch's order, before any lookup -----------------------------------------------


def test_a_deactivated_principal_is_refused_before_any_query(
    ada: Any, django_assert_num_queries: Any
) -> None:
    ada.is_active = False
    with django_assert_num_queries(0), pytest.raises(PrincipalUnavailable):
        resolve_target(_update(), principal=ada, arguments={"pk": 1})


def test_a_class_level_refusal_is_raised_before_any_query(
    ada: Any, django_assert_num_queries: Any
) -> None:
    with django_assert_num_queries(0), pytest.raises(NotPermitted) as caught:
        resolve_target(_update(Refuse()), principal=ada, arguments={"pk": 1})
    assert caught.value.message == "Only editors may run this."


def test_a_grant_for_another_principal_is_refused(ada: Any, bob: Any) -> None:
    spec = _update()
    with pytest.raises(NotPermitted, match="The grant does not cover"):
        resolve_target(spec, principal=ada, arguments={"pk": 1}, grant=Grant(spec, bob))


def test_a_required_validator_field_left_out_is_not_refused(ada: Any) -> None:
    # The GET in front of a form carries the route's arguments alone.
    note = Note.objects.create(owner=ada, title="mine")
    spec = _update()
    for arguments in ({"pk": note.pk}, {"pk": note.pk, "title": "T", "other": 1}):
        target, _ = _found(resolve_target(spec, principal=ada, arguments=arguments))
        assert target == note


def test_a_parameter_a_registered_seed_occupies_is_refused(ada: Any) -> None:
    spec = ServiceSpec(
        service=Record(),
        permissions=OPEN,
        instance_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE,
            selector=note_by_pk,
            reads=Parameters.of(Parameter("tenant", "string")),
        ),
    )
    with pytest.raises(ImproperlyConfigured, match=r"\['tenant'\], which a registered pool seed"):
        resolve_target(spec, principal=ada, arguments={}, pool_seeds=TENANT_SEEDS)


def test_a_validator_field_a_registered_seed_names_resolves_as_dispatch_runs_it(
    ada: Any,
) -> None:
    # The field is not among the target selector's parameters, which are all resolve_target checks.
    note = Note.objects.create(owner=ada, title="mine")
    seeds = DEFAULT_POOL_SEEDS.extend(title=lambda *, user: "seeded")
    spec = _update()
    target, _ = _found(
        resolve_target(spec, principal=ada, arguments={"pk": note.pk}, pool_seeds=seeds)
    )
    assert target == note
    dispatch(spec, principal=ada, arguments={"pk": note.pk, "title": "T"}, pool_seeds=seeds)
    received = cast(Record, spec.service).calls[0]
    assert received["data"] == {"title": "T"}
    assert received["title"] == "seeded"


def test_a_spec_declaring_no_permissions_is_refused_as_dispatch_refuses_it(ada: Any) -> None:
    spec = ServiceSpec(service=Record())
    with pytest.raises(ImproperlyConfigured, match="declares no permissions"):
        resolve_target(spec, principal=ada, arguments={})


def test_a_selector_spec_is_refused(ada: Any) -> None:
    spec: Any = SelectorSpec(kind=SelectorKind.LIST, selector=notes_of, permissions=OPEN)
    with pytest.raises(TypeError, match="resolve_target\\(\\) takes a ServiceSpec"):
        resolve_target(spec, principal=ada, arguments={})


def test_a_many_spec_is_refused_before_anything_runs(
    ada: Any, django_assert_num_queries: Any
) -> None:
    # Before the class-level check, which would refuse this principal.
    spec = ServiceSpec(service=Record(), permissions=[Refuse()], many=True, validator=Titled())
    with django_assert_num_queries(0), pytest.raises(ImproperlyConfigured) as refused:
        resolve_target(spec, principal=ada, arguments={"items": []})
    assert str(refused.value).startswith(
        "resolve_target() was handed a many spec that declares no collection_selector_spec"
    )


def test_a_many_spec_naming_its_set_resolves_it_and_dispatch_runs_on_it(ada: Any) -> None:
    mine = Note.objects.create(owner=ada, title="mine")
    check, service, validator = Scoped(), Record(), Titled()
    spec = ServiceSpec(
        service=service,
        permissions=[check],
        many=True,
        validator=validator,
        collection_selector_spec=SelectorSpec(kind=SelectorKind.LIST, selector=notes_of),
    )
    found = resolve_target(spec, principal=ada, arguments={"items": []})
    assert isinstance(found, ResolvedTarget)
    collection, grant = found
    assert list(collection) == [mine]
    assert check.scopes == [[mine]]
    dispatch(
        spec,
        principal=ada,
        arguments={"items": [{"title": "a"}]},
        target=collection,
        grant=grant,
    )
    # The grant says the set was checked, so the scope check is not asked again.
    assert check.scopes == [[mine]]
    assert service.calls[0]["collection"] is collection
    assert [context.target for _, context in validator.calls] == [collection]


class _RowForm(forms.Form):
    pk = forms.IntegerField()


def test_a_row_field_named_after_the_set_s_read_leaves_the_read_to_the_set(ada: Any) -> None:
    mine = Note.objects.create(owner=ada, title="mine")
    spec = ServiceSpec(
        service=Record(),
        permissions=OPEN,
        many=True,
        validator=FormValidator(_RowForm),
        input_data=lambda: {},
        collection_selector_spec=SelectorSpec(
            kind=SelectorKind.LIST, selector=lambda pk: Note.objects.filter(pk=pk), reads=PK
        ),
    )
    collection, _ = _found(resolve_target(spec, principal=ada, arguments={"pk": mine.pk}))
    assert list(collection) == [mine]
    # The row's pk, which the provider may fill, leaves the set's own read required.
    with pytest.raises(InvalidArguments) as refused:
        resolve_target(spec, principal=ada, arguments={})
    assert refused.value.detail == {"pk": ["This field is required."]}


# --- handed on to dispatch --------------------------------------------------------------


def test_its_grant_covers_the_spec_and_principal_and_says_the_target_was_checked(
    ada: Any,
) -> None:
    note = Note.objects.create(owner=ada, title="mine")
    spec = _update()
    _, grant = _found(resolve_target(spec, principal=ada, arguments={"pk": note.pk}))
    assert grant == Grant(spec, ada, target_checked=True)


def test_dispatch_handed_its_result_looks_up_nothing_and_checks_the_row_once(ada: Any) -> None:
    note = Note.objects.create(owner=ada, title="mine")
    selector = _Counting()
    check = Scoped()
    spec = _update(check, selector=selector)
    target, grant = _found(resolve_target(spec, principal=ada, arguments={"pk": note.pk}))
    result = dispatch(
        spec, principal=ada, arguments={"pk": note.pk, "title": "T"}, target=target, grant=grant
    )
    assert selector.calls == 1
    assert check.rows == [note]
    assert result.instance == note


def test_its_grant_handed_on_without_the_target_covers_no_other_row(ada: Any, bob: Any) -> None:
    # The grant says the checks ran on the row resolve_target found.
    mine = Note.objects.create(owner=ada, title="mine")
    theirs = Note.objects.create(owner=bob, title="theirs")
    check = Scoped()
    spec = _update(check)
    target, grant = _found(resolve_target(spec, principal=ada, arguments={"pk": mine.pk}))
    assert target == mine
    with pytest.raises(NotPermitted):
        dispatch(spec, principal=ada, arguments={"pk": theirs.pk, "title": "T"}, grant=grant)
    assert check.rows == [mine, theirs]
    assert spec.service.calls == []


# --- a declaration of another library's ----------------------------------------------------


def test_a_foreign_declaration_resolves_and_its_grant_carries_to_dispatch(ada: Any) -> None:
    # One compiled spec per object is what lets the grant, bound to the spec by identity.
    note = Note.objects.create(owner=ada, title="mine")
    check = OwnerOnly()
    source = Foreign(_update(check))
    target, grant = _found(resolve_target(source, principal=ada, arguments={"pk": note.pk}))
    assert target == note
    result = dispatch(
        source, principal=ada, arguments={"pk": note.pk, "title": "T"}, grant=grant, target=target
    )
    assert result.instance == note
    assert check.rows == [note]
    assert source.compiles == [1]


def test_a_foreign_selector_declaration_is_refused_as_a_selector_spec_is(ada: Any) -> None:
    source = Foreign(SelectorSpec(kind=SelectorKind.LIST, selector=notes_of, permissions=OPEN))
    with pytest.raises(TypeError, match="takes a ServiceSpec; got SelectorSpec"):
        resolve_target(source, principal=ada, arguments={})


def test_a_check_declaring_arguments_is_handed_the_target_s_reads(ada: Any) -> None:
    note = Note.objects.create(owner=ada, title="mine")
    arguing = Arguing()
    resolve_target(_update(arguing), principal=ada, arguments={"pk": note.pk})
    assert arguing.questions() == [
        ("has_permission", {"pk": note.pk}),
        ("has_object_permission", {"pk": note.pk}),
    ]


def test_a_collection_s_scope_check_is_handed_them_too(ada: Any) -> None:
    arguing = Arguing()
    resolve_target(_bulk(arguing), principal=ada, arguments={})
    assert arguing.questions() == [("has_permission", {}), ("has_scope_permission", {})]


# The call's context, as dispatch hands it: the same dict, never a copy.


@pytest.mark.parametrize(
    ("target", "questions"),
    [
        ("instance", ["has_permission", "has_object_permission"]),
        ("collection", ["has_permission", "has_scope_permission"]),
    ],
)
def test_its_checks_are_offered_the_call_context_passed_and_the_seeds_they_name(
    ada: Any, target: str, questions: list[str]
) -> None:
    """Dispatch's walk, with dispatch's keywords: the target's check is a check like any other."""
    note = Note.objects.create(owner=ada, title="mine")
    check = Offered()
    spec = ServiceSpec(
        service=Record(),
        permissions=[check],
        **(
            {
                "instance_selector_spec": SelectorSpec(
                    kind=SelectorKind.RETRIEVE, selector=note_by_pk, reads=PK
                )
            }
            if target == "instance"
            else {
                "collection_selector_spec": SelectorSpec(kind=SelectorKind.LIST, selector=notes_of)
            }
        ),
    )
    arguments = {"pk": note.pk} if target == "instance" else {}
    context: dict[str, Any] = {}
    resolve_target(
        spec, principal=ada, arguments=arguments, pool_seeds=TENANT_SEEDS, call_context=context
    )
    assert [question for question, _, _ in check.asked] == questions
    assert all(handed is context for _, handed, _ in check.asked)
    assert [tenant for _, _, tenant in check.asked] == ["tenant-of-ada", "tenant-of-ada"]


def test_a_call_handed_none_gets_a_fresh_dict_its_checks_and_its_lookup_share(ada: Any) -> None:
    note = Note.objects.create(owner=ada, title="mine")
    check = Offered()
    looked_up: list[Any] = []

    def by_pk(*, pk: int, call_context: Any) -> Any:
        looked_up.append(call_context)
        return Note.objects.filter(pk=pk)

    spec = ServiceSpec(
        service=Record(),
        permissions=[check],
        instance_selector_spec=SelectorSpec(kind=SelectorKind.RETRIEVE, selector=by_pk, reads=PK),
    )
    resolve_target(spec, principal=ada, arguments={"pk": note.pk}, pool_seeds=TENANT_SEEDS)
    resolve_target(spec, principal=ada, arguments={"pk": note.pk}, pool_seeds=TENANT_SEEDS)
    first, second = looked_up
    assert first == {}
    assert first is not second
    assert [handed for _, handed, _ in check.asked[:2]] == [first, first]
    assert all(handed is first for _, handed, _ in check.asked[:2])
    assert [tenant for _, _, tenant in check.asked[:2]] == ["tenant-of-ada", "tenant-of-ada"]


def test_the_lookup_naming_it_is_handed_the_very_dict_passed(ada: Any) -> None:
    note = Note.objects.create(owner=ada, title="mine")
    looked_up: list[Any] = []

    def by_pk(*, pk: int, call_context: Any) -> Any:
        looked_up.append(call_context)
        return Note.objects.filter(pk=pk)

    spec = ServiceSpec(
        service=Record(),
        permissions=OPEN,
        instance_selector_spec=SelectorSpec(kind=SelectorKind.RETRIEVE, selector=by_pk, reads=PK),
    )
    context: dict[str, Any] = {}
    resolve_target(spec, principal=ada, arguments={"pk": note.pk}, call_context=context)
    assert len(looked_up) == 1
    assert looked_up[0] is context


def _resolved(spec: ServiceSpec, principal: Any, arguments: dict[str, Any]) -> Any:
    return resolve_target(spec, principal=principal, arguments=arguments)


@pytest.mark.parametrize(
    "route",
    [dispatch, async_to_sync(adispatch), _resolved],
    ids=["sync", "async", "resolve_target"],
)
@pytest.mark.parametrize("kind", ["instance", "collection"])
def test_a_target_selector_is_handed_no_shapes_on_any_route(
    kind: str, route: Callable[..., Any], ada: Any
) -> None:
    """The lookup is the same call on every route, so it reads the same shapes: none."""
    note = Note.objects.create(owner=ada, title="mine")
    looked_up: list[Any] = []

    def by_pk(*, pk: int, shapes: Any) -> Any:
        looked_up.append(shapes)
        return Note.objects.filter(pk=pk)

    def mine(*, user: Any, shapes: Any) -> Any:
        looked_up.append(shapes)
        return Note.objects.filter(owner=user)

    served: list[Any] = []

    def service(*, shapes: Any, **pool: Any) -> None:
        served.append(shapes)

    selecting: dict[str, Any] = (
        {
            "instance_selector_spec": SelectorSpec(
                kind=SelectorKind.RETRIEVE, selector=by_pk, reads=PK
            )
        }
        if kind == "instance"
        else {"collection_selector_spec": SelectorSpec(kind=SelectorKind.LIST, selector=mine)}
    )
    spec = ServiceSpec(
        service=service,
        permissions=OPEN,
        shapes=Parameters.of(Parameter("query", "string")),
        **selecting,
    )
    arguments = {"query": "title", **({"pk": note.pk} if kind == "instance" else {})}
    route(spec, principal=ada, arguments=arguments)
    assert [dict(shapes) for shapes in looked_up] == [{}]
    if route is not _resolved:
        assert [dict(shapes) for shapes in served] == [{"query": "title"}]


@pytest.mark.parametrize("passed", [True, False], ids=["passed", "none"])
def test_resolve_target_hands_every_ask_its_dict(ada: Any, passed: bool) -> None:
    """``open_call`` asks the Validator's ``parameters`` with the lookup's dict."""
    note = Note.objects.create(owner=ada, title="Row")
    looked_up: list[Any] = []

    def by_pk(*, pk: int, call_context: dict[str, Any]) -> Any:
        looked_up.append(call_context)
        return Note.objects.filter(pk=pk)

    validator = AskedWith()
    spec = ServiceSpec(
        service=Record(),
        permissions=OPEN,
        validator=validator,
        instance_selector_spec=SelectorSpec(kind=SelectorKind.RETRIEVE, selector=by_pk, reads=PK),
    )
    validator.asked.clear()
    passed_context: dict[str, Any] = {}
    resolve_target(
        spec,
        principal=ada,
        arguments={"pk": note.pk},
        pool_seeds=TENANT_SEEDS,
        call_context=passed_context if passed else None,
    )
    context = looked_up[0]
    assert context is passed_context if passed else isinstance(context, dict)
    assert validator.asked
    assert [asked for asked in validator.asked if asked is not context] == []


class TestCarriedSeeds:
    """``seeds=`` a ``CallSeeds``: its values stand in for resolving, for the call it covers."""

    def test_a_carrier_s_seeds_are_taken_and_resolved_nowhere_else(self, ada: Any) -> None:
        note = Note.objects.create(title="n", owner=ada)
        tenancy = Tenancy()
        spec, context = tenancy.spec(), {}
        carrier = resolve_seeds(
            spec, principal=ada, pool_seeds=tenancy.pool_seeds, call_context=context
        )
        grant = authorize(
            spec, ada, seeds=carrier, pool_seeds=tenancy.pool_seeds, call_context=context
        )
        found = resolve_target(
            spec,
            principal=ada,
            arguments={"pk": note.pk},
            grant=grant,
            pool_seeds=tenancy.pool_seeds,
            call_context=context,
            seeds=carrier,
        )
        assert isinstance(found, ResolvedTarget)
        assert found[0] == note
        assert [stage for stage, _ in tenancy.seen] == [
            "has_permission",
            "instance_selector",
            "has_object_permission",
        ]
        assert tenancy.one_value()
        assert found.seeds.values["tenant"] is tenancy.resolved[0]

    def test_a_carrier_needs_no_grant(self, ada: Any) -> None:
        """One from ``resolve_seeds`` has none: the class-level check is asked on its values."""
        note = Note.objects.create(title="n", owner=ada)
        tenancy = Tenancy()
        spec, context = tenancy.spec(), {}
        carrier = resolve_seeds(
            spec, principal=ada, pool_seeds=tenancy.pool_seeds, call_context=context
        )
        resolve_target(
            spec,
            principal=ada,
            arguments={"pk": note.pk},
            pool_seeds=tenancy.pool_seeds,
            call_context=context,
            seeds=carrier,
        )
        assert [stage for stage, _ in tenancy.seen][0] == "has_permission"
        assert tenancy.one_value()

    @pytest.mark.parametrize("other", ["spec", "principal", "call_context", "registry"])
    def test_a_carrier_for_another_call_is_refused_before_any_resolver_or_check(
        self, ada: Any, bob: Any, other: str
    ) -> None:
        note = Note.objects.create(title="n", owner=ada)
        tenancy = Tenancy()
        spec, context = tenancy.spec(), {}
        carrier = resolve_seeds(
            spec, principal=ada, pool_seeds=tenancy.pool_seeds, call_context=context
        )
        asked: dict[str, Any] = {
            "principal": ada,
            "call_context": context,
            "pool_seeds": tenancy.pool_seeds,
        }
        if other == "spec":
            spec = tenancy.spec()
        elif other == "principal":
            asked["principal"] = bob
        elif other == "call_context":
            asked["call_context"] = {}
        else:
            asked["pool_seeds"] = Tenancy().pool_seeds
        with pytest.raises(NotPermitted) as refused:
            resolve_target(spec, arguments={"pk": note.pk}, seeds=carrier, **asked)
        assert str(refused.value) == "The seeds do not cover this spec, principal and call context."
        assert len(tenancy.resolved) == 1
        assert tenancy.seen == []

    def test_a_plain_mapping_as_seeds_is_a_type_error(self, ada: Any) -> None:
        note = Note.objects.create(title="n", owner=ada)
        tenancy = Tenancy()
        # Without the refusal at entry this fails on the mapping, not on its message.
        with pytest.raises((TypeError, AttributeError)) as refused:
            resolve_target(
                tenancy.spec(),
                principal=ada,
                arguments={"pk": note.pk},
                pool_seeds=tenancy.pool_seeds,
                seeds=cast(Any, {"tenant": "acme"}),
            )
        assert str(refused.value) == (
            "resolve_target() takes as seeds= the CallSeeds that resolve_seeds() or "
            "check_call() hands back; got dict."
        )
        assert tenancy.resolved == []
        assert tenancy.seen == []


def test_a_target_resolved_ahead_hands_its_built_context_to_the_call(ada: Any) -> None:
    note = Note.objects.create(owner=ada, title="First")
    asked: list[Any] = []

    def build(*, arguments: Any) -> dict[str, Any]:
        asked.append(dict(arguments))
        return {"view": a_view(**arguments)}

    def scope(*, view: Any) -> dict[str, Any]:
        return {"row": view.kwargs["id"]}

    def found(*, row: int) -> Any:
        return Note.objects.filter(pk=row)

    def run(*, instance: Any, view: Any) -> Any:
        return instance.pk, view.kwargs

    check, context = Viewing(), {"transport": "t"}
    spec = ServiceSpec(
        service=run,
        permissions=(check,),
        instance_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE, selector=found, kwargs=scope
        ),
        context_arguments=building(build),
    )
    call = {"principal": ada, "arguments": {"group": 7, "id": note.pk}, "call_context": context}
    ahead = resolve_target(spec, **call)
    assert isinstance(ahead, ResolvedTarget)
    target, grant = ahead
    assert target == note
    result = dispatch(spec, **call, target=target, grant=grant, seeds=ahead.seeds)
    assert result.value == (note.pk, {"group": 7, "id": note.pk})
    assert len(asked) == 1
    assert context == {"transport": "t"}
    assert [question for question, _, _ in check.asked] == [
        "has_permission",
        "has_object_permission",
    ]

    checked = check_call(spec, **call)
    assert resolve_target(spec, **call, seeds=checked.seeds).seeds.context_arguments == {
        "group": 7,
        "id": note.pk,
    }
    assert len(asked) == 2


def test_resolve_target_names_a_missing_context_argument_first(ada: Any) -> None:
    check = Viewing()
    spec = ServiceSpec(service=print, permissions=(check,), context_arguments=building())
    with pytest.raises(InvalidArguments) as refused:
        resolve_target(spec, principal=ada, arguments={"group": 7, "title": "another seat's"})
    assert refused.value.detail == {"id": REQUIRED}
    assert check.asked == []
    created = resolve_target(spec, principal=ada, arguments=CONTEXT_ARGUMENTS)
    assert isinstance(created, ResolvedTarget)
    assert check.asked[-1] == ("has_scope_permission", CONTEXT_ARGUMENTS, {})


def _fill_title() -> dict[str, Any]:
    return {"title": "the server's"}


def test_a_collection_s_read_named_like_a_row_s_field_is_the_caller_s(ada: Any) -> None:
    """An untyped ``input_data`` may fill each row's ``title``, so only a row's is relaxed."""

    asked: list[str] = []

    def titled(*, title: str) -> Any:
        asked.append(title)
        return Note.objects.filter(title=title)

    spec = ServiceSpec(
        service=Record(),
        permissions=OPEN,
        many=True,
        validator=Titled(),
        input_data=_fill_title,
        collection_selector_spec=SelectorSpec(
            kind=SelectorKind.LIST,
            selector=titled,
            reads=Parameters.of(Parameter("title", "string", required=True)),
        ),
    )
    ahead = resolve_target(spec, principal=ada, arguments={"title": "asked"})
    assert isinstance(ahead, ResolvedTarget)
    assert asked == ["asked"]
    with pytest.raises(InvalidArguments) as refused:
        resolve_target(replace(spec, permissions=(Refuse(),)), principal=ada, arguments={})
    assert refused.value.detail == {"title": REQUIRED}

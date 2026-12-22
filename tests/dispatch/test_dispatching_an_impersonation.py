from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from types import SimpleNamespace
from typing import Any

import pytest
from asgiref.sync import async_to_sync
from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from django_filters import CharFilter, FilterSet

from django_service_specs.adapters.forms.form_keywords import form_keywords
from django_service_specs.adapters.forms.form_validator import FormValidator
from django_service_specs.affordances.unmet_operation_affordance import (
    unmet_operation_affordance,
)
from django_service_specs.authorization.acting_for import ActingFor
from django_service_specs.authorization.all_of import AllOf
from django_service_specs.authorization.not_permitted import NotPermitted
from django_service_specs.authorization.permission_check import PermissionCheck
from django_service_specs.authorization.permission_check_denied import PermissionCheckDenied
from django_service_specs.authorization.principal_unavailable import PrincipalUnavailable
from django_service_specs.authorization.unrestricted import Unrestricted
from django_service_specs.dispatch.adispatch import adispatch
from django_service_specs.dispatch.authorize import authorize
from django_service_specs.dispatch.authorize_scope import authorize_scope
from django_service_specs.dispatch.authorize_target import authorize_target
from django_service_specs.dispatch.authorize_without_arguments import authorize_without_arguments
from django_service_specs.dispatch.bind_arguments import bind_arguments
from django_service_specs.dispatch.check_call import check_call
from django_service_specs.dispatch.check_seeds import check_seeds
from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.dispatch.grant import Grant
from django_service_specs.dispatch.resolve_seeds import resolve_seeds
from django_service_specs.dispatch.resolve_target import resolve_target
from django_service_specs.dispatch.resolved_target import ResolvedTarget
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.pool.base_pool import base_pool
from django_service_specs.pool.pool_seeds import DEFAULT_POOL_SEEDS
from django_service_specs.pool.reserved_pool_seeds import RESERVED_POOL_SEEDS
from django_service_specs.specs.context_arguments import ContextArguments
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.affordance import Affordance
from django_service_specs.types.impersonating import Impersonating
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.impersonation import POLICY
from tests.dispatch.utils import PK, Titled, make_user, notes_of
from tests.dispatch_app.models import Note

ROW = SimpleNamespace(pk=3)
ROWS = [ROW]
NAMED = "tests.dispatch.impersonation.POLICY"
SETTING = "SERVICE_SPECS_IMPERSONATION_POLICY"

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _policy() -> Iterator[None]:
    """A policy that allows, asked of no one yet."""
    POLICY.answer = True
    POLICY.asked.clear()
    with override_settings(**{SETTING: NAMED}):
        yield
    POLICY.answer = True


def person(name: str, *, is_active: bool = True) -> Any:
    return SimpleNamespace(name=name, is_authenticated=True, is_active=is_active)


def staff_as_ada() -> Impersonating:
    return Impersonating(person("staff"), person("ada"))


class Ledger(PermissionCheck):
    """Records who each question was asked about and what it was handed as ``impersonator``."""

    def __init__(self, *, refuses: Any = None) -> None:
        self.refuses = refuses
        self.asked: list[tuple[str, Any, Any]] = []

    def _answer(self, question: str, principal: Any, impersonator: Any) -> bool:
        self.asked.append((question, principal, impersonator))
        return principal is not self.refuses

    def has_permission(self, principal: Any, spec: Any, *, impersonator: Any = "unset") -> bool:
        return self._answer("class", principal, impersonator)

    def has_object_permission(
        self, principal: Any, spec: Any, target: Any, *, impersonator: Any = "unset"
    ) -> bool:
        return self._answer("target", principal, impersonator)

    def has_scope_permission(
        self, principal: Any, spec: Any, scope: Any, *, impersonator: Any = "unset"
    ) -> bool:
        return self._answer("scope", principal, impersonator)


Build = Callable[..., Any]


def _row_service(check: PermissionCheck, ran: list[Any], **declared: Any) -> ServiceSpec:
    return ServiceSpec(
        service=lambda *, user, impersonator, instance: ran.append((user, impersonator)),
        permissions=[check],
        instance_selector_spec=SelectorSpec(kind=SelectorKind.RETRIEVE, selector=lambda: ROW),
        **declared,
    )


def _async_service(check: PermissionCheck, ran: list[Any], **declared: Any) -> ServiceSpec:
    async def service(*, user: Any, impersonator: Any) -> None:
        ran.append((user, impersonator))

    return ServiceSpec(service=service, atomic=False, permissions=[check], **declared)


def _create(check: PermissionCheck, ran: list[Any], **declared: Any) -> ServiceSpec:
    return ServiceSpec(
        service=lambda *, user, impersonator: ran.append((user, impersonator)),
        permissions=[check],
        **declared,
    )


def _row(check: PermissionCheck, ran: list[Any], **declared: Any) -> SelectorSpec:
    def selector(*, user: Any, impersonator: Any) -> Any:
        ran.append((user, impersonator))
        return ROW

    return SelectorSpec(
        kind=SelectorKind.RETRIEVE, selector=selector, permissions=[check], **declared
    )


def _async_list(check: PermissionCheck, ran: list[Any], **declared: Any) -> SelectorSpec:
    async def selector(*, user: Any, impersonator: Any) -> Any:
        ran.append((user, impersonator))
        return ROWS

    return SelectorSpec(kind=SelectorKind.LIST, selector=selector, permissions=[check], **declared)


SYNC: Callable[..., Any] = dispatch
ASYNC: Callable[..., Any] = async_to_sync(adispatch)
BOTH = pytest.mark.parametrize("run", [SYNC, ASYNC], ids=["sync", "async"])

# Every route a call takes, with the question asked once its row, set or nothing is known.
ROUTES = pytest.mark.parametrize(
    ("run", "build", "stage"),
    [
        pytest.param(run, build, stage, id=f"{entry}-{build.__name__.strip('_')}")
        for entry, run, build, stage in (
            ("sync", SYNC, _row_service, "target"),
            ("sync", SYNC, _create, "scope"),
            ("sync", SYNC, _row, "target"),
            ("async", ASYNC, _row_service, "target"),
            ("async", ASYNC, _async_service, "scope"),
            ("async", ASYNC, _row, "target"),
            ("async", ASYNC, _async_list, "scope"),
        )
    ],
)


class _Form(forms.Form):
    title = forms.CharField()

    def __init__(self, *args: Any, seen: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)


def _with_form(check: PermissionCheck, ran: list[Any], **declared: Any) -> ServiceSpec:
    def form_kwargs(*, user: Any, impersonator: Any) -> dict[str, Any]:
        ran.append((user, impersonator))
        return {"seen": user}

    return ServiceSpec(
        service=lambda **_: None,
        permissions=[check],
        validator=FormValidator(_Form, form_kwargs=form_kwargs),
        **declared,
    )


# Every function a transport runs ahead of dispatch, each asked the way that skips the most.
PRELUDES = pytest.mark.parametrize(
    ("ask", "build"),
    [
        pytest.param(authorize, _create, id="authorize"),
        pytest.param(
            lambda spec, who: authorize(spec, who, grant=Grant(spec, who)),
            _create,
            id="authorize-granted",
        ),
        pytest.param(authorize, _row, id="authorize-selector"),
        pytest.param(
            lambda spec, who: authorize_target(
                spec, who, ROW, grant=Grant(spec, who, target_checked=True)
            ),
            _row_service,
            id="authorize_target",
        ),
        pytest.param(
            lambda spec, who: authorize_scope(
                spec, who, None, grant=Grant(spec, who, target_checked=True)
            ),
            _create,
            id="authorize_scope",
        ),
        pytest.param(
            lambda spec, who: authorize_without_arguments(spec, who, grant=Grant(spec, who)),
            _create,
            id="authorize_without_arguments",
        ),
        pytest.param(
            lambda spec, who: check_call(spec, principal=who, arguments={}, grant=Grant(spec, who)),
            _create,
            id="check_call",
        ),
        pytest.param(
            lambda spec, who: resolve_target(
                spec, principal=who, arguments={}, grant=Grant(spec, who)
            ),
            _row_service,
            id="resolve_target",
        ),
        pytest.param(
            lambda spec, who: resolve_seeds(spec, principal=who), _create, id="resolve_seeds"
        ),
        pytest.param(
            lambda spec, who: bind_arguments(spec, {}, principal=who), _create, id="bind_arguments"
        ),
        pytest.param(
            lambda spec, who: bind_arguments(spec, {}, principal=who),
            _row,
            id="bind_arguments-selector",
        ),
        pytest.param(form_keywords, _with_form, id="form_keywords"),
    ],
)


# --- who may: the policy --------------------------------------------------------------------------


@pytest.mark.parametrize("answer", ["unset", False, None])
@ROUTES
def test_an_impersonation_no_policy_allows_is_refused_before_a_check(
    run: Callable[..., Any], build: Build, stage: str, answer: Any
) -> None:
    check, ran, call = Ledger(), [], staff_as_ada()
    spec = build(check, ran)
    POLICY.answer = answer
    named = None if answer == "unset" else NAMED

    with override_settings(**{SETTING: named}), pytest.raises(NotPermitted) as refused:
        run(spec, principal=call, arguments={}, grant=Grant(spec, call))

    assert type(refused.value) is NotPermitted
    assert (check.asked, ran) == ([], [])


@pytest.mark.parametrize("answer", ["unset", False])
@PRELUDES
def test_a_prelude_refuses_an_impersonation_no_policy_allows(
    ask: Callable[[Any, Any], Any], build: Build, answer: Any
) -> None:
    check, ran = Ledger(), []
    POLICY.answer = answer
    named = None if answer == "unset" else NAMED

    with override_settings(**{SETTING: named}), pytest.raises(NotPermitted) as refused:
        ask(build(check, ran), staff_as_ada())

    assert type(refused.value) is NotPermitted
    assert (check.asked, ran) == ([], [])


@PRELUDES
def test_a_prelude_asks_the_policy_once_and_goes_on(
    ask: Callable[[Any, Any], Any], build: Build
) -> None:
    call = staff_as_ada()

    ask(build(Ledger(), []), call)

    assert POLICY.asked == [(call.actor, call.subject)]


@ROUTES
def test_the_policy_is_asked_once_on_every_call_even_granted(
    run: Callable[..., Any], build: Build, stage: str
) -> None:
    call = staff_as_ada()
    spec = build(Ledger(), [])
    grant = authorize(spec, call)
    POLICY.asked.clear()

    run(spec, principal=call, arguments={}, grant=grant)
    run(spec, principal=call, arguments={}, grant=grant)

    assert POLICY.asked == [(call.actor, call.subject)] * 2
    POLICY.answer = False
    with pytest.raises(NotPermitted):
        run(spec, principal=call, arguments={}, grant=grant)


@BOTH
def test_a_policy_answering_with_an_awaitable_fails_closed(run: Callable[..., Any]) -> None:
    async def later() -> bool:
        return True

    ran: list[Any] = []
    POLICY.answer = later

    with pytest.raises(ImproperlyConfigured, match="awaitable"):
        run(_create(Ledger(), ran), principal=staff_as_ada(), arguments={})
    assert ran == []


@ROUTES
def test_a_policy_may_query_on_every_route(
    run: Callable[..., Any], build: Build, stage: str
) -> None:
    make_user("ada")
    ran: list[Any] = []
    spec = build(Ledger(), ran)

    POLICY.answer = lambda: get_user_model().objects.filter(username="ada").exists()
    run(spec, principal=staff_as_ada(), arguments={})
    assert len(ran) == 1

    POLICY.answer = lambda: get_user_model().objects.filter(username="nobody").exists()
    with pytest.raises(NotPermitted):
        run(spec, principal=staff_as_ada(), arguments={})
    assert len(ran) == 1


@pytest.mark.parametrize(
    "principal", [person("ada"), ActingFor((person("agent"), person("ada")))], ids=["one", "chain"]
)
@BOTH
def test_no_other_principal_asks_the_policy(run: Callable[..., Any], principal: Any) -> None:
    check, ran = Ledger(), []

    run(_create(check, ran, allow_impersonation=False), principal=principal, arguments={})

    assert POLICY.asked == []
    assert ran == [(principal, None)]
    assert {impersonator for _, _, impersonator in check.asked} == {None}


# --- the order: deactivation, the policy, the spec, the checks ------------------------------------


@pytest.mark.parametrize("side", ["actor", "subject"])
@ROUTES
def test_either_person_deactivated_refuses_before_the_policy(
    run: Callable[..., Any], build: Build, stage: str, side: str
) -> None:
    sides = {"actor": person("staff"), "subject": person("ada")}
    sides[side].is_active = False
    check, ran = Ledger(), []

    with pytest.raises(PrincipalUnavailable):
        run(build(check, ran), principal=Impersonating(**sides), arguments={})

    assert (POLICY.asked, check.asked, ran) == ([], [], [])


@pytest.mark.parametrize("side", ["actor", "subject"])
@PRELUDES
def test_a_prelude_refuses_either_person_deactivated_before_the_policy(
    ask: Callable[[Any, Any], Any], build: Build, side: str
) -> None:
    sides = {"actor": person("staff"), "subject": person("ada")}
    sides[side].is_active = False

    with pytest.raises(PrincipalUnavailable):
        ask(build(Ledger(), []), Impersonating(**sides))

    assert POLICY.asked == []


@ROUTES
def test_a_spec_that_opts_out_refuses_what_the_policy_allows(
    run: Callable[..., Any], build: Build, stage: str
) -> None:
    check, ran, call = Ledger(), [], staff_as_ada()

    with pytest.raises(NotPermitted) as refused:
        run(build(check, ran, allow_impersonation=False), principal=call, arguments={})

    assert type(refused.value) is NotPermitted
    assert POLICY.asked == [(call.actor, call.subject)]
    assert (check.asked, ran) == ([], [])
    run(build(check, ran, allow_impersonation=False), principal=call.subject, arguments={})
    assert ran == [(call.subject, None)]


@PRELUDES
def test_a_prelude_refuses_for_a_spec_that_opts_out(
    ask: Callable[[Any, Any], Any], build: Build
) -> None:
    ran: list[Any] = []

    with pytest.raises(NotPermitted):
        ask(build(Ledger(), ran, allow_impersonation=False), staff_as_ada())

    assert len(POLICY.asked) == 1
    assert ran == []


@BOTH
def test_the_refusal_comes_before_the_arguments_are_checked(run: Callable[..., Any]) -> None:
    spec = _create(Ledger(), [], reads=PK, allow_impersonation=False)

    with pytest.raises(NotPermitted):
        run(spec, principal=staff_as_ada(), arguments={})
    with pytest.raises(InvalidArguments):
        run(spec, principal=person("ada"), arguments={})


# --- the subject is the principal -----------------------------------------------------------------


@ROUTES
def test_the_checks_and_the_run_see_the_subject_and_the_actor_by_name(
    run: Callable[..., Any], build: Build, stage: str
) -> None:
    check, ran, call = Ledger(), [], staff_as_ada()

    result = run(build(check, ran), principal=call, arguments={})

    assert check.asked == [("class", call.subject, call.actor), (stage, call.subject, call.actor)]
    assert ran == [(call.subject, call.actor)]
    assert result.context.principal is call.subject
    assert result.context.ambient["user"] is call.subject
    assert result.context.ambient["impersonator"] is call.actor


@ROUTES
def test_the_subject_s_own_refusal_refuses_and_the_actor_s_does_not(
    run: Callable[..., Any], build: Build, stage: str
) -> None:
    call, ran = staff_as_ada(), []

    with pytest.raises(PermissionCheckDenied) as denied:
        run(build(Ledger(refuses=call.subject), ran), principal=call, arguments={})
    assert denied.value.principal is call.subject
    assert ran == []

    run(build(Ledger(refuses=call.actor), ran), principal=call, arguments={})
    assert len(ran) == 1


@BOTH
def test_a_spec_written_for_one_user_runs_unchanged(run: Callable[..., Any]) -> None:
    class Own(PermissionCheck):
        def has_permission(self, principal: Any, spec: Any) -> bool:
            return principal.username == "ada"

        def has_object_permission(self, principal: Any, spec: Any, target: Any) -> bool:
            return target.owner_id == principal.pk

    def rename(*, user: Any, instance: Note, title: str) -> Note:
        instance.title = f"{title} by {user.username}"
        instance.save()
        return instance

    staff, ada = make_user("staff"), make_user("ada")
    note = Note.objects.create(title="old", owner=ada)
    Note.objects.create(title="staff's", owner=staff)
    call = Impersonating(staff, ada)

    listed = run(
        SelectorSpec(kind=SelectorKind.LIST, selector=notes_of, permissions=[Own()]),
        principal=call,
        arguments={},
    )
    renamed = run(
        ServiceSpec(
            service=rename,
            reads=Parameters.of(Parameter("title", "string", required=True)),
            permissions=[Own()],
            instance_selector_spec=SelectorSpec(
                kind=SelectorKind.RETRIEVE,
                selector=lambda *, user, pk: Note.objects.filter(owner=user, pk=pk),
                reads=PK,
            ),
        ),
        principal=call,
        arguments={"pk": note.pk, "title": "new"},
    )

    assert [row.pk for row in listed.value] == [note.pk]
    assert renamed.value.title == "new by ada"


@pytest.mark.parametrize("impersonated", [True, False])
@BOTH
def test_every_stage_naming_the_actor_is_handed_it_and_none_otherwise(
    run: Callable[..., Any], impersonated: bool
) -> None:
    call, seen = staff_as_ada(), {}

    def saw(name: str, returns: Any = None) -> Callable[..., Any]:
        def record(*, user: Any, impersonator: Any) -> Any:
            seen[name] = (user, impersonator)
            return returns

        return record

    validator = Titled()
    spec = ServiceSpec(
        service=saw("service", ROW),
        permissions=[Unrestricted()],
        validator=validator,
        kwargs=saw("kwargs provider", {}),
        input_data=saw("input_data provider", {}),
        preconditions=[saw("precondition")],
        affordances=[Affordance("open", "Closed.", saw("affordance", True))],
        context_arguments=ContextArguments(parameters=PK, build=saw("build", {})),
        progress_reporter=saw("progress_reporter"),
        instance_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE,
            selector=saw("target selector", ROW),
            kwargs=saw("target provider", {}),
        ),
        output_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE, selector=saw("output selector", ROW)
        ),
    )
    principal = call if impersonated else call.subject

    def service(*, user: Any, impersonator: Any, progress: Any) -> Any:
        progress(1)
        return saw("service", ROW)(user=user, impersonator=impersonator)

    result = run(
        spec.derive(service=service),
        principal=principal,
        arguments={"title": "x", "pk": 3},
        pool_seeds=DEFAULT_POOL_SEEDS.extend(tenant=saw("seed", "acme")),
    )

    assert set(seen) == {
        "service",
        "kwargs provider",
        "input_data provider",
        "precondition",
        "affordance",
        "build",
        "progress_reporter",
        "target selector",
        "target provider",
        "output selector",
        "seed",
    }
    expected = (call.subject, call.actor if impersonated else None)
    assert set(map(id, seen.values())) and all(pair == expected for pair in seen.values())
    context = validator.calls[0][1]
    assert context.principal is call.subject
    assert context.ambient["impersonator"] is expected[1]
    assert result.context.principal is call.subject


@BOTH
def test_a_filter_set_naming_the_actor_is_handed_it(run: Callable[..., Any]) -> None:
    seen: list[Any] = []

    class ByTitle(FilterSet):
        title = CharFilter()

        def __init__(self, *args: Any, user: Any, impersonator: Any, **kwargs: Any) -> None:
            seen.append((user, impersonator))
            super().__init__(*args, **kwargs)

    call = staff_as_ada()
    spec = SelectorSpec(
        kind=SelectorKind.LIST,
        selector=Note.objects.all,
        permissions=[Unrestricted()],
        filter_set=ByTitle,
    )

    for principal in (call, call.subject):
        list(run(spec, principal=principal, arguments={}).value)

    assert seen == [(call.subject, call.actor), (call.subject, None)]


def test_a_check_inside_a_combinator_is_handed_the_actor() -> None:
    check, call = Ledger(), staff_as_ada()

    authorize(_create(AllOf(check), []), call)

    assert check.asked == [("class", call.subject, call.actor)]


@pytest.mark.parametrize("impersonated", [True, False])
@pytest.mark.parametrize("seeds", [None, DEFAULT_POOL_SEEDS], ids=["no seeds", "seeds"])
def test_form_kwargs_naming_the_actor_is_handed_it_on_every_route(
    seeds: Any, impersonated: bool
) -> None:
    call, ran = staff_as_ada(), []
    principal = call if impersonated else call.subject
    spec = _with_form(Unrestricted(), ran)

    form_keywords(spec, principal, pool_seeds=seeds)
    bind_arguments(spec, {"title": "t"}, principal=principal, pool_seeds=seeds)
    dispatch(spec, principal=principal, arguments={"title": "t"})

    assert ran == [(call.subject, call.actor if impersonated else None)] * 3


def test_a_check_reading_only_the_actor_does_not_wait_for_a_built_context() -> None:
    check, call = Ledger(), staff_as_ada()
    context_arguments = ContextArguments(parameters=PK, build=lambda: {})

    authorize(_create(check, [], context_arguments=context_arguments), call)

    assert check.asked == [("class", call.subject, call.actor)]


def test_a_condition_reading_only_the_actor_is_answered_at_listing_beside_context_arguments() -> (
    None
):
    closed = Affordance(
        "own", "Not while impersonated.", lambda *, impersonator: impersonator is None
    )
    spec = _create(
        Unrestricted(),
        [],
        context_arguments=ContextArguments(parameters=PK, build=lambda: {}),
        affordances=[closed],
    )
    call, reserved = staff_as_ada(), {"reserved": RESERVED_POOL_SEEDS}

    assert unmet_operation_affordance(spec, base_pool(user=call), **reserved) is closed
    assert unmet_operation_affordance(spec, base_pool(user=call.subject), **reserved) is None


# --- the actor is never the caller's to set -------------------------------------------------------


@BOTH
def test_a_caller_cannot_send_the_actor(run: Callable[..., Any]) -> None:
    ran: list[Any] = []
    spec = _create(Unrestricted(), ran)

    with pytest.raises(InvalidArguments):
        run(spec, principal=person("ada"), arguments={"impersonator": "staff"})
    assert ran == []


@pytest.mark.parametrize("field", ["reads", "shapes"])
def test_a_parameter_of_its_name_is_refused(field: str) -> None:
    declared = {field: Parameters.of(Parameter("impersonator", "string"))}

    with pytest.raises(ImproperlyConfigured, match="impersonator"):
        SelectorSpec(kind=SelectorKind.LIST, selector=lambda: [], **declared)


def test_a_filter_or_a_validator_field_of_its_name_is_refused() -> None:
    class Sent(FilterSet):
        impersonator = CharFilter()

    class Fielded(Titled):
        def parameters(self) -> Parameters:
            return Parameters.of(Parameter("impersonator", "string"))

    with pytest.raises(ImproperlyConfigured, match="impersonator"):
        SelectorSpec(kind=SelectorKind.LIST, selector=Note.objects.all, filter_set=Sent)
    with pytest.raises(ImproperlyConfigured, match="impersonator"):
        dispatch(
            _create(Unrestricted(), [], validator=Fielded()),
            principal=person("ada"),
            arguments={"impersonator": "staff"},
        )


def test_a_seed_a_context_argument_or_an_overlay_of_its_name_is_refused() -> None:
    parameters = Parameters.of(Parameter("impersonator", "string"))

    with pytest.raises(ValueError, match="impersonator"):
        DEFAULT_POOL_SEEDS.extend(impersonator=lambda: "staff")
    with pytest.raises(ImproperlyConfigured, match="impersonator"):
        ContextArguments(parameters=parameters, build=lambda: {})
    with pytest.raises(ImproperlyConfigured, match="impersonator"):
        dispatch(
            _create(Unrestricted(), []),
            principal=person("ada"),
            arguments={},
            extra_kwargs={"impersonator": "staff"},
        )


def test_a_transport_s_own_seeds_cannot_name_the_actor_for_a_check() -> None:
    check, ada = Ledger(), person("ada")

    authorize(_create(check, []), ada, seeds={"impersonator": "staff"})

    assert check.asked == [("class", ada, None)]


@BOTH
def test_a_catch_all_is_never_handed_the_actor(run: Callable[..., Any]) -> None:
    handed: list[Mapping[str, Any]] = []

    run(
        ServiceSpec(service=lambda **pool: handed.append(pool), permissions=[Unrestricted()]),
        principal=staff_as_ada(),
        arguments={},
    )

    assert "user" in handed[0]
    assert "impersonator" not in handed[0]


def test_a_pool_built_for_one_splits_it_and_refuses_a_second_actor() -> None:
    call = staff_as_ada()

    pool = base_pool(user=call)

    assert (pool["user"], pool["impersonator"]) == (call.subject, call.actor)
    with pytest.raises(TypeError, match="'impersonator'"):
        base_pool(user=call.subject, impersonator=call.actor)


def test_a_callable_requiring_the_actor_is_filled_on_every_mount() -> None:
    check_seeds(_row_service(Unrestricted(), []))


# --- grants and carriers --------------------------------------------------------------------------


@BOTH
def test_a_grant_covers_exactly_the_impersonation_it_was_minted_for(
    run: Callable[..., Any],
) -> None:
    call = staff_as_ada()
    spec = _create(Unrestricted(), [])
    grant = authorize(spec, call)
    assert grant.principal is call

    run(spec, principal=call, arguments={}, grant=grant)
    for minted, principal in (
        (grant, call.subject),
        (grant, Impersonating(call.actor, call.subject)),
        (Grant(spec, call.subject), call),
        (Grant(spec, call.actor), call),
    ):
        with pytest.raises(NotPermitted, match="does not cover"):
            run(spec, principal=principal, arguments={}, grant=minted)


@pytest.mark.parametrize("target_checked", [True, False])
@pytest.mark.parametrize("ask", [authorize_target, authorize_scope])
def test_a_target_s_grant_for_the_subject_alone_does_not_cover_it(
    ask: Callable[..., Any], target_checked: bool
) -> None:
    check, call = Ledger(), staff_as_ada()
    spec = _create(check, [])

    with pytest.raises(NotPermitted, match="does not cover"):
        ask(spec, call, ROW, grant=Grant(spec, call.subject, target_checked=target_checked))
    assert check.asked == []


@pytest.mark.parametrize("ask", [authorize_target, authorize_scope])
def test_another_s_target_grant_is_matched_by_dispatch_alone_for_anyone_else(
    ask: Callable[..., Any],
) -> None:
    check, ada = Ledger(), person("ada")
    spec = _create(check, [])

    ask(spec, ada, ROW, grant=Grant(spec, person("bob"), target_checked=True))
    assert check.asked == []
    ask(spec, ada, ROW, grant=Grant(spec, person("bob")))
    assert [asked for _, asked, _ in check.asked] == [ada]


@BOTH
def test_a_carrier_covers_exactly_the_impersonation_it_was_minted_for(
    run: Callable[..., Any],
) -> None:
    call, context = staff_as_ada(), {}
    spec = _create(Unrestricted(), [])
    whole = check_call(spec, principal=call, arguments={}, call_context=context)
    alone = check_call(spec, principal=call.subject, arguments={}, call_context=context)

    run(
        spec,
        principal=call,
        arguments={},
        grant=whole[1],
        seeds=whole.seeds,
        call_context=context,
    )
    for carried, principal in ((alone, call), (whole, call.subject)):
        with pytest.raises(NotPermitted, match="seeds do not cover"):
            run(
                spec,
                principal=principal,
                arguments={},
                grant=Grant(spec, principal),
                seeds=carried.seeds,
                call_context=context,
            )


def test_a_resolved_target_runs_without_asking_the_checks_again() -> None:
    check, ran, call = Ledger(), [], staff_as_ada()
    spec, context = _row_service(check, ran), {}
    resolved = resolve_target(spec, principal=call, arguments={}, call_context=context)
    assert isinstance(resolved, ResolvedTarget)
    check.asked.clear()

    dispatch(
        spec,
        principal=call,
        arguments={},
        target=resolved[0],
        grant=resolved[1],
        seeds=resolved.seeds,
        call_context=context,
    )

    assert check.asked == []
    assert ran == [(call.subject, call.actor)]

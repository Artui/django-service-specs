from __future__ import annotations

from collections.abc import Callable, Mapping
from types import SimpleNamespace
from typing import Any

import pytest
from asgiref.sync import async_to_sync

from django_service_specs.authorization.acting_for import ActingFor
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
from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.dispatch.dispatch_result import DispatchResult
from django_service_specs.dispatch.grant import Grant
from django_service_specs.dispatch.resolve_seeds import resolve_seeds
from django_service_specs.dispatch.resolve_target import resolve_target
from django_service_specs.dispatch.resolved_target import ResolvedTarget
from django_service_specs.pool.pool_seeds import DEFAULT_POOL_SEEDS
from django_service_specs.specs.context_arguments import ContextArguments
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.affordance import Affordance
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.utils import PK, Titled, make_user, notes_of

ROW = SimpleNamespace(pk=3)
ROWS = [ROW]


def person(name: str, *, is_active: bool = True) -> Any:
    return SimpleNamespace(name=name, is_authenticated=True, is_active=is_active)


def chain_of_three() -> ActingFor:
    return ActingFor((person("triage"), person("billing"), person("ada")))


class Ledger(PermissionCheck):
    """Records who each question was asked about, and refuses one principal at one question."""

    def __init__(self, *, at: str = "", refuses: Any = None) -> None:
        self.at = at
        self.refuses = refuses
        self.asked: list[tuple[str, Any]] = []

    def _answer(self, question: str, principal: Any) -> bool:
        self.asked.append((question, principal))
        return not (question == self.at and principal is self.refuses)

    def has_permission(self, principal: Any, spec: Any) -> bool:
        return self._answer("class", principal)

    def has_object_permission(self, principal: Any, spec: Any, target: Any) -> bool:
        assert target is ROW
        return self._answer("target", principal)

    def has_scope_permission(self, principal: Any, spec: Any, scope: Any) -> bool:
        assert scope is None or scope is ROWS
        return self._answer("scope", principal)

    def about(self, question: str) -> list[Any]:
        """The principals ``question`` was asked about, in order."""
        return [principal for asked, principal in self.asked if asked == question]


Build = Callable[[PermissionCheck, list[Any]], Any]


def _row_service(check: PermissionCheck, ran: list[Any]) -> ServiceSpec:
    return ServiceSpec(
        service=lambda *, user, instance: ran.append(user),
        permissions=[check],
        instance_selector_spec=SelectorSpec(kind=SelectorKind.RETRIEVE, selector=lambda: ROW),
    )


def _async_row_service(check: PermissionCheck, ran: list[Any]) -> ServiceSpec:
    async def service(*, user: Any, instance: Any) -> None:
        ran.append(user)

    return ServiceSpec(
        service=service,
        atomic=False,
        permissions=[check],
        instance_selector_spec=SelectorSpec(kind=SelectorKind.RETRIEVE, selector=lambda: ROW),
    )


def _create(check: PermissionCheck, ran: list[Any]) -> ServiceSpec:
    return ServiceSpec(service=lambda *, user: ran.append(user), permissions=[check])


def _bulk(check: PermissionCheck, ran: list[Any]) -> ServiceSpec:
    return ServiceSpec(
        service=lambda *, user, collection: ran.append(user),
        permissions=[check],
        collection_selector_spec=SelectorSpec(kind=SelectorKind.LIST, selector=lambda: ROWS),
    )


def _row(check: PermissionCheck, ran: list[Any]) -> SelectorSpec:
    def selector(*, user: Any) -> Any:
        ran.append(user)
        return ROW

    return SelectorSpec(kind=SelectorKind.RETRIEVE, selector=selector, permissions=[check])


def _async_row(check: PermissionCheck, ran: list[Any]) -> SelectorSpec:
    async def selector(*, user: Any) -> Any:
        ran.append(user)
        return ROW

    return SelectorSpec(kind=SelectorKind.RETRIEVE, selector=selector, permissions=[check])


def _list(check: PermissionCheck, ran: list[Any]) -> SelectorSpec:
    def selector(*, user: Any) -> Any:
        ran.append(user)
        return ROWS

    return SelectorSpec(kind=SelectorKind.LIST, selector=selector, permissions=[check])


SYNC: Callable[..., DispatchResult] = dispatch
ASYNC: Callable[..., DispatchResult] = async_to_sync(adispatch)

# Every route a call takes, with the question asked once its row, set or nothing is known.
ROUTES = [
    pytest.param(run, build, stage, id=f"{entry}-{build.__name__.strip('_')}")
    for entry, run, build, stage in (
        ("sync", SYNC, _row_service, "target"),
        ("sync", SYNC, _create, "scope"),
        ("sync", SYNC, _bulk, "scope"),
        ("sync", SYNC, _row, "target"),
        ("sync", SYNC, _list, "scope"),
        ("async", ASYNC, _row_service, "target"),
        ("async", ASYNC, _async_row_service, "target"),
        ("async", ASYNC, _create, "scope"),
        ("async", ASYNC, _bulk, "scope"),
        ("async", ASYNC, _row, "target"),
        ("async", ASYNC, _async_row, "target"),
        ("async", ASYNC, _list, "scope"),
    )
]
BOTH = pytest.mark.parametrize("run", [SYNC, ASYNC], ids=["sync", "async"])

pytestmark = pytest.mark.django_db


# --- the checks, once per link --------------------------------------------------------------------


@pytest.mark.parametrize(("run", "build", "stage"), ROUTES)
def test_every_link_is_asked_in_order_and_the_run_gets_the_chain(
    run: Callable[..., DispatchResult], build: Build, stage: str
) -> None:
    check, ran, chain = Ledger(), [], chain_of_three()

    run(build(check, ran), principal=chain, arguments={})

    links = list(chain.chain)
    assert check.asked == [("class", link) for link in links] + [(stage, link) for link in links]
    assert len(ran) == 1
    assert ran[0] is chain


@pytest.mark.parametrize("position", [0, 1, 2], ids=["actor", "middle", "human"])
@pytest.mark.parametrize(("run", "build", "stage"), ROUTES)
def test_one_link_refused_at_class_level_refuses_the_call(
    run: Callable[..., DispatchResult], build: Build, stage: str, position: int
) -> None:
    chain, ran = chain_of_three(), []
    check = Ledger(at="class", refuses=chain.chain[position])

    with pytest.raises(PermissionCheckDenied) as denied:
        run(build(check, ran), principal=chain, arguments={})

    assert denied.value.stage == "caller"
    assert denied.value.principal is chain.chain[position]
    assert check.asked == [("class", link) for link in chain.chain[: position + 1]]
    assert ran == []


@pytest.mark.parametrize("position", [0, 1, 2], ids=["actor", "middle", "human"])
@pytest.mark.parametrize(("run", "build", "stage"), ROUTES)
def test_one_link_refused_at_target_level_refuses_the_call(
    run: Callable[..., DispatchResult], build: Build, stage: str, position: int
) -> None:
    chain, ran = chain_of_three(), []
    check = Ledger(at=stage, refuses=chain.chain[position])
    spec = build(check, ran)

    with pytest.raises(PermissionCheckDenied) as denied:
        run(spec, principal=chain, arguments={})

    assert denied.value.stage == stage
    assert denied.value.principal is chain.chain[position]
    assert check.about("class") == list(chain.chain)
    assert check.about(stage) == list(chain.chain[: position + 1])
    # A selector is its own run, so it has read by the time its row is checked.
    assert len(ran) == (1 if isinstance(spec, SelectorSpec) else 0)


@BOTH
def test_every_check_is_asked_of_every_link(run: Callable[..., DispatchResult]) -> None:
    chain = chain_of_three()
    first, second = Ledger(), Ledger(at="class", refuses=chain.chain[-1])
    spec = ServiceSpec(service=lambda: None, permissions=[first, second])

    with pytest.raises(PermissionCheckDenied) as denied:
        run(spec, principal=chain, arguments={})

    assert denied.value.check is second


@BOTH
def test_an_unrestricted_spec_runs_for_a_chain(run: Callable[..., DispatchResult]) -> None:
    chain, ran = chain_of_three(), []

    run(_create(Unrestricted(), ran), principal=chain, arguments={})

    assert ran[0] is chain


@BOTH
def test_a_plain_principal_is_asked_once(run: Callable[..., DispatchResult]) -> None:
    check, ran, ada = Ledger(), [], person("ada")

    run(_row_service(check, ran), principal=ada, arguments={})

    assert check.asked == [("class", ada), ("target", ada)]
    assert ran[0] is ada


# --- the deactivation rule ------------------------------------------------------------------------


@pytest.mark.parametrize("position", [0, 1, 2], ids=["actor", "middle", "human"])
@pytest.mark.parametrize("granted", [False, True], ids=["no grant", "granted"])
@pytest.mark.parametrize(("run", "build", "stage"), ROUTES)
def test_a_deactivated_link_refuses_the_call_before_any_check(
    run: Callable[..., DispatchResult], build: Build, stage: str, granted: bool, position: int
) -> None:
    links = [person("triage"), person("billing"), person("ada")]
    links[position].is_active = False
    check, ran, chain = Ledger(), [], ActingFor(tuple(links))
    spec = build(check, ran)

    with pytest.raises(PrincipalUnavailable):
        run(
            spec,
            principal=chain,
            arguments={},
            grant=Grant(spec, chain) if granted else None,
        )

    assert check.asked == []
    assert ran == []


# --- grants and carriers --------------------------------------------------------------------------


@pytest.mark.parametrize("position", [0, 1, 2], ids=["actor", "middle", "human"])
@BOTH
def test_a_grant_for_one_link_does_not_cover_the_chain(
    run: Callable[..., DispatchResult], position: int
) -> None:
    check, ran, chain = Ledger(), [], chain_of_three()
    spec = _create(check, ran)

    with pytest.raises(NotPermitted, match="does not cover"):
        run(spec, principal=chain, arguments={}, grant=Grant(spec, chain.chain[position]))

    assert check.asked == []
    assert ran == []


@BOTH
def test_a_grant_for_the_chain_covers_it_and_no_link(run: Callable[..., DispatchResult]) -> None:
    check, ran, chain = Ledger(), [], chain_of_three()
    spec = _create(check, ran)
    grant = authorize(spec, chain)
    assert grant.principal is chain
    check.asked.clear()

    run(spec, principal=chain, arguments={}, grant=grant)

    assert check.asked == [("scope", link) for link in chain.chain]
    with pytest.raises(NotPermitted, match="does not cover"):
        run(spec, principal=chain.chain[-1], arguments={}, grant=grant)
    # Bound by identity, as for any principal: an equal chain is another one.
    with pytest.raises(NotPermitted, match="does not cover"):
        run(spec, principal=ActingFor(chain.chain), arguments={}, grant=grant)


@BOTH
def test_a_prelude_s_grant_and_seeds_run_the_chain_without_asking_again(
    run: Callable[..., DispatchResult],
) -> None:
    check, ran, chain = Ledger(), [], chain_of_three()
    spec, context = _row_service(check, ran), {}
    resolved = resolve_target(spec, principal=chain, arguments={}, call_context=context)
    assert isinstance(resolved, ResolvedTarget)
    target, grant = resolved
    links = list(chain.chain)
    assert check.asked == [("class", link) for link in links] + [("target", link) for link in links]
    check.asked.clear()

    run(
        spec,
        principal=chain,
        arguments={},
        target=target,
        grant=grant,
        seeds=resolved.seeds,
        call_context=context,
    )

    assert check.asked == []
    assert ran[0] is chain


# --- the preludes a transport runs itself ---------------------------------------------------------


def _target(spec: Any, chain: Any) -> Any:
    return authorize_target(spec, chain, ROW, grant=Grant(spec, chain))


def _scope(spec: Any, chain: Any) -> Any:
    return authorize_scope(spec, chain, None, grant=Grant(spec, chain))


def _check_call(spec: Any, chain: Any) -> Any:
    return check_call(spec, principal=chain, arguments={})


def _resolve_target(spec: Any, chain: Any) -> Any:
    return resolve_target(spec, principal=chain, arguments={})


PRELUDES = [
    pytest.param(authorize, _create, "class", id="authorize"),
    pytest.param(authorize_without_arguments, _create, "class", id="without-arguments"),
    pytest.param(authorize_without_arguments, _create, "scope", id="without-arguments-scope"),
    pytest.param(_check_call, _create, "class", id="check_call"),
    pytest.param(_resolve_target, _row_service, "class", id="resolve_target"),
    pytest.param(_resolve_target, _row_service, "target", id="resolve_target-row"),
    pytest.param(_target, _row_service, "target", id="authorize_target"),
    pytest.param(_scope, _create, "scope", id="authorize_scope"),
]


@pytest.mark.parametrize("position", [0, 1, 2], ids=["actor", "middle", "human"])
@pytest.mark.parametrize(("ask", "build", "stage"), PRELUDES)
def test_a_prelude_asks_each_link_as_dispatch_does(
    ask: Callable[[Any, Any], Any], build: Build, stage: str, position: int
) -> None:
    chain = chain_of_three()
    check = Ledger(at=stage, refuses=chain.chain[position])

    with pytest.raises(PermissionCheckDenied):
        ask(build(check, []), chain)

    assert check.about(stage) == list(chain.chain[: position + 1])


def test_a_prelude_resolving_seeds_refuses_a_deactivated_link() -> None:
    chain = ActingFor((person("triage"), person("ada", is_active=False)))
    spec = _create(Ledger(), [])
    seeds = DEFAULT_POOL_SEEDS.extend(tenant=lambda: pytest.fail("resolved for a chain refused"))

    for ask in (
        lambda: resolve_seeds(spec, principal=chain, pool_seeds=seeds),
        lambda: authorize(spec, chain, pool_seeds=seeds),
        lambda: check_call(spec, principal=chain, arguments={}, pool_seeds=seeds),
        lambda: bind_arguments(spec, {}, principal=chain, pool_seeds=seeds),
    ):
        with pytest.raises(PrincipalUnavailable):
            ask()


@pytest.mark.parametrize("ask", [_check_call, _resolve_target])
def test_check_call_and_resolve_target_always_refuse_a_deactivated_link(ask: Any) -> None:
    chain = ActingFor((person("triage", is_active=False), person("ada")))

    with pytest.raises(PrincipalUnavailable):
        ask(_row_service(Ledger(), []), chain)


def test_authorize_with_no_seeds_leaves_a_deactivated_link_to_dispatch() -> None:
    dormant = person("triage", is_active=False)
    spec = _create(Ledger(), [])

    for principal in (dormant, ActingFor((dormant, person("ada")))):
        grant = authorize(spec, principal)
        with pytest.raises(PrincipalUnavailable):
            dispatch(spec, principal=principal, arguments={}, grant=grant)


# --- what the rest of the call sees ---------------------------------------------------------------


@BOTH
def test_user_is_the_chain_everywhere_but_in_a_permission_check(
    run: Callable[..., DispatchResult],
) -> None:
    chain, seen = chain_of_three(), {}

    def saw(name: str, returns: Any = None) -> Callable[..., Any]:
        def record(*, user: Any) -> Any:
            seen[name] = user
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
        instance_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE, selector=saw("target selector", ROW)
        ),
        output_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE, selector=saw("output selector", ROW)
        ),
    )

    result = run(
        spec,
        principal=chain,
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
        "target selector",
        "output selector",
        "seed",
    }
    assert all(user is chain for user in seen.values())
    assert validator.calls[0][1].principal is chain
    assert result.context is not None
    assert result.context.principal is chain


@BOTH
def test_a_query_written_for_a_user_fails_on_a_chain(run: Callable[..., DispatchResult]) -> None:
    chain = ActingFor((make_user("triage"), make_user("ada")))
    spec = SelectorSpec(kind=SelectorKind.LIST, selector=notes_of, permissions=[Unrestricted()])

    with pytest.raises(TypeError, match="ActingFor"):
        run(spec, principal=chain, arguments={})


class Seeded(PermissionCheck):
    """Names a registered seed, and records it beside the principal it was asked about."""

    def __init__(self) -> None:
        self.handed: list[tuple[Any, Any]] = []

    def has_permission(self, principal: Any, spec: Any, *, tenant: Any) -> bool:
        self.handed.append((principal, tenant))
        return True


@BOTH
def test_a_seed_a_check_names_resolves_once_for_the_chain(
    run: Callable[..., DispatchResult],
) -> None:
    chain, check, resolved_for = chain_of_three(), Seeded(), []
    tenant = object()

    def resolve(*, user: Any) -> object:
        resolved_for.append(user)
        return tenant

    run(
        ServiceSpec(service=lambda *, tenant: None, permissions=[check]),
        principal=chain,
        arguments={},
        pool_seeds=DEFAULT_POOL_SEEDS.extend(tenant=resolve),
    )

    assert resolved_for == [chain]
    assert check.handed == [(link, tenant) for link in chain.chain]


class Caching(PermissionCheck):
    """Keeps its own lookup in the call's context, as a check asked of one principal may."""

    def __init__(self, members: list[Any]) -> None:
        self.members = members

    def _member(self, principal: Any, call_context: dict[str, Any]) -> bool:
        return bool(call_context.setdefault("member", principal in self.members))

    def has_permission(
        self, principal: Any, spec: Any, *, call_context: dict[str, Any] | None = None
    ) -> bool:
        assert call_context is not None
        assert call_context["request"] == "the transport's"
        return self._member(principal, call_context)

    def has_object_permission(
        self,
        principal: Any,
        spec: Any,
        target: Any,
        *,
        call_context: dict[str, Any] | None = None,
    ) -> bool:
        assert call_context is not None
        return self._member(principal, call_context)

    def has_scope_permission(
        self,
        principal: Any,
        spec: Any,
        scope: Any,
        *,
        call_context: dict[str, Any] | None = None,
    ) -> bool:
        assert call_context is not None
        return self._member(principal, call_context)


@pytest.mark.parametrize("level", ["class", "target", "scope"])
def test_what_a_check_keeps_about_one_link_never_answers_for_another(level: str) -> None:
    triage, ada = person("triage"), person("ada")
    chain, check = ActingFor((triage, ada)), Caching([triage])
    spec, context = _create(check, []), {"request": "the transport's"}
    grant = Grant(spec, chain)

    with pytest.raises(PermissionCheckDenied):
        if level == "class":
            authorize(spec, chain, call_context=context)
        elif level == "target":
            authorize_target(spec, chain, ROW, grant=grant, call_context=context)
        else:
            authorize_scope(spec, chain, None, grant=grant, call_context=context)

    assert context == {"request": "the transport's"}


@BOTH
def test_a_plain_principal_s_check_still_writes_to_the_call_s_own_context(
    run: Callable[..., DispatchResult],
) -> None:
    ada, context = person("ada"), {"request": "the transport's"}

    run(_create(Caching([ada]), []), principal=ada, arguments={}, call_context=context)

    assert context == {"request": "the transport's", "member": True}


def test_a_check_declaring_arguments_is_handed_them_for_each_link() -> None:
    handed: list[tuple[Any, Mapping[str, Any]]] = []

    class Arguing(PermissionCheck):
        def has_permission(
            self, principal: Any, spec: Any, *, arguments: Mapping[str, Any] | None = None
        ) -> bool:
            handed.append((principal, dict(arguments or {})))
            return True

    chain = chain_of_three()

    authorize(_create(Arguing(), []), chain, arguments={"pk": 3})

    assert handed == [(link, {"pk": 3}) for link in chain.chain]


class Asking(PermissionCheck):
    """Judges the call's ``request``, which is one object whichever link is asked about."""

    def __init__(self) -> None:
        self.handed: list[tuple[Any, Any]] = []

    def has_permission(self, principal: Any, spec: Any, *, request: Any) -> bool:
        self.handed.append((principal, request))
        return request.user is principal


@BOTH
def test_a_check_reading_request_user_judges_the_same_person_for_every_link(
    run: Callable[..., DispatchResult],
) -> None:
    chain = chain_of_three()
    request = SimpleNamespace(user=chain.chain[0])
    check = Asking()

    with pytest.raises(PermissionCheckDenied) as refused:
        run(_create(check, []), principal=chain, arguments={}, call_context={"request": request})

    assert refused.value.principal is chain.chain[1]
    assert check.handed == [(link, request) for link in chain.chain[:2]]
    assert all(handed is request for _, handed in check.handed)


@BOTH
def test_a_selector_filtering_on_request_user_reads_the_one_the_transport_authenticated(
    run: Callable[..., DispatchResult],
) -> None:
    chain = chain_of_three()
    request, seen = SimpleNamespace(user=chain.chain[0]), []

    def selector(*, user: Any, request: Any) -> Any:
        seen.append((user, request, request.user))
        return ROWS

    spec = SelectorSpec(kind=SelectorKind.LIST, selector=selector, permissions=[Unrestricted()])

    run(spec, principal=chain, arguments={}, call_context={"request": request})

    assert seen == [(chain, request, chain.chain[0])]

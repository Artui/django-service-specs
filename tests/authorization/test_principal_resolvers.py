from __future__ import annotations

import functools
import gc
import warnings
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, ValidationError

from django_service_specs.authorization.principal_resolvers import (
    DEFAULT_PRINCIPAL_RESOLVERS,
    PrincipalResolvers,
)
from django_service_specs.authorization.principal_unavailable import PrincipalUnavailable


def _raising(error: Exception) -> Callable[[Any], Any]:
    def resolver(identifier: Any) -> Any:
        raise error

    return resolver


@pytest.mark.django_db
def test_user_resolves_through_resolve_principal() -> None:
    ada = get_user_model().objects.create_user(username="ada")

    assert DEFAULT_PRINCIPAL_RESOLVERS.resolve("user", ada.pk) == ada
    with pytest.raises(PrincipalUnavailable, match="No principal with identifier 'abc'"):
        DEFAULT_PRINCIPAL_RESOLVERS.resolve("user", "abc")


def test_extend_returns_a_new_registry_and_hands_the_resolver_the_identifier() -> None:
    first = DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=lambda handle: f"agent {handle}")
    both = first.extend(robot=lambda serial: f"robot {serial}")

    assert both.resolve("agent", "triage") == "agent triage"
    assert both.resolve("robot", 7) == "robot 7"
    assert [kind for kind, _ in first.resolvers] == ["agent"]
    assert DEFAULT_PRINCIPAL_RESOLVERS.resolvers == ()


def test_a_kind_nobody_registered_is_a_configuration_error() -> None:
    with pytest.raises(ImproperlyConfigured, match="No resolver is registered .* 'agent'"):
        DEFAULT_PRINCIPAL_RESOLVERS.resolve("agent", "triage")


@pytest.mark.parametrize(
    "resolver",
    [
        pytest.param(_raising(ObjectDoesNotExist()), id="missing"),
        pytest.param(_raising(ValueError()), id="malformed"),
        pytest.param(_raising(ValidationError("no")), id="malformed-uuid"),
        pytest.param(lambda handle: None, id="returns-none"),
    ],
)
def test_a_resolver_finding_nobody_refuses(resolver: Callable[[Any], Any]) -> None:
    resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=resolver)

    with pytest.raises(PrincipalUnavailable, match="No agent principal with identifier 'triage'"):
        resolvers.resolve("agent", "triage")


def test_a_resolver_s_own_refusal_is_raised_as_it_is() -> None:
    error = PrincipalUnavailable("Its sponsor left.")
    resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=_raising(error))

    with pytest.raises(PrincipalUnavailable) as raised:
        resolvers.resolve("agent", "triage")

    assert raised.value is error


@pytest.mark.parametrize(
    "resolver", [_raising(TypeError("a bug")), lambda: None], ids=["raised", "signature"]
)
def test_a_type_error_in_a_lookup_refuses_and_keeps_its_cause(resolver: Any) -> None:
    resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=resolver)

    with pytest.raises(PrincipalUnavailable, match="No agent principal") as raised:
        resolvers.resolve("agent", "triage")

    assert isinstance(raised.value.__cause__, TypeError)


def test_a_resolver_that_returns_a_deactivated_principal_refuses() -> None:
    dormant = SimpleNamespace(is_active=False)
    resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=lambda handle: dormant)

    with pytest.raises(PrincipalUnavailable, match="'triage' is deactivated"):
        resolvers.resolve("agent", "triage")


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda r: DEFAULT_PRINCIPAL_RESOLVERS.extend(user=r), id="user"),
        pytest.param(
            lambda r: DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=r).extend(agent=r), id="twice"
        ),
        pytest.param(lambda r: PrincipalResolvers((("agent", r), ("agent", r))), id="constructor"),
    ],
)
def test_a_kind_that_has_a_resolver_is_refused(build: Callable[[Any], Any]) -> None:
    with pytest.raises(ValueError, match="already has a resolver"):
        build(lambda identifier: identifier)


async def _async_resolver(identifier: Any) -> Any: ...


@pytest.mark.parametrize("resolver", [_async_resolver, "triage"], ids=["async", "not-callable"])
def test_an_unusable_resolver_is_refused_when_registered(resolver: Any) -> None:
    with pytest.raises(ImproperlyConfigured, match="The 'agent' principal resolver"):
        DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=resolver)


class _Awaitable:
    def __await__(self) -> Any: ...


@pytest.mark.parametrize(
    "resolver",
    [functools.partial(lambda run, i: run(i), _async_resolver), lambda identifier: _Awaitable()],
    ids=["coroutine", "awaitable"],
)
def test_an_awaitable_is_never_read_as_the_principal(resolver: Any) -> None:
    resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=resolver)

    with pytest.raises(ImproperlyConfigured, match="answered with an awaitable"):
        resolvers.resolve("agent", "triage")


def test_a_coroutine_resolver_s_answer_is_closed_and_never_warned_about() -> None:
    resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(
        agent=functools.partial(lambda run, i: run(i), _async_resolver)
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(ImproperlyConfigured):
            resolvers.resolve("agent", "triage")
        gc.collect()

    assert [str(w.message) for w in caught if "never awaited" in str(w.message)] == []


def test_a_resolver_list_is_coerced_so_extend_can_add_to_it() -> None:
    first = PrincipalResolvers([("agent", lambda handle: f"agent {handle}")])  # ty: ignore[invalid-argument-type]

    assert first.extend(robot=lambda serial: serial).resolve("agent", "triage") == "agent triage"


def test_a_resolver_generator_is_coerced_before_it_is_checked() -> None:
    pairs = (("agent", lambda handle: f"agent {handle}") for _ in range(1))

    resolvers = PrincipalResolvers(pairs)  # ty: ignore[invalid-argument-type]

    assert resolvers.resolve("agent", "triage") == "agent triage"
    assert resolvers.resolve("agent", "triage") == "agent triage"

from __future__ import annotations

import json
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured

from django_service_specs.authorization.principal_resolvers import DEFAULT_PRINCIPAL_RESOLVERS
from django_service_specs.authorization.principal_unavailable import PrincipalUnavailable
from django_service_specs.authorization.resolve_acting_for import resolve_acting_for
from django_service_specs.authorization.resolve_impersonating import resolve_impersonating
from django_service_specs.types.impersonating import Impersonating

pytestmark = pytest.mark.django_db

UNASKED = DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=lambda _: pytest.fail("someone was looked up"))


def make_user(username: str, **fields: Any) -> Any:
    return get_user_model().objects.create_user(username=username, **fields)


def queued(call: Impersonating) -> Any:
    """``call``'s pairs as a queue hands them back: JSON, so each pair is a list."""
    pairs = {"actor": ("user", call.actor.pk), "subject": ("user", call.subject.pk)}
    return json.loads(json.dumps(pairs))


def test_an_impersonation_comes_back_from_its_pairs_with_each_person_on_their_side() -> None:
    call = Impersonating(make_user("staff"), make_user("ada"))

    found = resolve_impersonating(queued(call))

    assert type(found) is Impersonating
    assert found == call
    assert found.actor is not call.actor


def test_each_person_is_resolved_by_their_own_kind() -> None:
    resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(
        agent=lambda handle: get_user_model().objects.get(username=handle)
    )
    staff, ada = make_user("staff"), make_user("ada")

    found = resolve_impersonating(
        {"subject": ("user", ada.pk), "actor": ("agent", "staff")}, principal_resolvers=resolvers
    )

    assert (found.actor, found.subject) == (staff, ada)
    with pytest.raises(ImproperlyConfigured, match="agent"):
        resolve_impersonating({"subject": ("user", ada.pk), "actor": ("agent", "staff")})


@pytest.mark.parametrize("side", ["actor", "subject"])
def test_a_person_deactivated_since_it_was_queued_refuses_it(side: str) -> None:
    call = Impersonating(make_user("staff"), make_user("ada"))
    pairs = queued(call)
    get_user_model().objects.filter(pk=getattr(call, side).pk).update(is_active=False)

    with pytest.raises(PrincipalUnavailable):
        resolve_impersonating(pairs)


def test_an_impersonation_s_pairs_never_resolve_as_a_chain() -> None:
    pairs: Any = {"actor": ("agent", 1), "subject": ("agent", 2)}
    with pytest.raises(ValueError, match=r"identifiers\[0\] is a str"):
        resolve_acting_for(pairs, principal_resolvers=UNASKED)


@pytest.mark.parametrize(
    "identifiers",
    [
        [("agent", 1), ("agent", 2)],
        {"actor": ("agent", 1)},
        {"actor": ("agent", 1), "subject": ("agent", 2), "third": ("agent", 3)},
        {},
        ["actor", "subject"],
    ],
    ids=["a chain's", "one side", "three", "empty", "the names alone"],
)
def test_what_does_not_name_exactly_the_two_sides_is_refused_unasked(identifiers: Any) -> None:
    with pytest.raises(ValueError, match="a mapping of actor and subject"):
        resolve_impersonating(identifiers, principal_resolvers=UNASKED)


@pytest.mark.parametrize("side", ["actor", "subject"])
@pytest.mark.parametrize("pair", ["ab", ("agent",), ("agent", 1, 2), None])
def test_a_side_that_is_no_pair_is_refused_before_anyone_is_looked_up(side: str, pair: Any) -> None:
    identifiers = {"actor": ("agent", 1), "subject": ("agent", 2), side: pair}

    with pytest.raises(ValueError, match=rf"identifiers\['{side}'\] is a {type(pair).__name__}"):
        resolve_impersonating(identifiers, principal_resolvers=UNASKED)

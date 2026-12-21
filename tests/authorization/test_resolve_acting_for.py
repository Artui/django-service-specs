from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model

from django_service_specs.authorization.acting_for import ActingFor
from django_service_specs.authorization.principal_resolvers import DEFAULT_PRINCIPAL_RESOLVERS
from django_service_specs.authorization.principal_unavailable import PrincipalUnavailable
from django_service_specs.authorization.resolve_acting_for import resolve_acting_for
from django_service_specs.authorization.unrestricted import Unrestricted
from django_service_specs.dispatch.adispatch import adispatch
from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.specs.service_spec import ServiceSpec

pytestmark = pytest.mark.django_db


def make_user(username: str) -> Any:
    return get_user_model().objects.create_user(username=username)


# Agents that are user rows too, named by username rather than by key.
RESOLVERS = DEFAULT_PRINCIPAL_RESOLVERS.extend(
    agent=lambda handle: get_user_model().objects.get(username=handle)
)


def queued(chain: ActingFor) -> Any:
    """``chain``'s pairs as a queue hands them back: JSON, so each pair is a list."""
    *agents, human = chain.chain
    pairs = [("agent", agent.username) for agent in agents] + [("user", human.pk)]
    return json.loads(json.dumps(pairs))


@pytest.mark.parametrize("run", [dispatch, async_to_sync(adispatch)], ids=["sync", "async"])
def test_a_chain_round_trips_through_its_pairs_and_dispatches(run: Any) -> None:
    chain = ActingFor((make_user("triage"), make_user("billing"), make_user("ada")))

    again = resolve_acting_for(queued(chain), principal_resolvers=RESOLVERS)

    assert again == chain
    assert all(new is not old for new, old in zip(again.chain, chain.chain, strict=True))
    spec = ServiceSpec(service=lambda *, user: user, permissions=[Unrestricted()])
    assert run(spec, principal=again, arguments={}).value is again


@pytest.mark.parametrize("position", [0, 1, 2], ids=["actor", "middle", "human"])
@pytest.mark.parametrize("gone", ["removed", "deactivated"])
def test_a_link_gone_since_it_was_queued_refuses_the_chain(gone: str, position: int) -> None:
    chain = ActingFor((make_user("triage"), make_user("billing"), make_user("ada")))
    pairs = queued(chain)
    link = chain.chain[position]
    if gone == "removed":
        link.delete()
    else:
        link.is_active = False
        link.save()

    with pytest.raises(PrincipalUnavailable):
        resolve_acting_for(pairs, principal_resolvers=RESOLVERS)


def test_pairs_read_once_make_the_chain() -> None:
    chain = ActingFor((make_user("triage"), make_user("ada")))
    pairs = (pair for pair in queued(chain))
    assert resolve_acting_for(pairs, principal_resolvers=RESOLVERS) == chain


def test_two_user_links_need_no_registry() -> None:
    support, ada = make_user("support"), make_user("ada")

    assert resolve_acting_for([("user", support.pk), ("user", ada.pk)]).chain == (support, ada)


@pytest.mark.parametrize(
    "links", [[], [("user", 1)], [("user",), ("user",)]], ids=["none", "one", "no pairs"]
)
def test_identifiers_that_make_no_chain_are_refused(links: Any) -> None:
    make_user("ada")
    links = [("user", get_user_model().objects.get().pk) if len(x) == 2 else x for x in links]

    with pytest.raises(ValueError):
        resolve_acting_for(links)


@pytest.mark.parametrize(
    "entry",
    [7, {"user": 1}, "ab", ("user", 1, "extra")],
    ids=["int", "dict", "two-letter-string", "triple"],
)
def test_an_entry_that_is_no_pair_is_refused_by_index_before_any_lookup(entry: Any) -> None:
    looked_up: list[Any] = []

    def agent_by_handle(handle: Any) -> Any:
        looked_up.append(handle)
        return SimpleNamespace(is_active=True)

    resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(agent=agent_by_handle)

    with pytest.raises(ValueError, match=r"identifiers\[1\]"):
        resolve_acting_for([("agent", "triage"), entry], principal_resolvers=resolvers)

    assert looked_up == []

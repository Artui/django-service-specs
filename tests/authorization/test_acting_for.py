from __future__ import annotations

import copy
import dataclasses
import pickle
from collections.abc import Callable
from typing import Any

import pytest

from django_service_specs.authorization.acting_for import ActingFor


def test_a_chain_keeps_its_links_in_order_as_a_tuple() -> None:
    actor, human = object(), object()
    links = [actor, human]

    chain = ActingFor(links)  # ty: ignore[invalid-argument-type]
    links.clear()

    assert chain.chain == (actor, human)
    with pytest.raises(dataclasses.FrozenInstanceError):
        chain.chain = ()


@pytest.mark.parametrize("links", [(), (object(),)], ids=["none", "one"])
def test_fewer_than_two_links_is_refused(links: tuple[Any, ...]) -> None:
    with pytest.raises(ValueError, match="takes two or more"):
        ActingFor(links)


@pytest.mark.parametrize(
    "link", [None, ActingFor((object(), object()))], ids=["none", "nested chain"]
)
@pytest.mark.parametrize("position", [0, 1])
def test_a_link_that_is_no_principal_is_refused(link: Any, position: int) -> None:
    links = [object(), object()]
    links[position] = link

    with pytest.raises(TypeError, match=rf"chain\[{position}\] is {type(link).__name__}"):
        ActingFor(tuple(links))


@pytest.mark.parametrize("chain", ["ab", iter([1, 2]), {1, 2}], ids=["str", "iterator", "set"])
def test_a_chain_that_is_no_tuple_or_list_is_refused(chain: Any) -> None:
    with pytest.raises(TypeError, match="is a tuple of principals"):
        ActingFor(chain)


@pytest.mark.parametrize("serialize", [pickle.dumps, copy.copy])
def test_refuses_to_be_serialized(serialize: Callable[[ActingFor], object]) -> None:
    with pytest.raises(TypeError, match="cannot be serialized"):
        serialize(ActingFor(("triage", "ada")))

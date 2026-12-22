from __future__ import annotations

import copy
import pickle
from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from django_service_specs.authorization.acting_for import ActingFor
from django_service_specs.types.impersonating import Impersonating

STAFF, ADA, BOB = "staff", "ada", "bob"


def test_it_holds_the_actor_and_the_subject() -> None:
    call = Impersonating(STAFF, ADA)

    assert (call.actor, call.subject) == (STAFF, ADA)
    with pytest.raises(FrozenInstanceError):
        call.actor = ADA  # type: ignore[misc]


@pytest.mark.parametrize("side", ["actor", "subject"])
@pytest.mark.parametrize(
    "held", [None, ActingFor((STAFF, ADA)), Impersonating(STAFF, ADA)], ids=["none", "chain", "own"]
)
def test_neither_side_is_no_one_or_several_people(side: str, held: Any) -> None:
    sides = {"actor": STAFF, "subject": BOB, side: held}

    with pytest.raises(TypeError, match=rf"Impersonating\.{side} is {type(held).__name__}"):
        Impersonating(**sides)


@pytest.mark.parametrize("position", [0, 1])
def test_a_chain_refuses_one_as_a_link(position: int) -> None:
    links: list[Any] = [STAFF, ADA]
    links[position] = Impersonating(STAFF, BOB)

    with pytest.raises(TypeError, match=rf"chain\[{position}\] is Impersonating"):
        ActingFor(tuple(links))


@pytest.mark.parametrize("carry", [pickle.dumps, copy.deepcopy, copy.copy])
def test_it_is_not_serialized(carry: Any) -> None:
    with pytest.raises(TypeError, match=r"resolve_impersonating\(\)"):
        carry(Impersonating(STAFF, ADA))

from __future__ import annotations

from dataclasses import dataclass
from types import ModuleType
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from django.utils import translation
from django.utils.functional import Promise, lazy

from django_service_specs.pool.pool_seeds import DEFAULT_POOL_SEEDS
from django_service_specs.types.affordance import Affordance

SCOPE_SEEDS = DEFAULT_POOL_SEEDS.extend(
    scope=lambda *, view: None if view is None else view.kwargs["group"]
)
SCOPE_IS_SEVEN = Affordance(code="scope_closed", reason="Closed.", when=lambda *, scope: scope == 7)


def serve() -> None:
    return None


async def books_closed() -> bool:
    """Awaited, unmet. Called sync, a coroutine, which is truthy."""
    return False


def count_hops(monkeypatch: pytest.MonkeyPatch, module: ModuleType) -> list[str]:
    """The name of every function ``module`` sends to the executor, as it sends them."""
    sent: list[str] = []

    def counting(fn: Any, *, thread_sensitive: bool) -> Any:
        sent.append(fn.__name__)
        return sync_to_async(fn, thread_sensitive=thread_sensitive)

    monkeypatch.setattr(module, "sync_to_async", counting)
    return sent


def language_reason() -> Promise:
    """A lazy reason reading as the language active when it is resolved."""
    return lazy(translation.get_language, str)()


def empty_reason() -> Promise:
    """A lazy reason that resolves to the empty string."""
    return lazy(str, str)()


@dataclass(frozen=True)
class Card:
    """A frozen row wrapping the note it shows, as a tree node or a table cell does."""

    obj: Any

    @property
    def pk(self) -> Any:
        return self.obj.pk

    @property
    def title(self) -> str:
        return self.obj.title

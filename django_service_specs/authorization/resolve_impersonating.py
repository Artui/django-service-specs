from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from django_service_specs.authorization.principal_resolvers import (
    DEFAULT_PRINCIPAL_RESOLVERS,
    PrincipalResolvers,
)
from django_service_specs.types.impersonating import Impersonating

_SIDES = ("actor", "subject")


def resolve_impersonating(
    identifiers: Mapping[str, Sequence[Any]],
    *,
    principal_resolvers: PrincipalResolvers = DEFAULT_PRINCIPAL_RESOLVERS,
) -> Impersonating:
    """The impersonation ``identifiers`` name, both people looked up again.

    What a worker calls with what its payload carried, a ``(kind, id)`` pair for
    each person under the name of their side:

        {"actor": ["user", 7], "subject": ["user", 42]}

    The sides are named rather than ordered so that the payload says what it is:
    [`resolve_acting_for`][django_service_specs.authorization.resolve_acting_for.resolve_acting_for]
    refuses this mapping, and this refuses its list of pairs, so neither is ever
    read back as the other. The pairs may come back from JSON as lists.

    Nothing is trusted from when the call was queued: each person is resolved
    through
    [`PrincipalResolvers.resolve`][django_service_specs.authorization.principal_resolvers.PrincipalResolvers.resolve],
    and the policy is asked again when the ``Impersonating`` is dispatched.
    Resolving queries, so an async caller hops once with ``sync_to_async``.

    Raises:
        PrincipalUnavailable: either pair names no one who may act.
        ImproperlyConfigured: no resolver is registered for a pair's kind.
        ValueError: ``identifiers`` is not a mapping of exactly ``actor`` and
            ``subject``, or one is not a list or tuple of two. Refused before
            anyone is looked up.
    """
    if not isinstance(identifiers, Mapping) or set(identifiers) != set(_SIDES):
        raise ValueError(
            "resolve_impersonating takes a mapping of actor and subject, each a (kind, id) pair. "
            "A list of pairs is a chain: resolve it with resolve_acting_for()."
        )
    for side in _SIDES:
        pair = identifiers[side]
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError(
                f"resolve_impersonating identifiers[{side!r}] is a {type(pair).__name__}, not a "
                "list or tuple of two: (kind, id)."
            )
    return Impersonating(*(principal_resolvers.resolve(*identifiers[side]) for side in _SIDES))

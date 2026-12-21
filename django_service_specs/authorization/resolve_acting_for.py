from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from django_service_specs.authorization.acting_for import ActingFor
from django_service_specs.authorization.principal_resolvers import (
    DEFAULT_PRINCIPAL_RESOLVERS,
    PrincipalResolvers,
)


def resolve_acting_for(
    identifiers: Iterable[Sequence[Any]],
    *,
    principal_resolvers: PrincipalResolvers = DEFAULT_PRINCIPAL_RESOLVERS,
) -> ActingFor:
    """The chain ``identifiers`` name, every link looked up again, in their order.

    What a worker calls with the ``(kind, id)`` pairs its payload carried, the
    actor first and the human last. The pairs may come back from JSON as
    lists. A task runs later than it was queued, so nothing about a link is
    trusted from then: each is resolved by its kind through
    [`PrincipalResolvers.resolve`][django_service_specs.authorization.principal_resolvers.PrincipalResolvers.resolve],
    and the ``ActingFor`` is dispatched like any other, checks and all.

    Whoever queues the call writes the pairs, as it writes a user's key for
    ``principal_id``: only the host knows which kind a principal acts as, where
    its agents are user rows too.

    **One link that cannot act refuses the chain.** Its
    ``PrincipalUnavailable`` is terminal: the call never runs for the links that
    remain, and is not retried.

    Resolving queries, so an async caller hops once with ``sync_to_async`` and
    hands ``adispatch`` the result as ``principal=``.

    Raises:
        PrincipalUnavailable: a link names no one who may act.
        ImproperlyConfigured: no resolver is registered for a link's kind.
        ValueError: fewer than two pairs, or an entry that is not a pair.
    """
    return ActingFor(
        tuple(principal_resolvers.resolve(kind, identifier) for kind, identifier in identifiers)
    )

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Final

from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, ValidationError

from django_service_specs.authorization.is_deactivated import is_deactivated
from django_service_specs.authorization.principal_unavailable import PrincipalUnavailable
from django_service_specs.authorization.resolve_principal import resolve_principal
from django_service_specs.types.utils import check_callable

_USER: Final = "user"


@dataclass(frozen=True)
class PrincipalResolvers:
    """How each kind of principal is looked up from the identifier a queue carries.

    A chain crosses a queue as ``(kind, id)`` pairs, and a worker needs to know
    what each kind names. ``"user"`` is built in and always resolves through
    [`resolve_principal`][django_service_specs.authorization.resolve_principal.resolve_principal];
    a host registers every other kind it has:

        resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(client=client_by_name)
        resolve_acting_for([("client", "billing"), ("user", 7)], principal_resolvers=resolvers)

    A resolver is a sync callable taking the identifier by position and
    returning the principal, or raising ``PrincipalUnavailable`` for one that
    may no longer act, whatever that means for its kind.

    Immutable, as [`PoolSeeds`][django_service_specs.pool.pool_seeds.PoolSeeds]
    is: ``extend`` returns a new registry, and one is passed per call rather
    than installed process-wide.

    Attributes:
        resolvers: The registrations, ``(kind, resolver)``, without ``"user"``.

    Raises:
        ValueError: a kind is ``"user"``, or is registered twice.
        ImproperlyConfigured: a resolver is not callable, or is async.
    """

    resolvers: tuple[tuple[str, Callable[[Any], Any]], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "resolvers", tuple(self.resolvers))
        seen = {_USER}
        for kind, resolver in self.resolvers:
            if kind in seen:
                raise ValueError(
                    f"The principal kind {kind!r} already has a resolver; 'user' always resolves "
                    "through resolve_principal(). Register each other kind once."
                )
            seen.add(kind)
            check_callable(resolver, label=f"The {kind!r} principal resolver", sync=True)

    def extend(self, **resolvers: Callable[[Any], Any]) -> PrincipalResolvers:
        """A new registry with ``resolvers`` added, one per kind."""
        return replace(self, resolvers=self.resolvers + tuple(resolvers.items()))

    def resolve(self, kind: str, identifier: Any) -> Any:
        """The principal of ``kind`` that ``identifier`` names, looked up now.

        For a principal acting for nobody, which is dispatched as itself;
        ``resolve_acting_for`` calls it for each link of a chain.

        Raises:
            PrincipalUnavailable: the identifier names no one who may act.
                That is the resolver raising it, returning ``None``, or raising
                ``ObjectDoesNotExist``, ``ValueError``, ``TypeError`` or
                ``ValidationError``, as a lookup by a missing or malformed key
                does, and then the cause is chained: a ``TypeError`` from a
                resolver that takes the wrong parameters is read the same way,
                so it shows only there; or the
                principal it returned being deactivated, so a resolver that
                forgets the rule does not let one through. Terminal: never a
                retry, and never a fallback to another principal.
            ImproperlyConfigured: no resolver is registered for ``kind``, or it
                answered with an awaitable. The registry is at fault rather
                than the principal, and the call is refused all the same.
        """
        resolver = {_USER: resolve_principal, **dict(self.resolvers)}.get(kind)
        if resolver is None:
            raise ImproperlyConfigured(
                f"No resolver is registered for the principal kind {kind!r}. Register it with "
                "DEFAULT_PRINCIPAL_RESOLVERS.extend() and pass the registry it returns."
            )
        try:
            principal = resolver(identifier)
        except (ObjectDoesNotExist, ValueError, TypeError, ValidationError) as error:
            raise PrincipalUnavailable(
                f"No {kind} principal with identifier {identifier!r}."
            ) from error
        if inspect.isawaitable(principal):
            if inspect.iscoroutine(principal):
                principal.close()
            raise ImproperlyConfigured(
                f"The {kind!r} principal resolver answered with an awaitable "
                f"({type(principal).__name__}). It is never awaited; declare it with def."
            )
        if principal is None:
            raise PrincipalUnavailable(f"No {kind} principal with identifier {identifier!r}.")
        if is_deactivated(principal):
            raise PrincipalUnavailable(f"The {kind} principal {identifier!r} is deactivated.")
        return principal


DEFAULT_PRINCIPAL_RESOLVERS: Final = PrincipalResolvers()
"""The registry that knows ``"user"`` alone, for a host to ``extend``."""

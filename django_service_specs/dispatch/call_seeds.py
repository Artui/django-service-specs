from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, NoReturn

from django_service_specs.authorization.not_permitted import NotPermitted
from django_service_specs.pool.pool_seeds import PoolSeeds
from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource


@dataclass(frozen=True, eq=False)
class CallSeeds:
    """The values of the registered seeds a check names, as one call's prelude resolved them.

    [`check_call`][django_service_specs.dispatch.check_call.check_call] and
    [`resolve_target`][django_service_specs.dispatch.resolve_target.resolve_target]
    hand one back on ``.seeds``, beside their grant, for ``dispatch(seeds=)``
    and ``adispatch(seeds=)``.
    [`resolve_seeds`][django_service_specs.dispatch.resolve_seeds.resolve_seeds]
    makes one ahead of ``authorize``, for a transport that admits a call before
    it resolves the row: ``authorize``, ``authorize_scope``,
    ``authorize_target`` and ``resolve_target`` take it as ``seeds=`` too.
    Each then takes these values as they are,
    resolving none of those seeds again, so the checks the prelude asked and
    the run that follows - the object-level check, the selectors, the service
    and the presenter - see one value of each. Without it, each seed a check
    names is resolved once by the prelude and once more by dispatch.

    ``values`` holds only the seeds a check of the spec names, at any of its
    three questions; every other seed resolves in each pool as it always does.
    It is a read-only copy, taken when the carrier is built, so nothing the
    prelude's dict meets afterwards reaches it.

    **Bound to one call**, by identity: the spec (compared as compiled, as a
    [`Grant`][django_service_specs.dispatch.grant.Grant] compares it), the
    principal, the ``call_context`` dict and the ``pool_seeds`` registry.
    Where a grant can be reused across calls, a carrier is for the call whose
    context it was minted with, and its names are that registry's. Dispatch
    refuses one that does not cover its call as ``NotPermitted``, and so does
    every function that takes one, through
    [`values_for`][django_service_specs.dispatch.call_seeds.CallSeeds.values_for].

    **For a spec declaring** ``context_arguments`` it also carries what
    [`build`][django_service_specs.specs.context_arguments.ContextArguments]
    answered, so a call admitted and then run asks it once
    (test_build_is_asked_once_when_a_call_is_admitted_and_run):
    ``context_arguments`` are the values it was asked with, and
    ``built_context`` the call's own context, the ``call_context`` dict with the
    answer added. Dispatch refuses a carrier whose values are not the call's
    own as ``NotPermitted``, since its context is another scope's
    (test_a_carrier_for_other_context_arguments_is_refused). Both are left
    empty for any other spec. A ``many`` spec's rows are not part of the
    binding, so a carrier from ``check_call(rows_pending=True)`` covers the call
    that then brings them
    (test_a_call_is_checked_before_its_rows_and_its_seeds_dispatch_it).

    **Not serializable**, as a grant is not: pickling one raises ``TypeError``.
    """

    spec: ServiceSpec | SelectorSpec | SpecSource
    principal: Any
    call_context: dict[str, Any]
    pool_seeds: PoolSeeds
    values: Mapping[str, Any]
    built_context: dict[str, Any] | None = None
    context_arguments: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # A copy, so the call's own dict never reaches the carrier later.
        for name in ("values", "context_arguments"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))

    @property
    def stage_context(self) -> dict[str, Any]:
        """The context this call's stages are handed: ``built_context``, else ``call_context``."""
        return self.call_context if self.built_context is None else self.built_context

    def covers(
        self,
        spec: ServiceSpec | SelectorSpec | SpecSource,
        principal: Any,
        call_context: dict[str, Any] | None,
        pool_seeds: PoolSeeds,
    ) -> bool:
        """Whether these values are this call's: its spec, its principal, its context and registry.

        Each by identity, the spec as compiled, as
        [`Grant.covers`][django_service_specs.dispatch.grant.Grant.covers]
        compares it: a carrier minted for a ``SpecSource`` covers that object
        and the spec it compiles to. A carrier is always bound to a dict, so a
        call handed no ``call_context`` (``None``) is covered by none. One
        holding no ``built_context`` covers no call of a spec declaring
        ``context_arguments``, whose checks would read a context with no scope
        (test_a_carrier_holding_no_built_context_covers_no_call).
        """
        compiled = kernel_spec(spec)
        return (
            kernel_spec(self.spec) is compiled
            and (compiled.context_arguments is None or self.built_context is not None)
            and self.principal is principal
            and call_context is not None
            and self.call_context is call_context
            and self.pool_seeds is pool_seeds
        )

    def values_for(
        self,
        spec: ServiceSpec | SelectorSpec | SpecSource,
        principal: Any,
        call_context: dict[str, Any] | None,
        pool_seeds: PoolSeeds,
    ) -> Mapping[str, Any]:
        """These values, for a call they
        [`cover`][django_service_specs.dispatch.call_seeds.CallSeeds.covers]; ``NotPermitted``
        otherwise.

        The one place a carrier for another spec, principal, call context or
        registry is refused, for every function that takes one: ``dispatch``
        and ``adispatch``, ``resolve_target``, and the three ``authorize``
        functions. Values resolved for another call are never read as this
        one's, and never quietly replaced by fresh ones either
        (test_values_for_returns_the_values_of_a_covered_call_and_refuses_any_other).

        Raises:
            NotPermitted: the carrier does not cover this call.
        """
        if self.covers(spec, principal, call_context, pool_seeds):
            return self.values
        raise NotPermitted("The seeds do not cover this spec, principal and call context.")

    def __reduce__(self) -> NoReturn:
        raise TypeError(
            "CallSeeds belong to one call in one process and cannot be serialized. "
            "A worker resolves its own."
        )

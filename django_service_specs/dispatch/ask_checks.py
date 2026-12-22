from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from django.core.exceptions import ImproperlyConfigured

from django_service_specs.authorization.not_permitted import NotPermitted
from django_service_specs.authorization.permission_check_denied import PermissionCheckDenied
from django_service_specs.authorization.sync_answer import sync_answer
from django_service_specs.authorization.utils import (
    CLASS_LEVEL,
    asked_with,
    check_seed_arguments,
    each_link,
    offered_seeds,
    offered_to_checks,
    refuse_deactivated,
    refuse_unbuilt_context,
)
from django_service_specs.dispatch.call_seeds import CallSeeds
from django_service_specs.dispatch.grant import Grant
from django_service_specs.pool.pool_seeds import DEFAULT_POOL_SEEDS, PoolSeeds
from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource
from django_service_specs.types.denial_stage import DenialStage
from django_service_specs.types.impersonating import Impersonating

_STAGES: Final[Mapping[str, tuple[DenialStage, str]]] = {
    "has_permission": ("caller", "authorize"),
    "has_object_permission": ("target", "authorize_target"),
    "has_scope_permission": ("scope", "authorize_scope"),
}


def ask_checks(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    principal: Any,
    question: tuple[str, int],
    *at: Any,
    grant: Grant | None = None,
    arguments: Mapping[str, Any] | None = None,
    call_context: dict[str, Any] | None = None,
    seeds: Mapping[str, Any] | CallSeeds | None = None,
    pool_seeds: PoolSeeds | None = None,
) -> Grant:
    """Ask ``spec``'s checks one ``question`` of an admitted ``principal``; the grant it earns."""
    method, positional = question
    stage, asked = _STAGES[method]
    carried = isinstance(seeds, CallSeeds)
    if isinstance(seeds, CallSeeds):
        refuse_deactivated(principal)
        registry = DEFAULT_POOL_SEEDS if pool_seeds is None else pool_seeds
        values = seeds.values_for(spec, principal, call_context, registry)
        call_context, seeds, pool_seeds = seeds.stage_context, values, None
    check_seed_arguments(principal, seeds=seeds, pool_seeds=pool_seeds, asked=asked)
    spec = kernel_spec(spec)
    matched = question == CLASS_LEVEL or isinstance(principal, Impersonating)
    if matched and grant is not None and not grant.covers(spec, principal):
        raise NotPermitted("The grant does not cover this spec and principal.")
    if question == CLASS_LEVEL:
        if grant is not None:
            return grant
        if spec.permissions is None:
            run = getattr(spec, "service", None) or getattr(spec, "selector", None)
            raise ImproperlyConfigured(
                f"The {type(spec).__name__} for {getattr(run, '__qualname__', run)!s} declares "
                "no permissions. Pass permissions=[Unrestricted()] to mean that anyone may run it."
            )
    elif grant is not None and grant.target_checked:
        return grant
    if not carried:
        refuse_unbuilt_context(spec, question, asked=asked)
    offered = offered_to_checks(
        call_context,
        offered_seeds(
            spec,
            principal,
            seeds=seeds,
            pool_seeds=pool_seeds,
            question=question,
            call_context=call_context,
        ),
    )
    for link, handed in each_link(principal, offered):
        for check in spec.permissions or ():
            answer = getattr(check, method)(
                link,
                spec,
                *at,
                **asked_with(check, method, arguments, positional=positional, offered=handed),
            )
            if not sync_answer(answer, asked=f"{type(check).__qualname__}.{method}"):
                raise PermissionCheckDenied(check=check, spec=spec, stage=stage, principal=link)
    return Grant(spec, principal)

from __future__ import annotations

import inspect
from collections.abc import Callable, Sequence
from typing import Any, cast

from django.core.exceptions import ImproperlyConfigured

from django_service_specs.dispatch.provider_reached import provider_reached
from django_service_specs.dispatch.relax_partial import relax_partial
from django_service_specs.dispatch.utils import (
    checked_server_values,
    namesaked_providers,
    reach,
    server_arguments_label,
    split_seed_named,
    without_path,
)
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.pool.pool_seeds import DEFAULT_POOL_SEEDS, PoolSeeds
from django_service_specs.pool.provider_keys import provider_keys
from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource
from django_service_specs.types.server_arguments import ServerArguments
from django_service_specs.types.unset import UNSET
from django_service_specs.types.utils import CALL_SEEDS_NOTE
from django_service_specs.validation.validator import Validator
from django_service_specs.validation.validator_parameters import validator_parameters


def check_server_arguments(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    server: ServerArguments,
    *,
    pool_seeds: PoolSeeds = DEFAULT_POOL_SEEDS,
) -> None:
    """Refuse a [`ServerArguments`][django_service_specs.types.server_arguments.ServerArguments]
    that cannot mean what it says for ``spec``.

    For a transport to call once, when it is built, with the ``pool_seeds`` it
    dispatches with, so a binding that would do nothing or break every call
    fails at startup rather than on the first call that reaches it. Pure and
    synchronous, and it runs no query. The checks run in this order, and the
    first that finds anything raises, naming the spec's kind and callable and
    every name it found, in order:

    A withheld name may be a dotted path to a field inside a parameter, and
    each rule reads it by the parameter it is inside, or by the field, as its
    entry says. These checks read a top-level parameter whose own name holds a
    dot as that parameter, never a path; ``apply_server_arguments`` and
    ``spec_caller_input_schema`` take a field its name would be the path of too
    (test_a_declared_name_that_holds_a_dot_takes_the_nested_field_too).

    1. **A name that is no top-level parameter of the spec**, read as
       django-spec-html's
       [`route_arguments`](https://artui.github.io/django-spec-html/reference/#django_spec_html.http.route_arguments.route_arguments)
       reads a route's kwargs: ``spec.parameters().names()``. So a field
       inside a ``many`` spec's rows cannot be bound; a read beside the list
       can. Held by test_every_undeclared_name_is_refused_in_order and
       test_a_field_inside_a_many_row_is_not_a_top_level_parameter. **A
       withheld path** is refused where any of its names stops resolving, one
       through a parameter that declares no fields included
       (test_a_path_that_names_nothing_is_refused), and a bound one always
       (test_a_bound_name_is_top_level_even_where_the_path_exists).
    2. **A name both bound and withheld**, which asks for a value and for
       none. Held by test_a_name_both_bound_and_withheld_is_refused. Then **a
       path under another name of the binding**, which already takes it
       (test_a_path_under_a_name_already_taken_is_refused).
    3. **A name a registered seed occupies**, as dispatch reads one. Only a
       registered seed can reach here, since ``parameters()`` refuses the
       dispatcher's names as it assembles. Two refusals, in this order, each
       naming only its own:

       - a parameter dispatch refuses as a configuration error - a read
         nobody marked ``reflected``, a shape. Held by
         test_a_parameter_a_registered_seed_occupies_is_refused and
         test_an_unmarked_read_is_still_refused_as_dispatch_refuses_it;
       - a ``reflected`` read, which the seed fills on every call, so a
         binding or a withholding would do nothing. Held by
         test_binding_or_withholding_it_is_refused_as_doing_nothing.

       A path is refused as the read it is inside would be
       (test_a_path_into_a_read_a_registered_seed_occupies_is_refused,
       test_so_is_one_into_a_reflected_read_a_seed_fills).

       A top-level Validator field named like a registered seed is not
       refused: it is the caller's argument, so a bound value reaches the
       Validator and ``data`` while the seed keeps the service's parameter of
       its name (test_check_server_arguments_binds_such_a_field), and
       withholding it meets rule 5 as any field does.
    4. **A name a typed provider fills or may fill**: the spec's ``kwargs``
       and, on a service spec, its ``input_data`` and its target selector's
       ``kwargs``, the providers
       [`server_owned_keys`][django_service_specs.specs.server_owned_keys.server_owned_keys]
       walks. A key a provider fills where its values reach is dropped from
       the caller's arguments and answered by the provider alone, so a binding would do nothing; one
       it may decline with ``UNSET`` is the provider's on every call where it
       answers, so a binding would hold only when the provider happens not
       to. Each half is held by its own test:
       test_a_name_a_typed_provider_fills_is_refused (the filled keys) and
       test_a_name_a_provider_may_decline_is_refused_too (the declinable ones),
       and each provider past the spec's own ``kwargs`` too:
       test_a_validator_field_input_data_fills_is_refused (``input_data``) and
       test_a_read_the_target_selector_s_provider_fills_is_refused (the
       target's ``kwargs``). A provider whose return names no keys may fill
       any name and so names none, as for ``server_owned_keys``. A namesake
       is not refused: a ``kwargs`` key named like a Validator field, or a
       target selector's named like a field or a spec's read, leaves that
       parameter the caller's, so a bound value reaches it as a caller's
       would, and withholding it meets rule 5
       (test_binding_a_namesake_is_accepted_and_withholding_it_meets_rule_5).
       A path is refused for the parameter it is inside
       (test_a_path_into_a_field_a_provider_fills_is_refused) and, on a
       ``many`` spec, for the row field ``input_data`` fills or may fill
       (test_a_row_field_a_provider_fills_or_may_fill_is_refused).
    5. **A withheld name no call could then do without.** Withheld, the
       parameter is absent, so it is refused if the shape check demands it -
       required and declaring no default, read as dispatch relaxes a
       ``partial`` spec, whose Validator parameters it never demands - or, for
       a read, if the callable that receives it declares it with no default of
       its own: the selector of a selector spec or of a service spec's target,
       and the service for a service spec's ``reads``. Dispatch applies no
       declared default, so the callable's is the only one that answers, and
       a call without one is refused as missing, a client error no caller can
       fix. A Validator parameter is the shape check's alone. Each conjunct
       is held by its own test, named beside the guard. **A parameter an
       untyped provider's values reach is not refused here**: that
       provider may fill it on any call, so a call may do without the
       caller's value, and dispatch refuses one nobody filled where the
       provider's answer is merged
       (test_check_server_arguments_lets_a_read_an_untyped_provider_reaches_be_withheld,
       test_check_server_arguments_lets_a_field_an_untyped_input_data_reaches_be_withheld).
       Less a read a provider requires itself, by name with no default: no
       provider is handed another's answer, so only the caller can send it,
       and withholding it is refused
       (test_check_server_arguments_refuses_withholding_a_read_a_provider_requires).
       A typed provider's keys, filled or declinable, were refused by rule 4.
       **A path is the shape check's alone**, demanded where its field is
       required and declares no default, however optional the parameter around
       it: a caller sending that parameter would be refused every time
       (test_a_required_field_with_no_default_cannot_be_withheld,
       test_a_provider_that_may_fill_the_parent_does_not_supply_the_field).
       A row field an untyped ``input_data`` may fill is not demanded
       (test_nor_can_one_in_a_row_unless_a_provider_may_fill_it).
    6. **A path to a field a choice of a parameter around it holds**: the
       schema would still offer the field in that choice, and the value left
       once it is dropped is not the choice the caller sent
       (test_a_field_a_choice_around_it_holds_cannot_be_withheld).
    7. **A bound value its parameter refuses**, checked as the shape check
       checks it, so a server value in its Python form - a ``uuid.UUID``, a
       ``date``, a ``Decimal`` - for a parameter that takes the wire's string
       fails here rather than on every call. Held by
       test_a_bound_value_its_parameter_refuses_fails_at_construction.

    **Describe-time**: wherever it is called - where a transport is built,
    or where one checks a binding again against the seeds a single call
    adds - it reads the spec as it declares itself to no call, handing a
    Validator that declares ``call_context`` ``None``
    (test_describe_time_readers_hand_none). So a name such a Validator
    declares only to a call is refused here by rule 1
    (test_a_name_a_validator_declares_only_to_a_call_is_undeclared): declare
    the field to no call too, and each call's
    [`apply_server_arguments`][django_service_specs.dispatch.apply_server_arguments.apply_server_arguments],
    handed that call's dict, checks the value against what the call declares.

    Raises:
        ImproperlyConfigured: the first check that finds anything.
    """
    spec = kernel_spec(spec)
    parameters = spec.parameters()
    names = server.names()
    label = server_arguments_label(spec)
    top = parameters.names()
    paths = {name: name.split(".") for name in server.withheld - top}
    undeclared = sorted(
        (server.values.keys() - top)
        | {name for name, path in paths.items() if _declared_at(parameters, path) is None}
    )
    if undeclared:
        raise ImproperlyConfigured(
            f"{label}: ServerArguments names {', '.join(undeclared)}, which the spec does not "
            f"declare. Each name is a top-level parameter of the {type(spec).__name__}, or, "
            "withheld, the dotted path of a field declared inside one: declare it, or leave it "
            "out."
        )
    both = sorted(server.values.keys() & server.withheld)
    if both:
        raise ImproperlyConfigured(
            f"{label}: ServerArguments has {', '.join(both)} both bound and withheld: a bound "
            "name takes the server's value and a withheld one takes none, so name each once."
        )
    covered = sorted(
        name
        for name, path in paths.items()
        if any(".".join(path[:depth]) in names for depth in range(1, len(path)))
    )
    if covered:
        raise ImproperlyConfigured(
            f"{label}: ServerArguments names {', '.join(covered)}, which another of its names "
            "already covers: a bound or withheld name takes everything inside it from the "
            "caller, so drop the path."
        )
    tops = {name: paths[name][0] if name in paths else name for name in names}
    seated, taken = split_seed_named(spec, parameters, pool_seeds)
    refused = sorted(name for name in names if tops[name] in taken)
    if refused:
        raise ImproperlyConfigured(
            f"{label}: ServerArguments names {', '.join(refused)}, which a registered pool seed "
            "occupies; dispatch refuses a spec declaring a parameter there, so rename the "
            f"parameter.{_call_hint({tops[name] for name in refused}, pool_seeds)}"
        )
    filled = sorted(name for name in names if tops[name] in seated)
    if filled:
        raise ImproperlyConfigured(
            f"{label}: ServerArguments names {', '.join(filled)}, a reflected read which a "
            "registered pool seed fills on every call, so binding or withholding it would do "
            "nothing. Leave the name to the seed."
            f"{_call_hint({tops[name] for name in filled}, pool_seeds)}"
        )
    fillable = _provider_names(spec)
    in_rows, relaxed_in_rows = _row_reach(spec)
    provided = sorted(
        name
        for name in names
        if tops[name] in fillable or ".".join(paths.get(name, ())[:2]) in in_rows
    )
    if provided:
        raise ImproperlyConfigured(
            f"{label}: ServerArguments names {', '.join(provided)}, which a provider is "
            "annotated to fill or may fill: its answer outranks every other on a call where it "
            "gives one, so the binding could not be relied on. Leave the name to the provider."
        )
    receivers = _read_receivers(spec)
    reached = provider_reached(spec)
    relaxed = relax_partial(spec, parameters)
    unfillable = [
        parameter.name
        for parameter in relaxed
        if parameter.name in server.withheld
        and parameter.name not in reached
        and (
            (parameter.required and parameter.default is UNSET)
            or _lacks_default(receivers.get(parameter.name), parameter.name)
        )
    ]
    for name in paths.keys() - relaxed_in_rows:
        inside = cast(Parameter, _declared_at(relaxed, paths[name]))
        if inside.required and inside.default is UNSET:
            unfillable.append(name)
    if unfillable:
        raise ImproperlyConfigured(
            f"{label}: ServerArguments withholds {', '.join(sorted(unfillable))}, which no call "
            "could then do without: the shape check demands a required parameter with no "
            "declared default, and a callable declaring a read with no default of its own is "
            "refused it as missing. Bind a top-level parameter's value instead, or give the "
            "parameter a default."
        )
    chosen = sorted(name for name, path in paths.items() if _in_a_choice(parameters, path))
    if chosen:
        raise ImproperlyConfigured(
            f"{label}: ServerArguments withholds {', '.join(chosen)}, which a choice of a "
            "parameter around it holds: the schema would still offer the field in that choice, "
            "and the value left once it is dropped is not the choice the caller sent. Take the "
            "field out of the choices, or withhold the whole parameter."
        )
    checked_server_values(spec, parameters, server.values)


def _declared_at(parameters: Parameters, path: Sequence[str]) -> Parameter | None:
    """The parameter ``path`` names inside ``parameters``, a list crossed to its rows."""
    *parents, name = path
    level: Parameters | None = parameters
    for parent in parents:
        found = level.get(parent)
        level = found.nested if found is not None else None
        if level is None:
            return None
    return level.get(name)


def _in_a_choice(parameters: Parameters, path: Sequence[str]) -> bool:
    """Whether a choice of any parameter ``path`` goes through holds the field it names."""
    return any(
        without_path(choice, path[depth:]) is not choice
        for depth in range(1, len(path))
        for choice in cast(Parameter, _declared_at(parameters, path[:depth])).choices or ()
    )


def _row_reach(spec: ServiceSpec | SelectorSpec) -> tuple[frozenset[str], frozenset[str]]:
    """The paths of a ``many`` spec's row fields ``input_data`` may fill: named by it, and all."""
    if not (isinstance(spec, ServiceSpec) and spec.many):
        return frozenset(), frozenset()
    fields = validator_parameters(cast(Validator, spec.validator), call_context=None)
    reached = frozenset(
        f"{spec.many_argument}.{name}" for name in reach(spec.input_data, fields)[1]
    )
    return (frozenset() if provider_keys(spec.input_data) is None else reached), reached


def _provider_names(spec: ServiceSpec | SelectorSpec) -> frozenset[str]:
    """Every key a typed provider of ``spec`` fills or may decline, less its namesakes."""
    found: set[str] = set()
    for provider, namesakes in namesaked_providers(spec):
        keys = provider_keys(provider)
        if keys is not None:
            found |= (keys.filled | keys.declinable) - namesakes
    return frozenset(found)


def _read_receivers(spec: ServiceSpec | SelectorSpec) -> dict[str, Callable[..., Any]]:
    """Each read's name, and the callable a call hands it to."""
    if isinstance(spec, SelectorSpec):
        return dict.fromkeys(spec.reads.names(), spec.selector)
    receivers = dict.fromkeys(spec.reads.names(), spec.service)
    target = spec.target_selector_spec()
    if target is not None:
        receivers.update(dict.fromkeys(target.reads.names(), target.selector))
    return receivers


def _lacks_default(fn: Callable[..., Any] | None, name: str) -> bool:
    """Whether ``fn`` declares ``name`` with no default, so a call leaving it out is refused."""
    if fn is None:
        return False
    declared = inspect.signature(fn).parameters.get(name)
    return declared is not None and declared.default is inspect.Parameter.empty


def _call_hint(names: set[str], pool_seeds: PoolSeeds) -> str:
    """The note that a name no seed registers is the call's own, as dispatch's refusal adds it."""
    if names <= pool_seeds.names:
        return ""
    return CALL_SEEDS_NOTE

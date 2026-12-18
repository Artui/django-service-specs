from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from django.core.exceptions import ImproperlyConfigured

from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.route_captures import route_captures
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource


def check_sources(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    *,
    captures: Iterable[str] = (),
    mapped: Mapping[str, str | None] | None = None,
    server_owned: Iterable[str] = (),
    reserved: Iterable[str] = (),
    call_context: dict[str, Any] | None = None,
) -> None:
    """Refuse, where a mount registers ``spec``, a name the mount would give two sources.

    Rules P1 to P3 of [where an argument comes from](argument-sources.md),
    against what only the mount knows: ``captures``, the names its route
    captures under the names they fill, and ``mapped``, its renaming of them,
    as [`route_captures`][django_service_specs.specs.route_captures.route_captures]
    reads both; ``server_owned``, the names the mount fills from the server (its
    ``server_arguments``, and
    [`server_owned_keys`][django_service_specs.specs.server_owned_keys.server_owned_keys]
    where it lays those too); and ``reserved``, the mount's own options, such
    as a page size or an output flag. A clash it finds would otherwise be
    settled on every call, silently, so it is refused once, here, in the
    ``check_seeds`` style: every refusal named in one ``ImproperlyConfigured``,
    each offender in a sorted list such as ``['owner']``. Nothing runs.

    1. **A capture that is an argument and a server-owned name** (P1, P3):
       the route is the host's, and it may not contradict the host's own
       binding. Drop the capture with ``mapped={name: None}``.
    2. **A context argument named like a server-owned name** (P1, P6): the
       server would replace the caller's scope on every call.
    3. **A parameter, or a Validator field, named like one of** ``reserved``
       (P2): the mount reads that name itself, so no caller could send it.
    4. ``route_captures``' own refusals: a capture onto a ``many`` spec's
       list, or ``mapped`` onto a Validator field.

    Raises:
        ImproperlyConfigured: any of the four.
    """
    spec = kernel_spec(spec)
    owned = frozenset(server_owned)
    problems: list[str] = []
    try:
        arguments, _ = route_captures(spec, captures, mapped=mapped, call_context=call_context)
    except ImproperlyConfigured as refused:
        problems.append(str(refused))
        arguments = frozenset[str]()
    if taken := sorted(arguments & owned):
        problems.append(
            f"The route captures {taken}, which the server fills. Drop each capture, "
            "mapping it to None, or stop filling the name from the server."
        )
    context = spec.context_arguments
    if context is not None and (taken := sorted(context.parameters.names() & owned)):
        problems.append(
            f"The context arguments {taken} are names the server fills, so the server would "
            "replace the caller's scope on every call. Rename the argument."
        )
    names = spec.parameters(call_context=call_context).names()
    if taken := sorted(names & frozenset(reserved)):
        problems.append(
            f"The spec declares {taken}, which this mount reads as its own options, so no "
            "caller could send them. Rename the parameter."
        )
    if problems:
        raise ImproperlyConfigured(" ".join(problems))

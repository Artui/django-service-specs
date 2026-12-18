from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from django.utils.translation import gettext

from django_service_specs.parameters.coded_message import CodedMessage
from django_service_specs.parameters.coerce_flat import coerce_flat
from django_service_specs.parameters.conflicting_arguments import ConflictingArguments
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.parameters import Parameters
from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.route_captures import route_captures
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource


def merge_sources(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    *,
    route: Mapping[str, Any],
    sent: Mapping[str, Any],
    server_owned: Iterable[str] = (),
    flat: bool = False,
    call_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The caller's arguments for one call of ``spec``, merged from its route and what it sent.

    An HTTP edge reads its own wire and hands the two sources it found:
    ``route``, the URL's captures under the names they fill (``view.kwargs``,
    after the edge's own renaming), and ``sent``, what the caller sent in the
    query or the body, as the edge reads it and **before** it lays the route
    over it, since the caller's value is what rule P4 compares. Which of the
    query and the body ``sent`` holds is the edge's: the rules leave a write's
    target reads where each mount reads them today. ``server_owned`` names the
    values the server fills (``server_arguments``, a provider's keys, a seed):
    the edge lays those values itself afterwards, through
    [`apply_server_arguments`][django_service_specs.dispatch.apply_server_arguments.apply_server_arguments]
    or its provider. The rules, from [where an argument comes from](argument-sources.md):

    - **P3, the server outranks the caller, silently**: ``sent``'s value of a
      ``server_owned`` name is dropped, and so is a capture of one, unseen.
    - **P5, a capture no parameter declares is no argument**: it stays on
      ``view.kwargs`` for a provider to read, and is not in the answer.
      A capture named like a Validator field is a namesake, as
      [`route_captures`][django_service_specs.specs.route_captures.route_captures]
      reads it: no argument either, and unseen by the field, which is the
      body's whatever the capture holds, since a converter's value and the
      field's live apart (a hashid route hands ``42`` where the field reads
      ``"h42"``).
    - **P4, the route names the resource**: where a capture that is an
      argument and ``sent`` hold the same name, the two must agree once each is
      read as the parameter's type (``"3"`` and ``3`` agree for an integer),
      else
      [`ConflictingArguments`][django_service_specs.parameters.conflicting_arguments.ConflictingArguments]
      names every one that differs. A value that cannot be read as the type
      differs.

    The answer is ``sent`` less the server's names, with each capture that is
    an argument laid over it, read through
    [`coerce_flat`][django_service_specs.parameters.coerce_flat.coerce_flat]
    since a path segment with no converter is a string. With ``flat=False``,
    for a JSON body, nothing else of ``sent`` is coerced or checked here: that
    stays the shape check's. With ``flat=True``, for a query string or a form,
    ``sent`` and the captures are coerced in one call, so a malformed capture
    and a malformed sent value come back in one refusal. Either way the edge
    merges **before** it coerces ``sent`` itself, since a value coerced
    first is compared as the edge read it.

    Raises:
        ConflictingArguments: a capture and ``sent`` differ at a name.
        InvalidArguments: a capture that is an argument, or with ``flat`` a
            sent value, cannot be read as its parameter's type, from
            ``coerce_flat``.
        ImproperlyConfigured: a capture names a ``many`` spec's list, from
            ``route_captures``.
    """
    spec = kernel_spec(spec)
    owned = frozenset(server_owned)
    arguments = route_captures(spec, route, call_context=call_context)[0] - owned
    caller = {name: value for name, value in sent.items() if name not in owned}
    parameters = spec.parameters(call_context=call_context)
    differ = sorted(
        name
        for name in arguments
        if name in caller and not _agree(parameters, name, route[name], caller[name])
    )
    if differ:
        message = gettext("This differs from the value the route gives it.")
        raise ConflictingArguments(
            {name: [CodedMessage(message, code="conflict")] for name in differ}
        )
    captured = {name: route[name] for name in arguments}
    if flat:
        return coerce_flat(parameters, {**caller, **captured})
    return {**caller, **coerce_flat(parameters, captured)}


def _agree(parameters: Parameters, name: str, captured: Any, sent: Any) -> bool:
    """Whether a capture and a sent value are one value, each read as its parameter's type."""
    if captured == sent:
        return True
    try:
        return coerce_flat(parameters, {name: captured}) == coerce_flat(parameters, {name: sent})
    except InvalidArguments:
        return False

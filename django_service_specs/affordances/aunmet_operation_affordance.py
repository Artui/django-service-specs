from __future__ import annotations

from typing import Any

from asgiref.sync import sync_to_async

from django_service_specs.affordances.operation_affordances import operation_affordances
from django_service_specs.affordances.unmet_operation_affordance import (
    unmet_operation_affordance,
)
from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource
from django_service_specs.types.affordance import Affordance


async def aunmet_operation_affordance(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    pool: dict[str, Any],
    *,
    reserved: frozenset[str],
    call_context: dict[str, Any] | None = None,
) -> Affordance | None:
    """Same as
    [`unmet_operation_affordance`][django_service_specs.affordances.unmet_operation_affordance.unmet_operation_affordance],
    for an async caller.

    For a transport building its list of operations on an event loop: an MCP
    server answering a tool list, an agent assembling its next step's tools.
    It gives the sync function's answer for the same arguments, and ``reserved=``
    is required here as there: pass the mount's ``pool_seeds.reserved``.

    A callable condition is user code and may query, so the conditions are
    answered in **one** ``sync_to_async(thread_sensitive=True)`` hop, as
    dispatch's async path runs every sync concept. A spec with nothing to ask
    at list time - nothing in
    [`operation_affordances`][django_service_specs.affordances.operation_affordances.operation_affordances],
    which is every ``SelectorSpec`` and every spec declaring only conditions on
    the row - returns ``None`` before the hop: a transport asks this for every
    operation it lists, and most declare nothing. ``spec`` may be a
    [`SpecSource`][django_service_specs.specs.spec_source.SpecSource], read as
    the spec it compiles to. On a spec declaring ``context_arguments`` a
    condition naming anything but ``user``, ``progress`` or ``impersonator``, or taking ``**kwargs``
    where ``reserved`` holds a seed beyond those, is skipped here as there, and
    dispatch enforces it at the call
    (test_a_condition_on_a_context_no_arguments_built_is_skipped_here_too).

    A caller that must release a connection a condition opens - a long-lived
    agent run, a worker with its own event loop - makes its own hop instead,
    calls ``unmet_operation_affordance`` inside it, and releases the connection
    in that same hop.
    """
    compiled = kernel_spec(spec)
    if not operation_affordances(compiled):
        return None
    return await sync_to_async(unmet_operation_affordance, thread_sensitive=True)(
        compiled, pool, reserved=reserved, call_context=call_context
    )

from __future__ import annotations

from typing import Any

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.utils import formatted_unit
from django_service_specs.types.field_audience import FieldAudience


def raw_values_schema(projection: AudienceProjection) -> dict[str, Any] | None:
    """The JSON Schema of the ``raw_values`` argument, or ``None`` where it is not offered.

    For a transport to add to a tool's input schema under
    [`RAW_VALUES_ARGUMENT`][django_service_specs.types.raw_values_argument.RAW_VALUES_ARGUMENT],
    optional, so every transport describes it the same:

    ```json
    {
      "type": "boolean",
      "description": "Send true to add, ... Fields it changes: price (US dollars); lines.net."
    }
    ```

    The description says when to ask, then names each field that opted in,
    with its formatter's ``description``, which is where a formatter says its
    unit. A nested field is named by its path, through an array as through an
    object. The units are here because a model is not normally shown a tool's
    output schema. A field that cannot be reached is not named: see
    [`offers_raw_values`][django_service_specs.output.audience_projection.AudienceProjection.offers_raw_values].
    """
    fields = _opted_in(projection, "")
    if not fields:
        return None
    return {
        "type": "boolean",
        "description": (
            "Send true to add, average, sort or chart the fields below, or to bind a widget to "
            "them: this call then returns them without formatting. Leave it out to read them. "
            f"Fields it changes: {'; '.join(fields)}."
        ),
    }


def _opted_in(projection: AudienceProjection, path: str) -> list[str]:
    """Each reachable field that opted in, by path and unit; a parent before what is under it."""
    named: list[str] = []
    below: list[str] = []
    for name in dict.fromkeys([*projection.fields, *projection.nested]):
        if projection.audience(name) is FieldAudience.HIDDEN:
            continue
        formatter = projection.formatter(name)
        if formatter is not None:
            if not formatter.raw_on_request:
                continue
            unit = formatted_unit(formatter)
            named.append(f"{path}{name} ({unit})" if unit else f"{path}{name}")
        if name in projection.nested:
            below += _opted_in(projection.nested[name], f"{path}{name}.")
    return named + below

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.value_formatter import ValueFormatter


def choice_display(value: Any, labels: Mapping[Any, str]) -> str | None:
    """The display ``labels`` give ``value``, matching as JSON Schema compares values."""
    for labelled, display in labels.items():
        if labelled == value and isinstance(labelled, bool) is isinstance(value, bool):
            return display
    return None


def formatted_unit(formatter: ValueFormatter) -> str | None:
    """What ``formatter`` says of the value it formats, its unit usually, with no full stop."""
    described = (formatter.schema or {}).get("description")
    return str(described).rstrip(".") if described else None


def named_row(payload: Any, projection: AudienceProjection) -> dict[str, Any] | None:
    """A named tuple's values by field name, or ``None`` where ``projection`` knows no field."""
    if not isinstance(payload, tuple):
        return None
    names = getattr(payload, "_fields", ())
    known = {*projection.fields, *projection.nested, *projection.choice_labels}
    return None if known.isdisjoint(names) else dict(zip(names, payload, strict=True))


def hiding_outer(child: AudienceProjection, outer: AudienceProjection) -> AudienceProjection:
    """``child``, also hiding at every depth what ``outer`` hides and ``child`` does not mark."""
    hidden = {name: m for name, m in outer.fields.items() if m.audience is FieldAudience.HIDDEN}
    nested = {
        name: hiding_outer(child.nested.get(name, AudienceProjection()), inner)
        for name, inner in outer.nested.items()
    }
    return replace(child, fields={**hidden, **child.fields}, nested={**child.nested, **nested})

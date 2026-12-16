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
    known = (projection.fields, projection.nested, projection.choice_labels)
    if not any(name in declared for declared in known for name in names):
        return None
    return dict(zip(names, payload, strict=True))


def within_outer(child: AudienceProjection, outer: AudienceProjection) -> AudienceProjection:
    """``child``, with what ``outer`` hides or may mask in every field ``child`` does not mark."""
    concealed = {name: marking for name, marking in outer.fields.items() if _conceals(outer, name)}
    nested = {
        name: within_outer(child.nested.get(name, AudienceProjection()), inner)
        for name, inner in outer.nested.items()
    }
    return replace(child, fields={**concealed, **child.fields}, nested={**child.nested, **nested})


def _conceals(projection: AudienceProjection, name: str) -> bool:
    """Whether ``name`` is hidden, or formatted with no leave to show the value raw."""
    formatter = projection.formatter(name)
    return projection.audience(name) is FieldAudience.HIDDEN or (
        formatter is not None and not formatter.raw_on_request
    )

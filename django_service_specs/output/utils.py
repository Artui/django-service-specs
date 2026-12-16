from __future__ import annotations

from collections.abc import Mapping
from typing import Any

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

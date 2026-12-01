from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def choice_display(value: Any, labels: Mapping[Any, str]) -> str | None:
    """The display ``labels`` give ``value``, matching as JSON Schema compares values."""
    for labelled, display in labels.items():
        if labelled == value and isinstance(labelled, bool) is isinstance(value, bool):
            return display
    return None

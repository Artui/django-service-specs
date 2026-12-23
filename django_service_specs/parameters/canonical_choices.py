from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any


def canonical_choices(
    fmt: str | None, pairs: Iterable[tuple[Any, Any]]
) -> tuple[tuple[Any, Any], ...]:
    """The ``pairs`` of each choice, in the spelling a value of ``fmt`` is handed on in."""
    kept: list[tuple[Any, Any]] = []
    seen: set[str] = set()
    for choice, paired in pairs:
        canonical = _uuid_spelling(fmt, choice)
        if canonical is None:
            kept.append((choice, paired))
        elif canonical not in seen:
            seen.add(canonical)
            kept.append((canonical, paired))
    return tuple(kept)


def _uuid_spelling(fmt: str | None, choice: Any) -> str | None:
    """The canonical spelling of a ``uuid`` choice, or ``None`` for one this leaves as listed."""
    if fmt != "uuid" or not isinstance(choice, str):
        return None
    try:
        return str(uuid.UUID(choice))
    except ValueError:
        return None

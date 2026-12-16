from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.utils import choice_display, named_row
from django_service_specs.types.field_audience import FieldAudience


def spoken_choices(payload: Any, projection: AudienceProjection) -> Any:
    """Replace each choice's stored value with its display, for a person to read.

    [`project_payload`][django_service_specs.output.project_payload.project_payload]
    keeps a choice's stored value, because a model sends back what it reads. A
    transport whose reader is a person, a rendered page, calls this on what
    ``project_payload`` returned, so ``PENDING_REVIEW`` is shown as "Awaiting
    review". Never on a payload an agent reads: the display is not an input any
    tool accepts.

    Reads ``projection.choice_labels`` at every depth its ``nested`` children
    reach. A value with no display, one since removed from the choices among
    them, is left as it is, and an array of choices is spoken member by member.
    A ``HANDLE`` keeps its value, being another tool's input, and so does a
    formatted field, whose formatter has already decided what it shows. A tuple
    is read as ``project_payload`` reads one: as a list, or a named tuple with a
    field the projection knows as an object. ``project_payload`` has already made
    such a row an object, and what a field the projection does not know holds in
    an object is left as it is. Any other payload that is not an object is
    returned as it is.
    Never modifies ``payload``.
    """
    if projection.is_empty():
        return payload
    return _speak(payload, projection)


def _speak(payload: Any, projection: AudienceProjection) -> Any:
    row = named_row(payload, projection)
    if row is None and isinstance(payload, (list, tuple)):
        return [_speak(item, projection) for item in payload]
    if row is None and not isinstance(payload, Mapping):
        return payload
    spoken: dict[str, Any] = {}
    for key, value in (payload if row is None else row).items():
        child = projection.nested.get(key)
        if projection.formatter(key) is not None:
            spoken[key] = value
        elif child is not None:
            spoken[key] = _speak(value, child)
        elif (
            projection.audience(key) is not FieldAudience.HANDLE and key in projection.choice_labels
        ):
            spoken[key] = _display(value, projection.choice_labels[key])
        else:
            spoken[key] = value if row is None else _speak(value, projection)
    return spoken


def _display(value: Any, labels: Mapping[Any, str]) -> Any:
    """The display for a choice, member by member for a collection, or the value unchanged."""
    if isinstance(value, list | tuple | set | frozenset):
        return [_display(member, labels) for member in value]
    display = choice_display(value, labels)
    return value if display is None else display

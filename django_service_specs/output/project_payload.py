from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.utils import named_row, within_outer
from django_service_specs.types.field_audience import FieldAudience

_Merged = dict[tuple[int, str], AudienceProjection]
"""Nested projections merged with their outer one, by the outer one's ``id`` and the field."""


def project_payload(payload: Any, projection: AudienceProjection) -> Any:
    """Drop plumbing and format values, at any depth.

    Two changes, each driven by the declaration that shapes the schema in
    [`annotate_output_schema`][django_service_specs.output.annotate_output_schema.annotate_output_schema],
    so the two cannot disagree:

    - fields marked ``HIDDEN`` are **removed**. Removed rather than moved under
      some reserved key: a payload a model reads is read in full either way, so
      moving a field costs its keys again and hides nothing. What an agent must
      never use should not be there.
    - a field whose marking carries a
      [`ValueFormatter`][django_service_specs.types.value_formatter.ValueFormatter]
      is rendered through it: a date-time read as a local date-time rather
      than raw ISO-8601, an amount with its currency. It wins over a nested
      output's projection, being the transform an author wrote by hand. **Not**
      on a ``HANDLE``, which another tool takes as input, and a null is never
      formatted.

    A choice keeps its **stored value**, so what a model reads it can send
    back to a tool whose input takes the same choices; the display travels in
    the schema, as each value's ``title``.

    A tuple of objects is projected as a list of them is, and comes back as a
    list. A named tuple with a field the projection knows, one marked, nested or
    with labelled choices, is a row: it comes back as an object keyed by field
    name, and what a field the projection does not know holds is projected as
    the row is, so rows inside it lose their hidden fields too. A named tuple
    with no such field, a page of rows say, is projected as a list.

    A page whose field shares its name with a nested output of its rows reads
    as a row. So inside a named tuple, a field a nested output does not mark is
    also dropped where the outer output hides that name, and formatted where the
    outer output formats it, unless that formatter declares ``raw_on_request``.
    The cost is a real row's nested field of the same name: it is dropped
    though the schema lists it, or sent formatted though the schema gives its
    plain type, which a client that validates may reject. To avoid that, mark
    the field in the nested output, or return the row as a dict. A
    formatter reached this way, the outer output's on the shared field or a
    nested output's on a field of its own, is handed its value as it is, as it
    is for a dict, so one that writes out its whole input writes out what the
    page's rows hide.

    Any other payload that is not an object is returned as it is, and so is
    every key of an object the projection has nothing to say about, including
    one a transport added beside the declared fields.

    Apply this where a payload becomes an agent's **answer**, not where it
    feeds the next step of a chain, which still needs the handles. Never
    modifies ``payload``.
    """
    if projection.is_empty():
        return payload
    return _project(payload, projection, {})


def _project(payload: Any, projection: AudienceProjection, merged: _Merged) -> Any:
    # Declared beats derived, deliberately, not by whichever branch is reached first.
    row = named_row(payload, projection)
    if row is None and isinstance(payload, (list, tuple)):
        return [_project(item, projection, merged) for item in payload]
    if row is None and not isinstance(payload, Mapping):
        return payload
    projected: dict[str, Any] = {}
    for key, value in (payload if row is None else row).items():
        audience = projection.audience(key)
        if audience is FieldAudience.HIDDEN:
            continue
        formatter = projection.formatter(key)
        child = projection.nested.get(key)
        if formatter is not None:
            projected[key] = formatter.apply(value)
        elif child is not None:
            if row is not None:
                at = (id(projection), key)
                child = merged[at] = merged.get(at) or within_outer(child, projection)
            projected[key] = _project(value, child, merged)
        else:
            projected[key] = value if row is None else _project(value, projection, merged)
    return projected

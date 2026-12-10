from __future__ import annotations

from typing import Final

from django_service_specs.affordances.affordances_key import AFFORDANCES_KEY
from django_service_specs.affordances.utils import rendered_affordances
from django_service_specs.dispatch.audience_projection_for_spec import audience_projection_for_spec
from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.output import OutputField
from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource
from django_service_specs.types.field_audience import FieldAudience

_FORMAT_KINDS: Final = {"date-time": "moment", "date": "moment", "duration": "duration"}


def output_field_roles(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    *,
    projection: AudienceProjection | None = None,
) -> dict[str, dict[str, str]]:
    """What each field of one presented row is for: its role, and the kind of value it holds.

    ```python
    output_field_roles(invoices)
    # {"id": {"role": "handle"}, "number": {"role": "label"},
    #  "due_at": {"role": "content", "kind": "moment"}}
    ```

    Read off the same
    [`AudienceProjection`][django_service_specs.output.audience_projection.AudienceProjection]
    the payload goes through, so a display that lays a row out by these roles
    describes the fields the payload carries. ``projection`` defaults to
    [`audience_projection_for_spec`][django_service_specs.dispatch.audience_projection_for_spec.audience_projection_for_spec]
    of ``spec``; a transport that registered the spec with overrides passes
    the projection it holds.

    ``role`` is a [`FieldAudience`][django_service_specs.types.field_audience.FieldAudience]
    value, ``label`` or ``handle``, or ``content`` for a field with a kind.
    ``kind`` comes from the field's
    [`ValueFormatter`][django_service_specs.types.value_formatter.ValueFormatter]'s
    ``kind`` when one formats it, and otherwise from its declared ``format``:
    ``date-time`` and ``date`` are a ``moment``, ``duration`` a ``duration``.
    A formatted field without a kind has none, since what it holds is
    the formatter's string, not the format it was declared with. A handle has
    no kind, as it is never formatted.

    A spec that presents affordances adds an ``affordances`` object to each
    row, and that key is a ``handle``: it says what may be called on the row,
    not what the row holds, so a display leaves it out as it leaves out the
    other handles. A spec presenting none has no such entry.

    Only a row's top level is described: for a list, one item's. A hidden
    field, and a content field with no kind, are left out, so a spec with
    nothing marked, no ``date``, ``date-time`` or ``duration`` field and no
    affordances returns ``{}``, and so does a spec with no output. The model-facing
    schema is not touched: this is for a display, beside it.
    """
    compiled = kernel_spec(spec)
    output = compiled.output()
    if output is None:
        return {}
    resolved = projection if projection is not None else audience_projection_for_spec(spec)
    roles: dict[str, dict[str, str]] = {}
    for field in output:
        audience = resolved.audience(field.name)
        if audience is FieldAudience.HIDDEN:
            continue
        kind = None if audience is FieldAudience.HANDLE else _kind(field, resolved)
        if audience is FieldAudience.CONTENT and kind is None:
            continue
        roles[field.name] = (
            {"role": audience.value} if kind is None else {"role": audience.value, "kind": kind}
        )
    if rendered_affordances(compiled) is not None:
        roles[AFFORDANCES_KEY] = {"role": FieldAudience.HANDLE.value}
    return roles


def _kind(field: OutputField, projection: AudienceProjection) -> str | None:
    """The formatter's kind for a formatted field, else the one its ``format`` names."""
    formatter = projection.formatter(field.name)
    if formatter is not None:
        return formatter.kind
    return _FORMAT_KINDS.get(field.format)

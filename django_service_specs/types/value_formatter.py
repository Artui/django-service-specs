from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final, Literal

from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from django_service_specs.types.utils import parse_iso_duration

_JSON_TYPES: Final = ("string", "number", "integer", "boolean")
"""What a formatter may declare it produces.

Scalars only, and the omission of ``array`` and ``object`` is deliberate. A
container is described by the schema of its members, and ``schema`` cannot
carry member schemas by design, so a formatter producing one could only ever
advertise ``{"type": "object"}``, which is true and tells a reader nothing.
The transforms this exists for - a formatted timestamp, money with its
currency, a duration, a quantity with its unit - all produce scalars.
"""

_TIMESTAMP_FORMAT: Final = "%d %b %Y %H:%M"
"""Day-month-year, so no reader has to guess which of the first two numbers is
the month. ``strftime`` codes rather than Django's own format characters: the
value reaching a formatter is what the presenter returned, which for a
date-time is usually its ISO-8601 string, so the standard library's parse and
format pair is the one that round-trips it.
"""

_EXAMPLE_MOMENT: Final = datetime(2026, 1, 31, 14, 5, 9)
"""The instant every ``timestamp()`` example is rendered from.

A day past the twelfth and an hour past noon, so an example distinguishes
day-first from month-first and 24-hour from 12-hour. Naive on purpose: an
example is a shape, and a zone in it would read as a promise about which zone
the field is rendered in, which is exactly what this refuses to claim.
"""

_EXAMPLE_DURATION: Final = timedelta(hours=1, minutes=30)
"""The span every ``duration()`` example is rendered from."""

_DURATION_UNITS: Final = ((86400, "d"), (3600, "h"), (60, "m"))
"""Seconds per unit, largest first, for the units above a second."""


@dataclass(frozen=True, slots=True)
class ValueFormatter:
    """One field's value, transformed for an agent audience, plus what that yields.

    Attached to a
    [`FieldMarking`][django_service_specs.output.field_marking.FieldMarking]
    and applied by the same walk that drops hidden fields, on both sides at
    once:
    [`project_payload`][django_service_specs.output.project_payload.project_payload]
    gives the payload ``render``'s result, and
    [`annotate_output_schema`][django_service_specs.output.annotate_output_schema.annotate_output_schema]
    gives the schema ``produces`` and ``schema``, from this one declaration.

    **This is generic on purpose.** A formatted local timestamp is the case
    that asked for it, and building that alone would have left two hard-coded,
    type-specific value transforms where there was one. Money with its
    currency, a duration, a percentage and a quantity with its unit are all
    visible from this same spot; adding them one at a time is how a small
    marking type becomes a switch statement.
    [`timestamp`][django_service_specs.types.value_formatter.ValueFormatter.timestamp]
    and
    [`duration`][django_service_specs.types.value_formatter.ValueFormatter.duration]
    are named constructors over the mechanism rather than branches inside it.

    Money has none, on purpose: which currency, which symbol and how many
    places are a host's to say, so a host writes its own formatter, as here.

    ```python
    money = ValueFormatter(
        lambda amount: f"EUR {amount}",
        produces="string",
        schema={"examples": ["EUR 1240.00"]},
        kind="amount",
    )
    ```

    **The declaration carries what it produces, and the kernel writes that
    into the schema.** A choice's ``title`` cannot lie, because both sides are
    derived from the same choices; a caller-supplied ``render`` can, so the
    type is declared next to it rather than inferred or left to a fragment.
    ``schema`` merges *over* the written type for ``description``,
    ``examples`` or ``format``, and is refused if it names ``type``: a
    formatter that could contradict its own advertisement would put the
    divergence between schema and payload that the projection exists to
    prevent back inside a single declaration.

    Naming the type without describing the string it produces was the other
    rejected shape: what a formatted field looks like is most of what makes it
    discoverable, so both halves are here.

    Nothing checks ``render``'s *result* when it runs. ``produces`` is a
    promise the author makes once, not a per-value assertion: the guarantee is
    that a renderer cannot advertise one thing and declare another, not that a
    misdeclared renderer is caught mid-call.

    Raises:
        django.core.exceptions.ImproperlyConfigured: ``produces`` is not one
            of JSON's scalar types, or ``schema`` names ``type``.
    """

    render: Callable[[Any], Any]
    """The transform, applied to the presented value.

    Called with what the presenter returned, not with a model attribute: the
    projection runs after presenting, so a date-time a
    [`DataclassPresenter`][django_service_specs.adapters.dataclass.dataclass_presenter.DataclassPresenter]
    presented arrives as its ISO-8601 string, and a decimal as its string.
    Never called with ``None``; see
    [`apply`][django_service_specs.types.value_formatter.ValueFormatter.apply].
    """

    produces: Literal["string", "number", "integer", "boolean"]
    """The JSON type ``render`` returns. Written into the schema by the kernel."""

    schema: Mapping[str, Any] | None = None
    """Extra JSON Schema keywords, merged over the written type.

    For saying what the produced value *looks like*: ``description``,
    ``examples``, ``format``. May not contain ``type``.
    """

    kind: str | None = None
    """What the produced value is, for a display that lays it out, or ``None``.

    A free string: ``timestamp()`` sets ``moment`` and ``duration()``
    ``duration``, and a host's own formatter names its own, ``amount`` say.
    [`output_field_roles`][django_service_specs.dispatch.output_field_roles.output_field_roles]
    reports it; the schema never carries it, so the model-facing description
    of a field is the same with or without one.
    """

    raw_on_request: bool = False
    """Whether a call may ask for this field's value without the formatter.

    Off by default, for
    [`timestamp`][django_service_specs.types.value_formatter.ValueFormatter.timestamp]
    and [`duration`][django_service_specs.types.value_formatter.ValueFormatter.duration]
    too, because a formatter can also mask, and a coarse date can be on
    purpose. On, a transport offers the ``raw_values`` argument, and a call
    sending it is presented through
    [`AudienceProjection.raw`][django_service_specs.output.audience_projection.AudienceProjection.raw].

    **Opting in says this formatter's input may be shown as it is.** On an
    object or an array of them, a nested output's own projection then applies,
    and with none the whole value is sent. Say the unit in ``schema``'s
    ``description``: it is what a caller reading the raw value is told.
    """

    def __post_init__(self) -> None:
        if self.produces not in _JSON_TYPES:
            raise ImproperlyConfigured(
                f"ValueFormatter(produces={self.produces!r}) is not a JSON type. "
                f"Use one of {', '.join(_JSON_TYPES)}."
            )
        if self.schema is not None and "type" in self.schema:
            raise ImproperlyConfigured(
                "ValueFormatter(schema=...) may not set 'type' - produces= is what "
                "declares it, so a formatter cannot contradict its own advertisement. "
                f"Set produces={self.schema['type']!r} instead."
            )

    def apply(self, value: Any) -> Any:
        """``render(value)``, except that ``None`` passes straight through.

        A null is the absence of the value the formatter formats, and every
        transform would otherwise have to repeat the same guard: a nullable
        field is ordinary, and ``strftime`` on ``None`` raises. The schema
        keeps the null on its side as well, so a nullable field stays nullable
        once formatted.
        """
        return None if value is None else self.render(value)

    def json_schema(self) -> dict[str, Any]:
        """The declared type, with ``schema`` merged over it.

        ``type`` is written *last* on purpose. ``__post_init__`` already
        refuses a fragment that names it, so this can never be the thing that
        decides, and that is the point: the guarantee is structural as well as
        validated, rather than resting on a check somebody may one day relax.
        """
        return {**(self.schema or {}), "type": self.produces}

    @classmethod
    def timestamp(cls, fmt: str | None = None, *, raw_on_request: bool = False) -> ValueFormatter:
        """A date-time as a formatted local string, with an example of the shape.

        ```python
        OutputField(
            "due_at",
            "string",
            format="date-time",
            marking=FieldMarking(formatter=ValueFormatter.timestamp()),
        )
        ```

        **The zone is Django's active one, and there is no way to pass
        another.** It is what a per-tenant middleware calling
        ``timezone.activate()`` is already for, and a worker serving an agent
        activates the zone itself.

        **A callable zone is not merely unsupported, it is impossible.** A
        projection is built once, where a transport registers the spec, by
        [`audience_projection_for_spec`][django_service_specs.dispatch.audience_projection_for_spec.audience_projection_for_spec],
        and the schema it advertises is described then, before any request
        exists to describe. A per-request callable would therefore resolve
        differently on the two sides, which is the divergence between schema
        and payload that the projection exists to prevent. The schema says a
        formatted string and never names a zone, and that is what keeps it
        honest.

        ``fmt`` is a ``strftime`` format string and defaults to a day-first,
        24-hour rendering. The example in the schema is rendered from it, so
        it cannot drift from what the field actually carries.

        A bare date string is read as midnight, so a date can be formatted
        too: give it a ``fmt`` without a time, or the rendering invents one. A
        naive date-time, as a project with ``USE_TZ = False`` has, is already
        local and is formatted as it is. A value that is not a date-time, and a
        string that does not read as one, passes through unchanged, for the
        same reason an unrecognised choice value does: a stale or oddly-typed
        row should still be reported rather than fail the call. So is a string
        shaped like a date-time that names no real moment, the thirtieth of
        February say, which Django's parser refuses with a ``ValueError``: paging
        would otherwise turn one row's bad data into a failed page. Declaring this on a field that
        never carries a date is a
        misdeclaration nothing here can detect.

        ``raw_on_request`` lets a call ask for the stored value instead.
        """

        resolved = fmt or _TIMESTAMP_FORMAT

        def render(value: Any) -> Any:
            return _local_datetime(value, resolved)

        example = {"examples": [_EXAMPLE_MOMENT.strftime(resolved)]}
        return cls(render, "string", example, kind="moment", raw_on_request=raw_on_request)

    @classmethod
    def duration(cls, *, raw_on_request: bool = False) -> ValueFormatter:
        """A duration as a short reading, ``1h 30m``, with an example of the shape.

        ```python
        OutputField(
            "took",
            "string",
            format="duration",
            marking=FieldMarking(formatter=ValueFormatter.duration()),
        )
        ```

        Days, hours, minutes and seconds, each unit written only when it is
        not zero, a fraction of a second kept, and one leading ``-`` for a
        negative span; a zero span is ``0s``. Days are never folded into
        months or years, whose length varies.

        The value is a ``timedelta``, or the string a presenter wrote for one:
        the ISO 8601 spelling (``PT1H30M``, or pydantic's ``P1Y35D`` with a
        year of 365 days) or Django's own. Anything else, a bare number included,
        passes through unchanged, as an unrecognised value does for
        [`timestamp`][django_service_specs.types.value_formatter.ValueFormatter.timestamp].

        The schema names no ``format``: the rendering is for a reader, not
        ISO 8601, so ``duration`` would describe a string it no longer is. The
        example is rendered from this formatter's own output.

        ``raw_on_request`` lets a call ask for the stored value instead.
        """

        def render(value: Any) -> Any:
            return _human_duration(value)

        example = {"examples": [_human_duration(_EXAMPLE_DURATION)]}
        return cls(render, "string", example, kind="duration", raw_on_request=raw_on_request)


def _local_datetime(value: Any, fmt: str) -> Any:
    """``value`` as a ``fmt``-formatted string in the active zone, or unchanged."""
    moment = value if isinstance(value, datetime) else _parsed(value)
    if moment is None:
        return value
    if timezone.is_aware(moment):
        moment = timezone.localtime(moment)
    return moment.strftime(fmt)


def _parsed(value: Any) -> datetime | None:
    """``value`` read as a date-time string, or ``None`` if it is not one."""
    if not isinstance(value, str):
        return None
    try:
        return parse_datetime(value)
    except ValueError:
        return None


def _human_duration(value: Any) -> Any:
    """``value`` read as a duration and written by unit, or unchanged."""
    span = value if isinstance(value, timedelta) else _parsed_duration(value)
    if span is None:
        return value
    sign = "-" if span < timedelta(0) else ""
    span = abs(span)
    seconds = span.days * 86400 + span.seconds
    parts = []
    for size, unit in _DURATION_UNITS:
        count, seconds = divmod(seconds, size)
        if count:
            parts.append(f"{count}{unit}")
    if seconds or span.microseconds or not parts:
        fraction = f".{span.microseconds:06d}".rstrip("0") if span.microseconds else ""
        parts.append(f"{seconds}{fraction}s")
    return sign + " ".join(parts)


def _parsed_duration(value: Any) -> timedelta | None:
    """``value`` read as a duration string, or ``None`` if it is not one."""
    if not isinstance(value, str):
        return None
    try:
        return parse_iso_duration(value)
    except (ValueError, OverflowError):
        return None

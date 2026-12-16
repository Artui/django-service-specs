from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.value_formatter import ValueFormatter


@dataclass(frozen=True)
class AudienceProjection:
    """How one operation's output is shaped for an agent audience.

    Read off the [`FieldMarking`][django_service_specs.output.field_marking.FieldMarking]s
    and the choices an [`Output`][django_service_specs.output.output.Output]
    declares, by
    [`audience_projection_for_spec`][django_service_specs.dispatch.audience_projection_for_spec.audience_projection_for_spec].
    Nothing here depends on the value being presented, so a transport builds
    it **once**, where it registers the spec, and passes it to every
    [`present_for_audience`][django_service_specs.dispatch.present_for_audience.present_for_audience]
    and [`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
    rather than reading the declaration again per call.

    One projection drives both
    [`project_payload`][django_service_specs.output.project_payload.project_payload]
    and
    [`annotate_output_schema`][django_service_specs.output.annotate_output_schema.annotate_output_schema],
    which is what keeps the advertised schema describing the payload sent.
    """

    fields: Mapping[str, FieldMarking] = field(default_factory=dict)
    """Every explicitly marked field, by name. Unmarked fields are absent."""

    label: str | None = None
    """The field naming this record for a human, if one is marked."""

    choice_labels: Mapping[str, Mapping[Any, str]] = field(default_factory=dict)
    """Per field with choices, the ``{value: display}`` pairs whose display
    differs from the value. Absent for a field whose displays only repeat its
    values."""

    nested: Mapping[str, AudienceProjection] = field(default_factory=dict)
    """Child projections, by field name, for a nested object and for the
    objects of an array."""

    def is_empty(self) -> bool:
        """True when applying this projection would change nothing.

        The fast path: an unmarked output with no labelled choices anywhere
        costs a caller one boolean rather than a walk of the payload.

        A value formatter needs no term of its own: it is carried *by* a
        marking, so an output that declares one has a non-empty ``fields``
        already. A term that can never be the deciding one goes stale without
        failing.

        One ``or``-chain, so each term is held by its own case of
        ``test_each_term_alone_makes_it_non_empty``.
        """
        return not (
            self.fields
            or self.label
            or self.choice_labels
            or any(not child.is_empty() for child in self.nested.values())
        )

    def audience(self, name: str) -> FieldAudience:
        """The audience declared for ``name``, defaulting to ``CONTENT``."""
        marking = self.fields.get(name)
        return marking.audience if marking is not None else FieldAudience.CONTENT

    def formatter(self, name: str) -> ValueFormatter | None:
        """The formatter that applies to ``name``, or ``None``.

        ``None`` for a ``HANDLE`` however the two were declared together: a
        handle is another tool's input and a formatted machine identifier is a
        broken one. The suppression lives here rather than in each walk, so the
        payload and the schema cannot end up formatting different fields,
        which is the one failure the projection exists to make impossible.
        """
        marking = self.fields.get(name)
        if marking is None or marking.audience is FieldAudience.HANDLE:
            return None
        return marking.formatter

    def offers_raw_values(self) -> bool:
        """Whether a call may ask for any field of this output without its formatter.

        True when a formatter that shows declares ``raw_on_request``, here or
        in a nested output. One that cannot be reached does not count: a
        hidden field's or a handle's own, and any under a hidden field or
        under a formatter that did not opt in, since neither is ever walked
        into. A transport offers the ``raw_values`` argument exactly when this
        is true.
        """
        return any(self._opts_in(name) for name in self.fields) or any(
            self._raw_reaches(name) and child.offers_raw_values()
            for name, child in self.nested.items()
        )

    def raw(self) -> AudienceProjection:
        """This projection for a call that asked for raw values.

        Every formatter that declares ``raw_on_request`` is removed, at every
        depth, and nothing else changes: a hidden field
        stays absent, a handle stays a handle, descriptions, the label and the
        choices stay, and a formatter that did not opt in, a mask say, still
        applies.

        A formatter wins over a nested output's projection on the same field,
        so where one is removed that projection applies, its own opted-in
        formatters removed too, and with none the whole value is sent.

        The projection itself where it offers no raw values.
        """
        if not self.offers_raw_values():
            return self
        return replace(
            self,
            fields={
                name: replace(marking, formatter=None) if self._opts_in(name) else marking
                for name, marking in self.fields.items()
            },
            nested={name: child.raw() for name, child in self.nested.items()},
        )

    def _opts_in(self, name: str) -> bool:
        """Whether ``name`` shows a formatter that a raw call removes."""
        return self.formatter(name) is not None and self._raw_reaches(name)

    def _raw_reaches(self, name: str) -> bool:
        """Whether a raw call shows ``name`` with no formatter over it."""
        if self.audience(name) is FieldAudience.HIDDEN:
            return False
        formatter = self.formatter(name)
        return formatter is None or formatter.raw_on_request

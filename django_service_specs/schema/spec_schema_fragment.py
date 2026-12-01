from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any, Final, Literal

from django.core.exceptions import ImproperlyConfigured

from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource

_KEY: Final = "json_schema"
_PHASES: Final = ("input", "output")


def spec_schema_fragment(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    phase: Literal["input", "output"],
) -> dict[str, Any] | None:
    """The JSON Schema fragment ``spec`` declares over its derived ``phase`` schema, or ``None``.

    A spec declares it as ``metadata["json_schema"]``, a mapping keyed by
    schema phase, ``"input"`` or ``"output"``, each a mapping of JSON Schema
    keys.
    [`spec_input_schema`][django_service_specs.schema.spec_input_schema.spec_input_schema],
    [`spec_caller_input_schema`][django_service_specs.schema.spec_caller_input_schema.spec_caller_input_schema]
    and [`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
    merge it over what they derive one top-level key at a time, the fragment
    winning, so every transport advertises the declaration
    (test_the_input_fragment_wins_key_by_key,
    test_the_output_fragment_merges_over_the_paging_envelope). The fragment
    is a copy, the caller's to change (test_the_fragment_is_a_copy).

    The whole declaration is checked whichever phase is asked for, so a
    transport reading one phase still refuses a malformed other key
    (test_an_unknown_phase_is_refused_when_either_phase_is_read). A phase
    left undeclared is ``None``.

    Raises:
        ImproperlyConfigured: ``metadata["json_schema"]`` is not a mapping,
            names a key other than ``"input"`` and ``"output"``, or the
            asked-for phase is not a mapping. The message names the spec's
            class as handed in, a ``SpecSource`` included.
    """
    declared = (kernel_spec(spec).metadata or {}).get(_KEY)
    if declared is None:
        return None
    label = f"{type(spec).__name__}.metadata[{_KEY!r}]"
    if not isinstance(declared, Mapping):
        raise ImproperlyConfigured(
            f"{label} must be a mapping keyed by schema phase "
            f"({' / '.join(repr(name) for name in _PHASES)}); got "
            f"{type(declared).__name__}."
        )
    unknown = sorted(str(key) for key in declared if key not in _PHASES)
    if unknown:
        raise ImproperlyConfigured(
            f"{label} declares {', '.join(repr(name) for name in unknown)}, which name no "
            f"schema phase. Nest the fragment under "
            f"{' or '.join(repr(name) for name in _PHASES)} — an input schema and an "
            "output schema describe different things and cannot share one title or one "
            "description."
        )
    fragment = declared.get(phase)
    if fragment is None:
        return None
    if not isinstance(fragment, Mapping):
        raise ImproperlyConfigured(
            f"{label}[{phase!r}] must be a mapping of JSON Schema keys to merge; got "
            f"{type(fragment).__name__}."
        )
    return copy.deepcopy(dict(fragment))

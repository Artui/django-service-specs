from __future__ import annotations

from typing import Any, Literal, overload

from django_service_specs.schema.spec_schema_fragment import spec_schema_fragment
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource


@overload
def with_schema_fragment(
    schema: dict[str, Any],
    spec: ServiceSpec | SelectorSpec | SpecSource,
    phase: Literal["input", "output"],
) -> dict[str, Any]: ...


@overload
def with_schema_fragment(
    schema: None,
    spec: ServiceSpec | SelectorSpec | SpecSource,
    phase: Literal["input", "output"],
) -> None: ...


def with_schema_fragment(
    schema: dict[str, Any] | None,
    spec: ServiceSpec | SelectorSpec | SpecSource,
    phase: Literal["input", "output"],
) -> dict[str, Any] | None:
    """``schema`` with ``spec``'s declared ``phase`` fragment merged over it.

    The opt-in a transport applies where it advertises a schema, and only
    there: [`spec_input_schema`][django_service_specs.schema.spec_input_schema.spec_input_schema],
    [`spec_caller_input_schema`][django_service_specs.schema.spec_caller_input_schema.spec_caller_input_schema]
    and [`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
    never merge it, so what a transport derives its options, its required
    arguments or its result handling from is the declaration alone
    (test_the_builders_never_merge_the_fragment).

    The fragment, as
    [`spec_schema_fragment`][django_service_specs.schema.spec_schema_fragment.spec_schema_fragment]
    reads and checks it, is merged one top-level key at a time, the fragment
    winning: its ``properties`` replaces the schema's whole and its
    ``required`` stands as declared (test_the_input_fragment_wins_key_by_key,
    test_the_merge_is_shallow). Merging twice changes nothing
    (test_a_second_merge_changes_nothing). ``schema`` itself is left as it
    was, and a ``None`` schema, a spec declaring no output, stays ``None``
    whatever the fragment says (test_an_output_fragment_never_conjures_a_schema).
    A transport merges over the outermost schema it hands out, after any
    shape of its own: the paging envelope, or a wrapper around a list.

    Raises:
        ImproperlyConfigured: a malformed ``metadata["json_schema"]``, checked
            before ``schema`` is looked at, so a spec declaring no output is
            refused too.
    """
    fragment = spec_schema_fragment(spec, phase)
    if schema is None or fragment is None:
        return schema
    return {**schema, **fragment}

from __future__ import annotations

import functools
import inspect

from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource


def spec_description(spec: ServiceSpec | SelectorSpec | SpecSource) -> str | None:
    """The docstring of ``spec``'s selector or service, or ``None`` when it has none.

    ``spec`` is compiled with
    [`kernel_spec`][django_service_specs.specs.kernel_spec.kernel_spec] first.
    The docstring is read with ``inspect.getdoc`` and stripped; one that is
    only whitespace is ``None``. A ``functools.partial`` is described by the
    function it wraps, never by ``partial``'s own docstring.

    Raises:
        TypeError: ``kernel_spec`` does not compile ``spec``.
    """
    compiled = kernel_spec(spec)
    described = compiled.selector if isinstance(compiled, SelectorSpec) else compiled.service
    if isinstance(described, functools.partial):
        described = described.func
    return (inspect.getdoc(described) or "").strip() or None

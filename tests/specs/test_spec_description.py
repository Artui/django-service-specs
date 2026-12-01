from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

import pytest

import django_service_specs
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.utils import OPEN
from tests.specs.utils import Foreign


def _selector(function: Callable[..., Any]) -> SelectorSpec:
    return SelectorSpec(kind=SelectorKind.LIST, selector=function, permissions=OPEN)


def _service(function: Callable[..., Any]) -> ServiceSpec:
    return ServiceSpec(service=function, permissions=OPEN)


BOTH_KINDS = pytest.mark.parametrize("build", [_selector, _service], ids=["selector", "service"])


def _documented() -> None: ...


_documented.__doc__ = """
    Lists the notes.

        An indented line.

    """


def _undocumented() -> None: ...


def _blank() -> None: ...


_blank.__doc__ = "  \n\t\n  "


@BOTH_KINDS
def test_the_docstring_comes_back_cleaned_and_stripped(build: Callable[..., Any]) -> None:
    described = django_service_specs.spec_description(build(_documented))
    assert described == "Lists the notes.\n\n    An indented line."


@BOTH_KINDS
def test_a_callable_with_no_docstring_has_no_description(build: Callable[..., Any]) -> None:
    assert django_service_specs.spec_description(build(_undocumented)) is None


@BOTH_KINDS
def test_a_whitespace_only_docstring_is_no_description(build: Callable[..., Any]) -> None:
    assert django_service_specs.spec_description(build(_blank)) is None


@BOTH_KINDS
def test_a_spec_source_is_described_by_what_it_compiles_to(build: Callable[..., Any]) -> None:
    source = Foreign(build(_documented))
    assert django_service_specs.spec_description(source).startswith("Lists the notes.")


def test_what_kernel_spec_does_not_compile_is_refused() -> None:
    with pytest.raises(TypeError):
        django_service_specs.spec_description(object())


@BOTH_KINDS
def test_a_partial_is_described_by_the_function_it_wraps(build: Callable[..., Any]) -> None:
    wrapped = functools.partial(functools.partial(_documented))
    assert django_service_specs.spec_description(build(wrapped)) == (
        "Lists the notes.\n\n    An indented line."
    )


@BOTH_KINDS
def test_a_partial_of_an_undocumented_function_has_no_description(
    build: Callable[..., Any],
) -> None:
    assert django_service_specs.spec_description(build(functools.partial(_undocumented))) is None

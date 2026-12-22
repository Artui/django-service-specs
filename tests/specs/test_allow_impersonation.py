from __future__ import annotations

from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured

from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind


def _service(**declared: Any) -> ServiceSpec:
    return ServiceSpec(service=lambda: None, **declared)


def _selector(**declared: Any) -> SelectorSpec:
    return SelectorSpec(kind=SelectorKind.LIST, selector=list, **declared)


BUILD = pytest.mark.parametrize("build", [_service, _selector])


@BUILD
def test_a_spec_allows_it_until_it_says_otherwise(build: Any) -> None:
    assert build().allow_impersonation is True
    assert build(allow_impersonation=False).allow_impersonation is False
    assert build().derive(allow_impersonation=False).allow_impersonation is False


# ``None`` and ``0`` would refuse, and the string would allow.
@BUILD
@pytest.mark.parametrize("value", [None, 0, 1, "False"])
def test_anything_but_a_bool_is_refused(build: Any, value: Any) -> None:
    with pytest.raises(ImproperlyConfigured, match="allow_impersonation must be True or False"):
        build(allow_impersonation=value)


@pytest.mark.parametrize(
    ("seat", "kind"),
    [
        ("instance_selector_spec", SelectorKind.RETRIEVE),
        ("collection_selector_spec", SelectorKind.LIST),
        ("output_selector_spec", SelectorKind.RETRIEVE),
    ],
)
def test_a_nested_selector_refusing_it_is_refused(seat: str, kind: SelectorKind) -> None:
    nested = SelectorSpec(kind=kind, selector=list, allow_impersonation=False)

    with pytest.raises(ImproperlyConfigured, match=f"{seat} declares allow_impersonation=False"):
        _service(**{seat: nested})
    _service(**{seat: nested.derive(allow_impersonation=True)}, allow_impersonation=False)

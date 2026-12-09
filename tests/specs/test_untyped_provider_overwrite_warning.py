from __future__ import annotations

import warnings
from typing import Any

from django_service_specs import UntypedProviderOverwriteWarning as exported
from django_service_specs import UntypedProviderWarning
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.specs import UntypedProviderOverwriteWarning as from_specs
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.untyped_provider_overwrite_warning import (
    UntypedProviderOverwriteWarning,
)
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.utils import OPEN


def _scoped(view: Any, request: Any) -> dict[str, Any]:
    return {}


def _build() -> SelectorSpec:
    return SelectorSpec(
        kind=SelectorKind.RETRIEVE,
        selector=lambda **_: None,
        permissions=OPEN,
        reads=Parameters.of(Parameter("query", "string")),
        kwargs=_scoped,
    )


def test_it_is_a_user_warning_beside_the_relaxing_one_exported_from_the_root() -> None:
    assert exported is from_specs is UntypedProviderOverwriteWarning
    assert issubclass(UntypedProviderOverwriteWarning, UserWarning)
    assert not issubclass(UntypedProviderOverwriteWarning, UntypedProviderWarning)


def test_the_documented_filter_silences_it_and_the_relaxing_one_s_does_not() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        warnings.filterwarnings("ignore", category=UntypedProviderWarning)
        _build()
        warnings.filterwarnings("ignore", category=UntypedProviderOverwriteWarning)
        _build()
    assert [type(w.message) for w in caught] == [UntypedProviderOverwriteWarning]

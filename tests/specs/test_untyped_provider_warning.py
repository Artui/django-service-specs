from __future__ import annotations

import warnings
from typing import Any

from django_service_specs import UntypedProviderWarning as exported
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.untyped_provider_warning import UntypedProviderWarning
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.utils import OPEN


def _scoped(view: Any, request: Any) -> dict[str, Any]:
    return {}


def test_it_is_a_user_warning_exported_from_the_root() -> None:
    assert exported is UntypedProviderWarning
    assert issubclass(UntypedProviderWarning, UserWarning)


def test_the_documented_filter_silences_it() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        warnings.filterwarnings("ignore", category=UntypedProviderWarning)
        SelectorSpec(
            kind=SelectorKind.RETRIEVE,
            selector=lambda **_: None,
            permissions=OPEN,
            reads=Parameters.of(Parameter("pk", "integer", required=True)),
            kwargs=_scoped,
        )
    assert caught == []

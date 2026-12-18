from __future__ import annotations

import dataclasses

import pytest

from django_service_specs import SourceCase as exported
from django_service_specs.sources.source_case import SourceCase


def test_a_case_is_admitted_by_default_and_frozen() -> None:
    case = SourceCase(rule="P4", name="n", route={}, sent={})
    assert exported is SourceCase
    assert (case.arguments, case.conflict) == ({}, ())
    with pytest.raises(dataclasses.FrozenInstanceError):
        case.rule = "P5"  # ty: ignore[invalid-assignment]

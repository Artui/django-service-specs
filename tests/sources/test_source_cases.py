from __future__ import annotations

from django_service_specs import SOURCE_CASES as exported
from django_service_specs.sources.source_cases import SOURCE_CASES


def test_each_case_is_named_once_and_says_one_answer() -> None:
    assert exported is SOURCE_CASES
    assert len({case.name for case in SOURCE_CASES}) == len(SOURCE_CASES)
    assert all(bool(case.arguments) != bool(case.conflict) for case in SOURCE_CASES)
    assert {case.rule for case in SOURCE_CASES} == {"P3", "P4", "P5"}

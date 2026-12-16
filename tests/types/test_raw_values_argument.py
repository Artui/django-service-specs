from __future__ import annotations


def test_the_name_is_raw_values_and_no_paging_argument() -> None:
    from django_service_specs import PAGING_ARGUMENTS, RAW_VALUES_ARGUMENT

    assert RAW_VALUES_ARGUMENT == "raw_values"
    assert RAW_VALUES_ARGUMENT not in PAGING_ARGUMENTS

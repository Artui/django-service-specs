from __future__ import annotations

from django_service_specs import PAGING_ARGUMENTS


def test_the_names_are_page_and_limit() -> None:
    assert frozenset({"page", "limit"}) == PAGING_ARGUMENTS

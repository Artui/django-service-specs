from __future__ import annotations

import pytest

from django_service_specs import PORTABLE_NAME


@pytest.mark.parametrize("name", ["list_items", "orders-list", "a" * 64])
def test_a_portable_name_matches(name: str) -> None:
    assert PORTABLE_NAME.match(name)


@pytest.mark.parametrize("name", ["orders.list", "a" * 65, "", "two words"])
def test_any_other_name_is_refused(name: str) -> None:
    assert PORTABLE_NAME.match(name) is None

from __future__ import annotations

import pytest

from django_service_specs.links.utils import required_reads
from django_service_specs.types.spec_link import SpecLink
from tests.dispatch.utils import building
from tests.links.links import (
    PK,
    RENAME,
    TENANT,
    Declarer,
    declining,
    needs_pk,
    service,
    target,
    tenant_of,
    untyped,
)


def provided(kwargs: object) -> object:
    return service().derive(instance_selector_spec=target(PK, TENANT, kwargs=kwargs))


def test_the_targets_required_reads_are_required() -> None:
    assert required_reads(RENAME) == ("pk",)
    assert required_reads(SpecLink(RENAME)) == ("pk",)


def test_a_read_a_typed_provider_fills_or_may_decline_is_not() -> None:
    assert required_reads(provided(tenant_of)) == ("pk",)
    assert required_reads(provided(declining)) == ("pk",)


@pytest.mark.filterwarnings("ignore::django_service_specs.UntypedProviderWarning")
def test_an_untyped_provider_may_fill_any_read_less_one_it_requires() -> None:
    assert required_reads(provided(untyped)) == ()
    assert required_reads(provided(needs_pk)) == ("pk",)


def test_no_target_or_no_spec_requires_nothing() -> None:
    assert required_reads(service(own=(PK,))) == ()
    assert required_reads(Declarer()) == ()


def test_a_spec_s_required_context_arguments_are_required() -> None:
    spec = RENAME.derive(context_arguments=building())
    assert required_reads(spec) == ("group", "id", "pk")

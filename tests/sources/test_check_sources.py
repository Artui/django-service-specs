from __future__ import annotations

from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured

from django_service_specs import check_sources as exported
from django_service_specs.authorization.unrestricted import Unrestricted
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.sources.check_sources import check_sources
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.utils import building
from tests.specs.utils import Foreign, Titled

OPEN = [Unrestricted()]
CLUB = Parameters.of(Parameter("club", "integer", required=True), Parameter("owner", "integer"))


def _clubs(**declaration: Any) -> SelectorSpec:
    declaration.setdefault("reads", CLUB)
    return SelectorSpec(kind=SelectorKind.LIST, selector=list, permissions=OPEN, **declaration)


def test_it_is_exported_from_the_root() -> None:
    assert exported is check_sources


def test_a_mount_with_no_clash_passes() -> None:
    check_sources(_clubs(), captures=["club", "team"], server_owned={"owner"}, reserved={"page"})


def test_a_capture_filling_a_server_owned_name_is_refused() -> None:
    with pytest.raises(ImproperlyConfigured, match=r"The route captures \['owner'\]"):
        check_sources(_clubs(), captures=["club", "owner"], server_owned={"owner"})


def test_an_undeclared_capture_of_a_server_owned_name_is_no_argument_and_passes() -> None:
    check_sources(_clubs(), captures=["tenant"], server_owned={"tenant"})


def test_a_context_argument_named_like_a_server_owned_name_is_refused() -> None:
    spec = _clubs(reads=Parameters(), context_arguments=building())
    with pytest.raises(ImproperlyConfigured, match=r"context arguments \['group'\]"):
        check_sources(spec, server_owned={"group"})


def test_a_context_argument_beside_other_server_names_passes() -> None:
    check_sources(_clubs(reads=Parameters(), context_arguments=building()), server_owned={"x"})


@pytest.mark.parametrize(
    "spec",
    [
        _clubs(),
        ServiceSpec(service=print, permissions=OPEN, validator=Titled("club")),
    ],
    ids=["parameter", "validator-field"],
)
def test_a_name_the_mount_reserves_is_refused(spec: Any) -> None:
    with pytest.raises(ImproperlyConfigured, match=r"declares \['club'\], which this mount"):
        check_sources(spec, reserved={"club", "page"})


def test_route_captures_refusals_are_named_with_the_others() -> None:
    spec = ServiceSpec(service=print, permissions=OPEN, reads=CLUB, validator=Titled(), many=True)
    with pytest.raises(ImproperlyConfigured) as refused:
        check_sources(spec, captures=[spec.many_argument], reserved={"club"})
    assert "many spec" in str(refused.value)
    assert "which this mount reads" in str(refused.value)


def test_a_mapping_onto_a_field_is_refused() -> None:
    spec = ServiceSpec(service=print, permissions=OPEN, reads=CLUB, validator=Titled())
    with pytest.raises(ImproperlyConfigured, match="a Validator field"):
        check_sources(spec, captures=["title"], mapped={"slug": "title"})


def test_a_spec_source_is_checked_as_the_spec_it_compiles_to() -> None:
    with pytest.raises(ImproperlyConfigured, match="The route captures"):
        check_sources(Foreign(_clubs()), captures=["owner"], server_owned={"owner"})

from __future__ import annotations

import uuid
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured

from django_service_specs import merge_sources as exported
from django_service_specs.authorization.unrestricted import Unrestricted
from django_service_specs.dispatch.apply_server_arguments import apply_server_arguments
from django_service_specs.parameters.conflicting_arguments import ConflictingArguments
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.sources.merge_sources import merge_sources
from django_service_specs.sources.source_case import SourceCase
from django_service_specs.sources.source_cases import SOURCE_CASES
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.server_arguments import ServerArguments
from tests.dispatch.utils import building
from tests.specs.utils import Foreign, Titled

OPEN = [Unrestricted()]
CLUB = Parameters.of(
    Parameter("club", "integer", required=True),
    Parameter("note", "string"),
    Parameter("owner", "integer"),
)


def _clubs(**declaration: Any) -> SelectorSpec:
    declaration.setdefault("reads", CLUB)
    return SelectorSpec(kind=SelectorKind.LIST, selector=list, permissions=OPEN, **declaration)


def _rename() -> ServiceSpec:
    return ServiceSpec(
        service=print,
        permissions=OPEN,
        reads=Parameters.of(Parameter("club", "integer", required=True)),
        validator=Titled("title", "id"),
    )


def test_it_is_exported_from_the_root() -> None:
    assert exported is merge_sources


@pytest.mark.parametrize("case", SOURCE_CASES, ids=lambda case: f"{case.rule}-{case.name}")
def test_every_conformance_case_answers_as_its_row_says(case: SourceCase) -> None:
    if case.conflict:
        with pytest.raises(ConflictingArguments) as refused:
            merge_sources(_clubs(), route=case.route, sent=case.sent, server_owned={"owner"})
        assert tuple(refused.value.detail) == case.conflict
        assert {m.code for ms in refused.value.detail.values() for m in ms} == {"conflict"}
    else:
        merged = merge_sources(_clubs(), route=case.route, sent=case.sent, server_owned={"owner"})
        assert merged == case.arguments


def test_the_conflict_is_invalid_arguments_naming_every_differing_name() -> None:
    spec = _clubs(reads=Parameters.of(*CLUB, Parameter("season", "integer")))
    with pytest.raises(InvalidArguments) as refused:
        merge_sources(spec, route={"club": 3, "season": 5}, sent={"club": 4, "season": "6"})
    assert sorted(refused.value.detail) == ["club", "season"]


def test_a_capture_is_coerced_since_a_path_segment_with_no_converter_is_a_string() -> None:
    assert merge_sources(_clubs(), route={"club": "3"}, sent={}) == {"club": 3}


def test_a_malformed_capture_is_refused_as_coerce_flat_refuses_it() -> None:
    with pytest.raises(InvalidArguments) as refused:
        merge_sources(_clubs(), route={"club": "x"}, sent={})
    assert not isinstance(refused.value, ConflictingArguments)
    assert list(refused.value.detail) == ["club"]


def test_a_malformed_capture_the_caller_repeats_is_refused_as_malformed_not_as_a_conflict() -> None:
    with pytest.raises(InvalidArguments) as refused:
        merge_sources(_clubs(), route={"club": "x"}, sent={"club": "x"})
    assert not isinstance(refused.value, ConflictingArguments)


def test_a_flat_call_refuses_a_malformed_capture_and_a_malformed_sent_value_at_once() -> None:
    with pytest.raises(InvalidArguments) as refused:
        merge_sources(_clubs(), route={"club": "x"}, sent={"owner": "y"}, flat=True)
    assert sorted(refused.value.detail) == ["club", "owner"]


def test_a_flat_call_coerces_what_was_sent_with_the_captures() -> None:
    merged = merge_sources(_clubs(), route={"club": "3"}, sent={"owner": "2"}, flat=True)
    assert merged == {"club": 3, "owner": 2}


def test_a_sent_value_is_left_as_sent_for_the_edge_and_the_shape_check() -> None:
    assert merge_sources(_clubs(), route={}, sent={"note": 5, "x": "y"}) == {"note": 5, "x": "y"}


def test_a_capture_of_a_server_owned_name_is_dropped_unseen() -> None:
    merged = merge_sources(_clubs(), route={"club": 3, "owner": 1}, sent={}, server_owned=["owner"])
    assert merged == {"club": 3}


def test_a_server_owned_capture_is_not_compared_with_what_was_sent() -> None:
    merged = merge_sources(
        _clubs(), route={"club": 3, "owner": 1}, sent={"owner": 2}, server_owned={"owner"}
    )
    assert merged == {"club": 3}


def test_a_uuid_converter_value_agrees_with_its_spelling() -> None:
    spec = _clubs(reads=Parameters.of(Parameter("ref", "string", required=True)))
    ref = uuid.UUID(int=7)
    assert merge_sources(spec, route={"ref": ref}, sent={"ref": str(ref)}) == {"ref": str(ref)}


class TestNamesakes:
    def test_a_namesake_is_no_argument_and_the_body_keeps_its_field(self) -> None:
        merged = merge_sources(_rename(), route={"club": 3, "id": 4}, sent={"id": 4, "title": "t"})
        assert merged == {"club": 3, "id": 4, "title": "t"}

    def test_a_namesake_alone_adds_nothing(self) -> None:
        assert merge_sources(_rename(), route={"club": 3, "id": 4}, sent={}) == {"club": 3}

    def test_a_hashid_route_s_namesake_is_exempt_and_the_body_keeps_its_field(self) -> None:
        merged = merge_sources(_rename(), route={"club": 3, "id": 42}, sent={"id": "h42"})
        assert merged == {"club": 3, "id": "h42"}

    def test_a_namesake_is_exempt_beside_an_argument_that_is_compared(self) -> None:
        with pytest.raises(ConflictingArguments) as refused:
            merge_sources(_rename(), route={"club": 3, "id": 42}, sent={"club": 4, "id": "h42"})
        assert list(refused.value.detail) == ["club"]


def test_a_context_argument_captured_follows_the_same_rules() -> None:
    spec = _clubs(reads=Parameters(), context_arguments=building())
    assert merge_sources(spec, route={"group": "7", "id": 2}, sent={"id": 2}) == {
        "group": 7,
        "id": 2,
    }
    with pytest.raises(ConflictingArguments):
        merge_sources(spec, route={"group": 7, "id": 2}, sent={"group": 8})


def test_a_spec_source_merges_as_the_spec_it_compiles_to() -> None:
    assert merge_sources(Foreign(_clubs()), route={"club": "3"}, sent={}) == {"club": 3}


def test_a_capture_of_a_many_spec_s_list_is_refused_as_route_captures_refuses_it() -> None:
    spec = ServiceSpec(service=print, permissions=OPEN, validator=Titled(), many=True)
    with pytest.raises(ImproperlyConfigured, match="many spec"):
        merge_sources(spec, route={spec.many_argument: "x"}, sent={})


def test_a_withheld_path_outlives_the_merge_and_not_the_binding_applied_after_it() -> None:
    address = Parameter("address", "object", fields=Parameters.of(Parameter("secret", "string")))
    spec = _clubs(reads=Parameters.of(address))
    server = ServerArguments(withheld=frozenset({"address.secret"}))
    sent = {"address": {"secret": "s"}}

    merged = merge_sources(spec, route={}, sent=sent, server_owned=server.names())

    assert merged == sent
    assert apply_server_arguments(spec, merged, server) == {"address": {}}

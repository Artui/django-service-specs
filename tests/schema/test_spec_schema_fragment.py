from __future__ import annotations

import json
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured

from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.schema.spec_caller_input_schema import spec_caller_input_schema
from django_service_specs.schema.spec_input_schema import spec_input_schema
from django_service_specs.schema.spec_output_schema import spec_output_schema
from django_service_specs.schema.spec_schema_fragment import spec_schema_fragment
from django_service_specs.schema.with_schema_fragment import with_schema_fragment
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.server_arguments import ServerArguments
from django_service_specs.types.unknown_arguments import UnknownArguments
from tests.dispatch.utils import OPEN, notes_of
from tests.schema.utils import NoteTitle, write
from tests.specs.utils import Foreign

QUERY = Parameters.of(Parameter("q", "string"))


def listing(**kwargs: Any) -> SelectorSpec:
    return SelectorSpec(
        kind=SelectorKind.LIST,
        selector=notes_of,
        permissions=OPEN,
        presenter=NoteTitle(),
        reads=QUERY,
        **kwargs,
    )


def declaring(declared: Any) -> SelectorSpec:
    return listing(metadata={"json_schema": declared})


def test_a_spec_declaring_no_fragment_reads_none() -> None:
    assert spec_schema_fragment(listing(), "input") is None
    assert spec_schema_fragment(listing(metadata={"other": 1}), "output") is None
    assert spec_schema_fragment(declaring({"output": {"title": "Rows"}}), "input") is None


def caller(spec: Any, **kwargs: Any) -> dict[str, Any]:
    return with_schema_fragment(spec_caller_input_schema(spec, **kwargs), spec, "input")


def output(spec: Any, **kwargs: Any) -> dict[str, Any] | None:
    return with_schema_fragment(spec_output_schema(spec, **kwargs), spec, "output")


def test_the_builders_never_merge_the_fragment() -> None:
    plain = listing()
    spec = declaring({"input": {"properties": {}}, "output": {"type": "object"}})

    assert spec_input_schema(spec) == spec_input_schema(plain)
    assert spec_caller_input_schema(spec) == spec_caller_input_schema(plain)
    assert spec_output_schema(spec) == spec_output_schema(plain)
    assert spec_output_schema(spec, paginate=True) == spec_output_schema(plain, paginate=True)


def test_the_input_fragment_wins_key_by_key() -> None:
    """Copied from django-spec-agents: the fragment merges one top-level key at a time."""
    derived = caller(listing(), unknown_arguments=UnknownArguments.REJECT)
    spec = declaring({"input": {"additionalProperties": True}})

    merged = caller(spec, unknown_arguments=UnknownArguments.REJECT)

    assert derived["additionalProperties"] is False
    assert merged == {**derived, "additionalProperties": True}


def test_the_input_fragment_reaches_the_schema() -> None:
    """Copied from django-spec-agents."""
    assert caller(declaring({"input": {"description": "Widgets."}}))["description"] == "Widgets."


def test_the_merge_is_shallow() -> None:
    schema = caller(declaring({"input": {"properties": {"x": {"type": "string"}}}}))

    assert schema["properties"] == {"x": {"type": "string"}}


def test_a_fragment_s_required_stands_as_declared() -> None:
    spec = ServiceSpec(
        service=write,
        permissions=OPEN,
        reads=Parameters.of(Parameter("project", "integer", required=True)),
        metadata={"json_schema": {"input": {"required": ["project"], "title": "Write"}}},
    )
    server = ServerArguments(values={"project": 3})

    schema = caller(spec, server_arguments=server)

    assert schema["required"] == ["project"]
    assert "project" not in schema["properties"]


def test_fragment_only_keys_follow_the_derived_keys() -> None:
    reads = Parameters.of(Parameter("q", "string", required=True))
    plain = ServiceSpec(service=write, permissions=OPEN, reads=reads)
    spec = ServiceSpec(
        service=write,
        permissions=OPEN,
        reads=reads,
        metadata={"json_schema": {"input": {"title": "Write"}}},
    )

    expected = {**spec_caller_input_schema(plain), "title": "Write"}

    assert json.dumps(caller(spec)) == json.dumps(expected)


def test_a_second_merge_changes_nothing() -> None:
    spec = declaring({"input": {"title": "List", "required": ["q"]}, "output": {"title": "P"}})
    once = caller(spec)
    page = output(spec, paginate=True)

    assert json.dumps(with_schema_fragment(once, spec, "input")) == json.dumps(once)
    assert json.dumps(with_schema_fragment(page, spec, "output")) == json.dumps(page)


def test_the_schema_handed_in_is_left_as_it_was() -> None:
    schema = {"type": "object", "properties": {}}

    with_schema_fragment(schema, declaring({"input": {"title": "T"}}), "input")

    assert schema == {"type": "object", "properties": {}}


def test_the_output_fragment_merges_over_the_paging_envelope() -> None:
    """Copied from django-spec-agents: over the page, shallowly, keys it names winning."""
    spec = declaring(
        {
            "input": {"title": "List widgets"},
            "output": {"description": "A page of widgets.", "required": ["items"]},
        }
    )

    schema = output(spec, paginate=True)

    assert schema is not None
    assert schema["description"] == "A page of widgets."
    assert schema["required"] == ["items"]
    assert set(schema["properties"]) == {"items", "page", "totalPages", "hasNext"}
    assert "title" not in schema
    assert caller(spec)["title"] == "List widgets"
    assert "description" not in caller(spec)


def test_an_output_fragment_never_conjures_a_schema() -> None:
    """Copied from django-spec-agents: no output declared stays ``None``."""
    spec = ServiceSpec(
        service=write,
        permissions=OPEN,
        metadata={"json_schema": {"output": {"description": "Nothing."}}},
    )

    assert output(spec) is None


def test_a_malformed_fragment_is_refused_over_a_none_schema() -> None:
    spec = ServiceSpec(service=write, permissions=OPEN, metadata={"json_schema": "nope"})

    with pytest.raises(ImproperlyConfigured, match=r"must be a mapping keyed by schema phase"):
        with_schema_fragment(None, spec, "output")


def test_a_fragment_that_is_not_a_mapping_is_refused() -> None:
    """Copied from django-spec-agents, less the toolset's tool-name prefix."""
    with pytest.raises(
        ImproperlyConfigured,
        match=(
            r"^SelectorSpec\.metadata\['json_schema'\] must be a mapping keyed by schema "
            r"phase \('input' / 'output'\); got str\.$"
        ),
    ):
        caller(declaring("not a mapping"))


@pytest.mark.parametrize(
    ("declared", "refusal"),
    [
        (
            {"inputs": {"title": "Widgets"}},
            r"SelectorSpec\.metadata\['json_schema'\] declares 'inputs', "
            r"which name no schema phase\.",
        ),
        (
            {"output": "Rows."},
            r"SelectorSpec\.metadata\['json_schema'\]\['output'\] must be a mapping of JSON "
            r"Schema keys to merge; got str\.",
        ),
    ],
    ids=["unknown-phase", "phase-not-a-mapping"],
)
def test_a_malformed_phase_is_refused(declared: Any, refusal: str) -> None:
    """Copied from django-spec-agents, less the toolset's tool-name prefix."""
    with pytest.raises(ImproperlyConfigured, match=rf"^{refusal}"):
        output(declaring(declared))


def test_the_unknown_phase_refusal_names_each_key_and_both_phases() -> None:
    with pytest.raises(ImproperlyConfigured) as raised:
        spec_schema_fragment(declaring({"in": {}, "out": {}, "input": {}}), "input")

    assert str(raised.value) == (
        "SelectorSpec.metadata['json_schema'] declares 'in', 'out', which name no schema "
        "phase. Nest the fragment under 'input' or 'output' — an input schema and an "
        "output schema describe different things and cannot share one title or one "
        "description."
    )


@pytest.mark.parametrize("phase", ["input", "output"])
def test_an_unknown_phase_is_refused_when_either_phase_is_read(phase: Any) -> None:
    with pytest.raises(ImproperlyConfigured, match=r"declares 'inputs'"):
        spec_schema_fragment(declaring({"inputs": {}}), phase)


def test_a_phase_not_asked_for_is_not_checked_for_its_shape() -> None:
    assert spec_schema_fragment(declaring({"output": "Rows."}), "input") is None


def test_the_refusal_names_a_spec_source_as_handed_in() -> None:
    source = Foreign(compiled=declaring("nope"))

    with pytest.raises(ImproperlyConfigured, match=r"^Foreign\.metadata\['json_schema'\]"):
        caller(source)
    with pytest.raises(ImproperlyConfigured, match=r"^Foreign\.metadata\['json_schema'\]"):
        output(source)


def test_a_spec_source_s_fragment_is_merged() -> None:
    source = Foreign(compiled=declaring({"input": {"title": "T"}, "output": {"title": "O"}}))
    merged = output(source)

    assert caller(source)["title"] == "T"
    assert merged is not None
    assert merged["title"] == "O"


def test_the_fragment_is_a_copy() -> None:
    declared = {"input": {"properties": {"x": {"type": "string"}}}}
    spec = declaring(declared)

    caller(spec)["properties"]["x"]["type"] = "integer"
    fragment = spec_schema_fragment(spec, "input")
    assert fragment is not None
    fragment["properties"]["x"]["type"] = "number"

    assert declared["input"]["properties"]["x"] == {"type": "string"}
    assert caller(spec)["properties"]["x"] == {"type": "string"}

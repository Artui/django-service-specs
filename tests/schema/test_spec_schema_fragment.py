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


def test_the_input_fragment_reaches_every_input_schema() -> None:
    spec = declaring({"input": {"description": "Widgets."}})

    assert spec_input_schema(spec)["description"] == "Widgets."
    assert spec_caller_input_schema(spec)["description"] == "Widgets."


def test_the_input_fragment_wins_key_by_key() -> None:
    """Copied from django-spec-agents: the fragment merges one top-level key at a time."""
    derived = spec_caller_input_schema(listing(), unknown_arguments=UnknownArguments.REJECT)
    spec = declaring({"input": {"additionalProperties": True}})

    merged = spec_caller_input_schema(spec, unknown_arguments=UnknownArguments.REJECT)

    assert derived["additionalProperties"] is False
    assert merged == {**derived, "additionalProperties": True}
    assert spec_input_schema(spec) == {**spec_input_schema(listing()), "additionalProperties": True}


def test_the_merge_is_shallow() -> None:
    fragment = {"properties": {"x": {"type": "string"}}}

    schema = spec_input_schema(declaring({"input": fragment}))

    assert schema["properties"] == {"x": {"type": "string"}}


def test_a_fragment_s_required_is_advertised_as_declared() -> None:
    spec = ServiceSpec(
        service=write,
        permissions=OPEN,
        reads=Parameters.of(Parameter("project", "integer", required=True)),
        metadata={"json_schema": {"input": {"required": ["project"], "title": "Write"}}},
    )
    server = ServerArguments(values={"project": 3})

    schema = spec_caller_input_schema(spec, server_arguments=server)

    assert schema["required"] == ["project"]
    assert "project" not in schema["properties"]


def test_the_caller_schema_orders_keys_as_a_merge_after_the_caller_s_reading() -> None:
    """Fragment-only keys come after ``required``, as django-spec-agents wrote them."""
    reads = Parameters.of(Parameter("q", "string", required=True))
    plain = ServiceSpec(service=write, permissions=OPEN, reads=reads)
    spec = ServiceSpec(
        service=write,
        permissions=OPEN,
        reads=reads,
        metadata={"json_schema": {"input": {"title": "Write"}}},
    )

    expected = {**spec_caller_input_schema(plain), "title": "Write"}

    assert json.dumps(spec_caller_input_schema(spec)) == json.dumps(expected)
    assert list(spec_caller_input_schema(spec))[-2:] == ["required", "title"]


def test_a_second_merge_over_the_input_changes_nothing() -> None:
    spec = declaring({"input": {"title": "List", "required": ["q"]}})
    fragment = spec_schema_fragment(spec, "input")
    assert fragment is not None

    once = spec_caller_input_schema(spec)

    assert json.dumps({**once, **fragment}) == json.dumps(once)


def test_the_output_fragment_merges_over_the_paging_envelope() -> None:
    """Copied from django-spec-agents: over the page, shallowly, keys it names winning."""
    spec = declaring(
        {
            "input": {"title": "List widgets"},
            "output": {"description": "A page of widgets.", "required": ["items"]},
        }
    )

    schema = spec_output_schema(spec, paginate=True)

    assert schema is not None
    assert schema["description"] == "A page of widgets."
    assert schema["required"] == ["items"]
    assert set(schema["properties"]) == {"items", "page", "totalPages", "hasNext"}
    assert "title" not in schema
    assert spec_caller_input_schema(spec)["title"] == "List widgets"
    assert "description" not in spec_caller_input_schema(spec)


def test_the_output_fragment_merges_over_an_unpaged_list() -> None:
    schema = spec_output_schema(declaring({"output": {"description": "Rows."}}))

    assert schema is not None
    assert schema["type"] == "array"
    assert schema["description"] == "Rows."
    assert "description" not in schema["items"]


def test_a_second_merge_over_the_paged_output_changes_nothing() -> None:
    spec = declaring({"output": {"description": "A page.", "required": ["items"]}})
    fragment = spec_schema_fragment(spec, "output")
    once = spec_output_schema(spec, paginate=True)
    assert fragment is not None
    assert once is not None

    assert json.dumps({**once, **fragment}) == json.dumps(once)


def test_an_output_fragment_never_conjures_a_schema() -> None:
    """Copied from django-spec-agents: no output declared stays ``None``."""
    spec = ServiceSpec(
        service=write,
        permissions=OPEN,
        metadata={"json_schema": {"output": {"description": "Nothing."}}},
    )

    assert spec_output_schema(spec) is None


def test_a_malformed_fragment_is_refused_on_a_spec_declaring_no_output() -> None:
    spec = ServiceSpec(service=write, permissions=OPEN, metadata={"json_schema": "nope"})

    with pytest.raises(ImproperlyConfigured, match=r"must be a mapping keyed by schema phase"):
        spec_output_schema(spec)


def test_a_fragment_that_is_not_a_mapping_is_refused() -> None:
    """Copied from django-spec-agents, less the toolset's tool-name prefix."""
    with pytest.raises(
        ImproperlyConfigured,
        match=(
            r"^SelectorSpec\.metadata\['json_schema'\] must be a mapping keyed by schema "
            r"phase \('input' / 'output'\); got str\.$"
        ),
    ):
        spec_input_schema(declaring("not a mapping"))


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
        spec_output_schema(declaring(declared))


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
        spec_caller_input_schema(source)
    with pytest.raises(ImproperlyConfigured, match=r"^Foreign\.metadata\['json_schema'\]"):
        spec_input_schema(source)
    with pytest.raises(ImproperlyConfigured, match=r"^Foreign\.metadata\['json_schema'\]"):
        spec_output_schema(source)


def test_a_spec_source_s_fragment_is_merged() -> None:
    source = Foreign(compiled=declaring({"input": {"title": "T"}, "output": {"title": "O"}}))
    output = spec_output_schema(source)

    assert spec_caller_input_schema(source)["title"] == "T"
    assert output is not None
    assert output["title"] == "O"


def test_the_fragment_is_a_copy() -> None:
    declared = {"input": {"properties": {"x": {"type": "string"}}}}
    spec = declaring(declared)

    spec_input_schema(spec)["properties"]["x"]["type"] = "integer"
    fragment = spec_schema_fragment(spec, "input")
    assert fragment is not None
    fragment["properties"]["x"]["type"] = "number"

    assert declared["input"]["properties"]["x"] == {"type": "string"}
    assert spec_input_schema(spec)["properties"]["x"] == {"type": "string"}

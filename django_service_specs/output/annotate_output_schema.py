from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.value_formatter import ValueFormatter

_ANNOTATIONS: Final = frozenset(
    {
        "title",
        "description",
        "examples",
        "default",
        "$comment",
        "deprecated",
        "readOnly",
        "writeOnly",
    }
)
"""The keywords that describe a field rather than its value.

A schema carrying these alone - an ``any`` field is described so - states
nothing about its value and admits every value, the null with it. Anything
else, a ``$ref``, an ``allOf``, a ``not``, a ``format`` or a shape, says
something about the value, and only ``_admits_null``'s other spellings decide
whether a null is among it. Each keyword is held by a case of
test_an_annotation_alone_states_nothing_about_the_value, and the boundary by
test_a_schema_stating_its_value_another_way_admits_no_null.
"""

_CARRIED: Final = ("title", "description")
"""Keywords that survive a formatter replacing a property's schema.

Both annotate the field rather than asserting anything about its value, so
neither stops being true when the value is rendered differently.
"""


def annotate_output_schema(
    schema: dict[str, Any] | None,
    projection: AudienceProjection,
    *,
    handle_description: str | None = None,
) -> dict[str, Any] | None:
    """Apply to a schema the projection
    [`project_payload`][django_service_specs.output.project_payload.project_payload] applies to the
    payload.

    Four changes, each the mirror of what the payload undergoes:

    - hidden properties are removed, and dropped from ``required``, which is
      left out when nothing in it remains;
    - a marking's ``description`` becomes the property's ``"description"``, so
      a handle says what it is for in the schema a model reads without that
      wording reaching any other reader;
    - a field with labelled choices keeps its **values**, which is what the
      projected payload carries, and each labelled value carries its display
      as a ``title``: a ``oneOf`` entry's ``const`` gains the ``title`` it
      lacks, and an ``enum`` becomes the ``oneOf`` of ``{"const": value,
      "title": display}`` that
      [`output_schema`][django_service_specs.schema.output_schema.output_schema]
      writes, the ``{const, title}`` entries an input schema gives a
      labelled choice too. So a
      model reads the display and sends the value back to a tool whose input
      takes the same choices.
    - a formatted field is restated as the type its
      [`ValueFormatter`][django_service_specs.types.value_formatter.ValueFormatter]
      says it produces, plus whatever that declaration adds about the shape of
      the produced value, in place of everything the property said about the
      value before, choices included. Its ``title`` and ``description`` are
      kept, and so is a ``null`` the property admitted - however it stated one,
      as a type, an ``anyOf`` member, ``None`` in an ``enum`` or a ``oneOf``
      entry for a labelled choice - since a null is never formatted. The type is written from
      ``produces`` rather than
      taken from the fragment, so a renderer cannot contradict its own
      advertisement, and a fragment's ``enum`` lists the null too, and its
      ``const`` becomes an ``enum`` of that value and a null, where the
      property admitted one. Not on a ``HANDLE``, which another tool takes as input.

    Generating both sides from one declaration is the point: a schema that
    advertises a field the payload no longer carries is worse than either
    behaviour on its own.

    ``handle_description`` is the wording for a ``HANDLE`` whose marking
    declares none, and defaults to **nothing**. Telling a reader what to do
    with an identifier is advice for one kind of reader, and the kernel does
    not know which kind is reading. The transport that knows its audience
    supplies the sentence.

    Takes the **item** schema; an array's ``items`` are annotated and the
    array kept. A caller wrapping items in an envelope of its own annotates the
    item and wraps it afterwards, as
    [`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
    does. ``None``, or a projection with nothing in it, returns ``schema``
    itself; anything else returns a new schema and never modifies ``schema``.
    """
    if schema is None or projection.is_empty():
        return schema
    return _annotate(schema, projection, handle_description)


def _annotate(
    schema: dict[str, Any], projection: AudienceProjection, handle_description: str | None
) -> dict[str, Any]:
    # A list schema wraps the item schema: project the items and keep the array.
    items = schema.get("items")
    if isinstance(items, dict):
        return {**schema, "items": _annotate(items, projection, handle_description)}
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return schema
    annotated: dict[str, Any] = {}
    for name, subschema in properties.items():
        audience = projection.audience(name)
        if audience is FieldAudience.HIDDEN:
            continue
        formatter = projection.formatter(name)
        child = projection.nested.get(name)
        if formatter is not None:
            resolved = _formatted_schema(subschema, formatter)
        else:
            resolved = (
                _annotate(subschema, child, handle_description) if child is not None else subschema
            )
            if name in projection.choice_labels:
                resolved = _titled_schema(resolved, projection.choice_labels[name])
        description = _description(projection, name, audience, handle_description)
        annotated[name] = {**resolved, "description": description} if description else resolved
    result: dict[str, Any] = {**schema, "properties": annotated}
    required = [name for name in schema.get("required", []) if name in annotated]
    if required:
        result["required"] = required
    else:
        result.pop("required", None)
    return result


def _formatted_schema(schema: dict[str, Any], formatter: ValueFormatter) -> dict[str, Any]:
    """Restate a property as what its formatter produces."""
    carried = {key: schema[key] for key in _CARRIED if key in schema}
    formatted = {**carried, **formatter.json_schema()}
    if _admits_null(schema):
        formatted["type"] = [formatted["type"], "null"]
        if formatted.get("const") is not None:
            formatted["enum"] = [formatted.pop("const")]
        if "enum" in formatted and None not in formatted["enum"]:
            formatted["enum"] = [*formatted["enum"], None]
    return formatted


def _admits_null(schema: dict[str, Any]) -> bool:
    """Whether ``schema`` states that it admits a ``null``, in any spelling."""
    stated = schema.get("type")
    return (
        schema.keys() <= _ANNOTATIONS
        or _states_null(stated)
        or None in schema.get("enum", ())
        or schema.get("const", ...) is None
        or any(
            _member_admits_null(member)
            for union in ("anyOf", "oneOf")
            for member in schema.get(union, ())
        )
    )


def _states_null(stated: Any) -> bool:
    """Whether a ``"type"`` names ``"null"``: in a list of types, or as the type alone."""
    return "null" in (stated if isinstance(stated, list) else [stated])


def _member_admits_null(member: Any) -> bool:
    """Whether one entry of an ``anyOf`` or ``oneOf`` admits a ``null``."""
    if isinstance(member, dict):
        return _admits_null(member)
    return member is True


def _titled_schema(schema: dict[str, Any], labels: Mapping[Any, str]) -> dict[str, Any]:
    """A choice schema whose labelled values carry their display as a ``title``."""
    items = schema.get("items")
    if isinstance(items, dict):
        return {**schema, "items": _titled_schema(items, labels)}
    if "anyOf" in schema:
        return {**schema, "anyOf": [_titled_schema(member, labels) for member in schema["anyOf"]]}
    if "enum" in schema and any(_display(value, labels) is not None for value in schema["enum"]):
        titled = {key: value for key, value in schema.items() if key != "enum"}
        return {**titled, "oneOf": [_titled({"const": value}, labels) for value in schema["enum"]]}
    if "oneOf" in schema:
        return {**schema, "oneOf": [_titled(entry, labels) for entry in schema["oneOf"]]}
    return schema


def _titled(entry: dict[str, Any], labels: Mapping[Any, str]) -> dict[str, Any]:
    """A ``oneOf`` entry with the display of its ``const`` as its ``title``, unless it has one."""
    if "const" not in entry or "title" in entry:
        return entry
    display = _display(entry["const"], labels)
    return entry if display is None else {**entry, "title": display}


def _display(value: Any, labels: Mapping[Any, str]) -> str | None:
    """The display ``labels`` give ``value``, matching as JSON Schema compares values."""
    for labelled, display in labels.items():
        if labelled == value and isinstance(labelled, bool) is isinstance(value, bool):
            return display
    return None


def _description(
    projection: AudienceProjection,
    name: str,
    audience: FieldAudience,
    handle_description: str | None,
) -> str | None:
    # Handle wording applies to handles only, never to an unmarked field.
    marking = projection.fields.get(name)
    if marking is not None and marking.description:
        return marking.description
    return handle_description if audience is FieldAudience.HANDLE else None

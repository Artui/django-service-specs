from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, Literal

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.utils import choice_display, formatted_unit
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.raw_values_argument import RAW_VALUES_ARGUMENT
from django_service_specs.types.value_formatter import ValueFormatter

_VALUE_KEYWORDS: Final = frozenset(
    [
        "$anchor",
        "$defs",
        "$dynamicAnchor",
        "$dynamicRef",
        "$id",
        "$recursiveAnchor",
        "$recursiveRef",
        "$ref",
        "$schema",
        "$vocabulary",
        "additionalItems",
        "additionalProperties",
        "allOf",
        "anyOf",
        "const",
        "contains",
        "contentEncoding",
        "contentMediaType",
        "contentSchema",
        "definitions",
        "dependencies",
        "dependentRequired",
        "dependentSchemas",
        "disallow",
        "divisibleBy",
        "else",
        "enum",
        "exclusiveMaximum",
        "exclusiveMinimum",
        "extends",
        "format",
        "id",
        "if",
        "items",
        "maxContains",
        "maxItems",
        "maxLength",
        "maxProperties",
        "maximum",
        "minContains",
        "minItems",
        "minLength",
        "minProperties",
        "minimum",
        "multipleOf",
        "not",
        "oneOf",
        "pattern",
        "patternProperties",
        "prefixItems",
        "properties",
        "propertyNames",
        "required",
        "then",
        "type",
        "unevaluatedItems",
        "unevaluatedProperties",
        "uniqueItems",
    ]
)
"""The keywords that stop a formatted field admitting a null: JSON Schema's, less annotations.

The union of what the meta-schemas of drafts 3, 4, 6, 7, 2019-09 and 2020-12 define, the
older spellings (``disallow``, ``extends``, ``divisibleBy``, ``id``) with them, less the
annotations (``title``, ``description``, ``examples``, ``default``, ``$comment``,
``deprecated``, ``readOnly``, ``writeOnly``), which describe a field and constrain nothing.
A schema with none of these - an ``any`` field is described so, and an extension such as
``x-a`` or ``nullable`` is no part of JSON Schema - admits every value, the null with it.
Anything else, a ``$ref``, an ``allOf``, a ``not``, a ``format`` or a shape, is taken to say
something about the value, and only ``_admits_null``'s other spellings decide whether a null is
among it. That includes a few that constrain nothing alone, the identifiers and definitions
(``$id``, ``$schema``, ``$anchor``, ``$defs``) and the content keywords (``contentEncoding``)
among them: a schema carrying one was written to describe a value, so it is read as refusing a
null it does not state. Each is held by
test_a_standard_keyword_beside_an_extension_still_states_the_value, and
the boundary by test_a_keyword_outside_json_schema_states_nothing_about_the_value and
test_a_schema_stating_its_value_another_way_admits_no_null.
"""

_CARRIED: Final = ("title", "description")
"""Keywords that survive a formatter replacing a property's schema.

Both annotate the field rather than asserting anything about its value, so
neither stops being true when the value is rendered differently.
"""

_Sent = Literal["formatted", "either", "raw"]
"""How a formatter that opted in is described: what it produces, that or the raw value, or the
raw value alone, which is all there is beneath a field that is itself sent raw."""


def annotate_output_schema(
    schema: dict[str, Any] | None,
    projection: AudienceProjection,
    *,
    handle_description: str | None = None,
    raw_values: bool = False,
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

    ``raw_values`` describes a tool that offers the argument of that name, in
    one schema true for the calls that send it and the calls that do not. A
    field whose formatter declares ``raw_on_request`` keeps its ``title`` and
    ``description`` around an ``anyOf`` of two sides, what the formatter
    produces and the value as
    [`raw`][django_service_specs.output.audience_projection.AudienceProjection.raw]
    sends it, and each side admits the null the field did. The raw side says
    it is unformatted and, in the words of the formatter's own
    ``description``, what the formatted value is, which is where its unit is
    said. An object's raw side is its nested output as a raw call sends it:
    every opted-in field in it raw, a hidden one absent and any other
    formatter applied. Off by default, and nothing where no field opted in.

    Takes the **item** schema; an array's ``items`` are annotated and the
    array kept. A caller wrapping items in an envelope of its own annotates the
    item and wraps it afterwards, as
    [`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
    does. ``None``, or a projection with nothing in it, returns ``schema``
    itself; anything else returns a new schema and never modifies ``schema``.
    """
    if schema is None or projection.is_empty():
        return schema
    sent: _Sent = "either" if raw_values else "formatted"
    return _annotate(schema, projection, handle_description, sent)


def _annotate(
    schema: dict[str, Any],
    projection: AudienceProjection,
    handle_description: str | None,
    sent: _Sent,
) -> dict[str, Any]:
    # A list schema wraps the item schema: project the items and keep the array.
    items = schema.get("items")
    if isinstance(items, dict):
        return {**schema, "items": _annotate(items, projection, handle_description, sent)}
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
        offers_raw = formatter is not None and formatter.raw_on_request and sent != "formatted"
        if formatter is not None and not offers_raw:
            resolved = _formatted_schema(subschema, formatter)
        else:
            resolved = subschema
            if child is not None:
                below: _Sent = "raw" if offers_raw else sent
                resolved = _annotate(subschema, child, handle_description, below)
            if name in projection.choice_labels:
                resolved = _titled_schema(resolved, projection.choice_labels[name])
        description = _description(projection, name, audience, handle_description)
        if description:
            resolved = {**resolved, "description": description}
        if formatter is not None and offers_raw:
            side = _raw_schema if sent == "raw" else _either_schema
            resolved = side(resolved, formatter)
        annotated[name] = resolved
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


def _either_schema(schema: dict[str, Any], formatter: ValueFormatter) -> dict[str, Any]:
    """A field's unformatted schema, widened to what its formatter produces."""
    carried = {key: schema[key] for key in _CARRIED if key in schema}
    value = {key: stated for key, stated in schema.items() if key not in _CARRIED}
    return {
        **carried,
        "anyOf": [_formatted_schema(value, formatter), _raw_schema(value, formatter)],
    }


def _raw_schema(schema: dict[str, Any], formatter: ValueFormatter) -> dict[str, Any]:
    """A field's unformatted schema, saying so after its own description, and its unit."""
    sentences = [f"Unformatted, sent when {RAW_VALUES_ARGUMENT} is true."]
    if schema.get("description"):
        sentences.insert(0, f"{schema['description'].rstrip('.')}.")
    unit = formatted_unit(formatter)
    if unit:
        sentences.append(f"Formatted: {unit}.")
    return {**schema, "description": " ".join(sentences)}


def _admits_null(schema: dict[str, Any]) -> bool:
    """Whether ``schema`` states that it admits a ``null``, in any spelling."""
    stated = schema.get("type")
    return (
        schema.keys().isdisjoint(_VALUE_KEYWORDS)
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
    if "enum" in schema and any(
        choice_display(value, labels) is not None for value in schema["enum"]
    ):
        titled = {key: value for key, value in schema.items() if key != "enum"}
        return {**titled, "oneOf": [_titled({"const": value}, labels) for value in schema["enum"]]}
    if "oneOf" in schema:
        return {**schema, "oneOf": [_titled(entry, labels) for entry in schema["oneOf"]]}
    return schema


def _titled(entry: dict[str, Any], labels: Mapping[Any, str]) -> dict[str, Any]:
    """A ``oneOf`` entry with the display of its ``const`` as its ``title``, unless it has one."""
    if "const" not in entry or "title" in entry:
        return entry
    display = choice_display(entry["const"], labels)
    return entry if display is None else {**entry, "title": display}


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

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from django.core.exceptions import ImproperlyConfigured

from django_service_specs.types.utils import is_json_native


def checked_json_schema_extra(
    where: str, extra: Any, owned: Mapping[str, tuple[str, ...]]
) -> dict[str, Any] | None:
    """``extra`` as a declaration's own ``dict``, or ``None``; refused if no schema carries it."""
    if extra is None:
        return None
    if not isinstance(extra, Mapping):
        raise ImproperlyConfigured(
            f"{where}: json_schema_extra is {type(extra).__name__}, not a mapping of JSON Schema "
            "keywords to their values."
        )
    named = [key for key in extra if not isinstance(key, str)]
    if named:
        raise ImproperlyConfigured(
            f"{where}: json_schema_extra keys must be strings; got {named!r}. Each is a JSON "
            "Schema keyword."
        )
    stated = sorted(owned.keys() & extra.keys())
    if stated:
        each = " ".join(
            f"json_schema_extra states {key!r}, which the schema takes from "
            f"{' and '.join(owned[key])}."
            for key in stated
        )
        raise ImproperlyConfigured(
            f"{where}: {each} Declare each on its field: json_schema_extra carries only the "
            "keywords no field spells, so the schema never advertises what the declaration "
            "does not say."
        )
    for key, value in extra.items():
        if not is_json_native(value):
            raise ImproperlyConfigured(
                f"{where}: json_schema_extra[{key!r}] is no JSON value: it holds a value of a "
                "type JSON cannot carry, at some depth. Every transport encodes the schema as "
                "JSON; state it as a string, number, boolean, null, list or object."
            )
    return copy.deepcopy(dict(extra))

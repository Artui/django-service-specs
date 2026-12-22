from __future__ import annotations

from collections.abc import Callable
from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string

from django_service_specs.types.json_schema_registry import JsonSchemaRegistry
from django_service_specs.types.utils import check_callable

_MAX_ARRAY_LENGTH = "SERVICE_SPECS_MAX_ARRAY_LENGTH"
# Django's own ``DATA_UPLOAD_MAX_NUMBER_FIELDS``: the line a form body already
# stops at, which a comma-separated query value and a JSON list both pass by.
_DEFAULT_MAX_ARRAY_LENGTH = 1000
_FIELD_SCHEMA_REGISTRY = "SERVICE_SPECS_FIELD_SCHEMA_REGISTRY"
_IMPERSONATION_POLICY = "SERVICE_SPECS_IMPERSONATION_POLICY"


def max_array_length() -> int | None:
    """``SERVICE_SPECS_MAX_ARRAY_LENGTH``: the most elements an array takes by default."""
    value: Any = getattr(settings, _MAX_ARRAY_LENGTH, _DEFAULT_MAX_ARRAY_LENGTH)
    if value is not None and not (type(value) is int and value >= 0):
        raise ImproperlyConfigured(
            f"{_MAX_ARRAY_LENGTH} must be a non-negative int or None; got {value!r}. It is the "
            "most elements an array takes where its parameter declares no max_length."
        )
    return value


def field_schema_registry() -> JsonSchemaRegistry | None:
    """``SERVICE_SPECS_FIELD_SCHEMA_REGISTRY``: the project's field schema rules, or ``None``."""
    registry = _named_by(_FIELD_SCHEMA_REGISTRY, "a JsonSchemaRegistry")
    if registry is None:
        return None
    if not isinstance(registry, JsonSchemaRegistry):
        raise ImproperlyConfigured(
            f"{_FIELD_SCHEMA_REGISTRY} names {getattr(settings, _FIELD_SCHEMA_REGISTRY)!r}, a "
            f"{type(registry).__name__}, not a JsonSchemaRegistry."
        )
    return registry


def impersonation_policy() -> Callable[[Any, Any], bool] | None:
    """``SERVICE_SPECS_IMPERSONATION_POLICY``: who may impersonate whom, or ``None`` for no one."""
    policy = _named_by(_IMPERSONATION_POLICY, "a function taking (actor, subject)")
    if policy is None:
        return None
    if isinstance(policy, type):
        raise ImproperlyConfigured(
            f"{_IMPERSONATION_POLICY} names the class {policy.__name__}, and an instance of it "
            "reads as a yes for everyone. Name a function, or an instance that can be called."
        )
    check_callable(policy, label=_IMPERSONATION_POLICY, sync=True)
    return policy


def _named_by(setting: str, expected: str) -> Any:
    """What the dotted path in ``setting`` names, or ``None`` where it is unset."""
    path: Any = getattr(settings, setting, None)
    if path is None:
        return None
    if not isinstance(path, str):
        raise ImproperlyConfigured(
            f"{setting} must be the dotted path to {expected}; got {path!r}."
        )
    try:
        return import_string(path)
    except ImportError as error:
        raise ImproperlyConfigured(
            f"{setting} names {path!r}, which cannot be imported: {error}"
        ) from error

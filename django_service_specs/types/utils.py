from __future__ import annotations

import inspect
import re
from collections.abc import Mapping
from datetime import timedelta
from types import MappingProxyType
from typing import Any, Final

from django.core.exceptions import ImproperlyConfigured
from django.utils.dateparse import parse_duration

from django_service_specs.types.impersonating import Impersonating
from django_service_specs.types.is_async import is_async


def gettext_noop(message: str) -> str:
    """Mark ``message`` as a msgid and return it unchanged."""
    return message


SHAPES: Final = "shapes"
"""The pool name the call's shape values travel under: ``PresentationContext.shapes``."""

# What a refusal of a parameter named ``shapes`` adds, for the declaration that
# predates the seed: the one reserved name a project is likely to have used for
# a parameter of its own, so the refusal says what to name it instead and how to
# read the values now. It follows "rename the parameter." in ``check_reserved``'s
# message, so it begins by saying what to rename it to. ``PoolSeeds.extend``
# words its own suffix, since a registered seed is no parameter.
SHAPES_RENAME: Final = (
    " Name it for what it holds ('fields', 'query'): 'shapes' is reserved for the seed "
    "holding the call's shape values by name, and a callable that reads them declares "
    "'shapes'."
)

CALL_SEEDS_NOTE: Final = " 'request' and 'view' are the call's own, read off its context."
"""What a refusal of a parameter of either name adds, in one wording wherever it is refused.

The refusal when a spec is built always ends with it
(test_one_nobody_marked_is_refused_when_the_spec_is_built asserts it).
Dispatch's refusal on every call and a transport's server arguments end
with it only where no seed of the name is registered, since a registered
seed is then what the parameter meets; so a consumer matching it matches
each refusal on a mount registering neither name. It sits beside ``SHAPES_RENAME``, the other
suffix a parameter's refusal adds.
"""

# The pool names dispatch seeds per call rather than per process: the validated
# input (``data``), the resolved target (``instance``, ``collection``), and the
# values only a later step has - the service's return, as ``result`` and
# ``instance`` in an output selector's pool, and the queryset being shaped, as
# ``queryset`` in ``extend_queryset``'s. ``shapes`` is here too: what the caller
# sent for the spec's shapes is an argument of this call, and a condition
# reading it would let the caller decide whether the operation is available
# (test_a_condition_naming_the_shapes_is_refused_at_its_declaration).
# An affordance condition reading one of them is a rule
# about *this call*, and could never be answered without attempting the call,
# which is the one thing an affordance exists to allow. The declaration refuses
# a callable naming them, and ``ambient_pool`` withholds them from one that takes
# ``**kwargs``, so the two cannot disagree about what a condition may see.
#
# Written out rather than derived from ``RESERVED_POOL_SEEDS``, because ``types/``
# imports nothing outside ``types/``. The rest of the reserved names - ``user``,
# ``progress``, ``impersonator`` and ``call_context`` - are ambient, and
# ``tests/types/test_utils.py`` holds the partition, so a name reserved later has
# to be placed on one side of it.
#
# ``serializer`` is djangorestframework-services' per-call name for the bound
# input serializer, which this kernel never seeds. It stays here because that
# package re-exports these functions in place of its own, and hands them a pool
# with ``serializer`` in it and a reserved set naming it: without it, a condition
# taking ``**kwargs`` would be handed the call's input there.
PER_CALL_POOL_NAMES: Final = frozenset(
    {"data", "instance", "collection", "result", "queryset", SHAPES, "serializer"}
)


CALL_CONTEXT: Final = "call_context"
"""The pool name the call's context travels under."""

IMPERSONATOR: Final = "impersonator"
"""The pool name an impersonated call's actor travels under."""

# The pool names a callable is handed only by naming them: one taking
# ``**kwargs`` for the rest of the pool never receives them. Read by
# ``resolve_callable_kwargs``, the one binder every pool-resolved callable goes
# through, so a catch-all at any seat - a provider, a selector, a precondition,
# an affordance condition, the service - forwards what it forwarded before the
# name was reserved. Every published transport resolves onto a new release of
# this package, and a catch-all passing its ``**kwargs`` into a strict callable
# would raise on one key more. Ambient all the same: a condition naming the
# call's context is handed it, as a provider naming it is. ``shapes`` for the
# same reason: a selector forwarding its ``**kwargs`` into ``filter()`` would
# otherwise be handed a key no model has
# (test_a_catch_all_is_never_handed_the_shapes), and ``impersonator`` for
# both reasons.
BY_NAME_ONLY_POOL_NAMES: Final = frozenset({CALL_CONTEXT, SHAPES, IMPERSONATOR})


def seen_as(principal: Any) -> Any:
    """Whom a call's stages and checks see as its principal: an impersonation's subject."""
    return principal.subject if isinstance(principal, Impersonating) else principal


def impersonator_of(principal: Any) -> Any:
    """The actor behind an impersonation, or ``None`` for any other principal."""
    return principal.actor if isinstance(principal, Impersonating) else None


def is_row_condition(when: Any) -> bool:
    """True when an affordance's ``when`` is an ORM expression - a condition on the row."""
    return hasattr(when, "resolve_expression")


def affordance_alias(name: str, code: str) -> str:
    """The annotation a row carries one affordance's answer under."""
    return f"affordance__{name}__{code}"


def is_json_native(value: Any) -> bool:
    """Whether ``value`` survives the JSON encoding every transport performs on a schema."""
    if value is None or isinstance(value, (str, int, float)):
        return True
    if isinstance(value, (list, tuple)):
        return all(is_json_native(item) for item in value)
    if isinstance(value, dict):
        return all(isinstance(key, str) and is_json_native(item) for key, item in value.items())
    return False


# The keywords a ``Parameter``'s node in ``parameters_schema`` can state from the
# parameter's own fields, each with the fields that state it. Fixed per class,
# never per instance or per setting: a keyword is refused in ``json_schema_extra``
# whether or not this parameter, this policy or this setting makes the builder
# state it, so a declaration is valid or not once, where it is written, rather
# than on the day the cap comes on or a spec moves to ``REJECT``. ``maxItems``
# is stated from ``SERVICE_SPECS_MAX_ARRAY_LENGTH`` when ``max_length`` is
# absent, and ``additionalProperties`` from the spec's unknown-arguments policy;
# both describe what those fields bound. ``const`` is the one keyword the
# builder never states: a single accepted value, which is the choices' to
# declare. test_the_keywords_refused_are_the_ones_the_builder_states holds the
# rest to what the builder states, both ways.
PARAMETER_SCHEMA_KEYWORDS: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {
        "type": ("type", "nullable"),
        "items": ("items",),
        "minItems": ("min_length",),
        "maxItems": ("max_length",),
        "properties": ("fields",),
        "required": ("fields",),
        "additionalProperties": ("fields",),
        "format": ("format",),
        "minimum": ("minimum",),
        "maximum": ("maximum",),
        "enum": ("choices", "choice_labels"),
        "anyOf": ("choices", "choice_labels"),
        "const": ("choices", "choice_labels"),
        "default": ("default",),
        "description": ("help",),
    }
)

# As above, for an ``OutputField``'s node in ``output_schema``. Its choices are
# ``oneOf`` where a parameter's are ``anyOf``, and its prose is a ``title`` from
# its ``label`` where a parameter's is a ``description`` from its ``help``.
OUTPUT_FIELD_SCHEMA_KEYWORDS: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {
        "type": ("type", "nullable"),
        "items": ("items",),
        "properties": ("fields",),
        "required": ("fields",),
        "format": ("format",),
        "enum": ("choices",),
        "oneOf": ("choices",),
        "const": ("choices",),
        "title": ("label",),
    }
)


def check_callable(value: Any, *, label: str, sync: bool = False) -> None:
    """Refuse a value that is not callable, and under ``sync`` one that is ``async def``."""
    if not callable(value):
        raise ImproperlyConfigured(f"{label} must be callable; got {type(value).__name__}.")
    if sync and (is_async(value) or inspect.isasyncgenfunction(value)):
        raise ImproperlyConfigured(
            f"{label} is {callable_name(value)}, an async callable. It is called from sync code "
            "and never awaited, on both entry points; declare it with def, since adispatch "
            "already runs it off the event loop."
        )


def callable_name(value: Any) -> str:
    """A callable's own name, or its type's for an instance or a ``functools.partial``."""
    return getattr(value, "__qualname__", None) or type(value).__name__


_YEARS_AND_WEEKS: Final = re.compile(r"([-+]?)P(?:(\d+)Y)?(?:(\d+(?:[.,]\d+)?)W)?(.*)")


def parse_iso_duration(value: str) -> timedelta | None:
    """Django's ``parse_duration``, plus years (``P1Y``) as 365 days, weeks (``P1.5W``) as 7."""
    match = _YEARS_AND_WEEKS.fullmatch(value)
    if match is None:
        return parse_duration(value)
    sign, years, weeks, rest = match.groups()
    remainder = parse_duration(f"{sign}P{rest}")
    if remainder is None:
        return None
    span = timedelta(days=365 * int(years or 0), weeks=float((weeks or "0").replace(",", ".")))
    return remainder - span if sign == "-" else remainder + span

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from typing import Any, Final

from django.core.exceptions import ImproperlyConfigured
from django.db.models import IntegerField
from django.utils.translation import gettext

from django_service_specs.adapters.filters.filter_set_parameters import filter_set_parameters
from django_service_specs.adapters.filters.utils import import_django_filters, range_suffixes
from django_service_specs.parameters.coded_message import CodedMessage
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.utils import (
    WIDEST_INTEGER,
    choices_past_their_columns,
    coded_messages,
    integer_range_refusal,
    path_column,
)
from django_service_specs.pool.utils import pool_kwargs, required_keywords
from django_service_specs.selectors.is_queryset import is_queryset
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.types.utils import CALL_CONTEXT, SHAPES, callable_name
from django_service_specs.validation.utils import filter_set_filters


def call_keywords(
    fn: Callable[..., Any], pool: Mapping[str, Any], *, fillable: frozenset[str]
) -> dict[str, Any]:
    """The keywords ``fn`` is called with, refusing a parameter the caller left unfilled."""
    missing = [name for name in required_keywords(fn) if name not in pool and name in fillable]
    if missing:
        raise InvalidArguments(
            {
                name: [CodedMessage(gettext("This field is required."), "required")]
                for name in missing
            }
        )
    return pool_kwargs(fn, pool)


def apply_shaping(
    queryset: Any,
    spec: SelectorSpec,
    pool: Mapping[str, Any],
    *,
    annotations: Mapping[str, Any] | None,
    source_label: str,
    fillable: frozenset[str],
    served: frozenset[str] = frozenset(),
) -> Any:
    """``shape_queryset``, with the annotations it applies named by the caller."""
    if (
        spec.select_related is None
        and spec.prefetch_related is None
        and annotations is None
        and spec.extend_queryset is None
        and spec.filter_set is None
    ):
        return queryset
    if not is_queryset(queryset):
        raise ImproperlyConfigured(
            "select_related / prefetch_related / annotations / extend_queryset "
            f"/ filter_set are set on the spec but {source_label} returned "
            f"{type(queryset).__name__}, which is not a Django QuerySet. Drop "
            "the shaping fields or have the callable return a QuerySet."
        )
    if spec.select_related is not None:
        queryset = queryset.select_related(*spec.select_related)
    if spec.prefetch_related is not None:
        queryset = queryset.prefetch_related(*spec.prefetch_related)
    if annotations is not None:
        queryset = queryset.annotate(**annotations)
    if spec.extend_queryset is not None:
        extend_pool = {**pool, "queryset": queryset}
        queryset = _settled(
            spec.extend_queryset,
            spec.extend_queryset(
                **call_keywords(spec.extend_queryset, extend_pool, fillable=fillable)
            ),
        )
    if spec.filter_set is not None:
        label = f"{source_label.removesuffix('.selector')}.filter_set"
        queryset = _filtered(spec.filter_set, queryset, pool, served=served, label=label)
    return queryset


def _settled(extend_queryset: Callable[..., Any], queryset: Any) -> Any:
    """``extend_queryset``'s return, refusing one that is still to be awaited."""
    if inspect.isawaitable(queryset) or inspect.isasyncgen(queryset):
        if inspect.iscoroutine(queryset):
            queryset.close()
        name = getattr(extend_queryset, "__qualname__", None) or type(extend_queryset).__name__
        raise ImproperlyConfigured(
            f"extend_queryset {name} answered with an awaitable ({type(queryset).__name__}) "
            "where a queryset was asked for. It is called from sync code and never "
            "awaited, so the value is refused rather than shaped; declare it with def "
            "and return the queryset."
        )
    return queryset


def _filtered(
    filter_set: Any, queryset: Any, pool: Mapping[str, Any], *, served: frozenset[str], label: str
) -> Any:
    """``queryset`` narrowed by ``filter_set``, from the arguments its filters read."""
    call_context = pool.get(CALL_CONTEXT)
    data = _filter_data(filter_set, pool, call_context=call_context)
    bound = filter_set(**_keywords(filter_set, pool), data=data, queryset=queryset)
    unread = _unread(filter_set, bound, pool, call_context=call_context)
    ignored = sorted(name for name in unread if name in served)
    if ignored:
        raise ImproperlyConfigured(
            f"{label} ({callable_name(filter_set)}) leaves out {ignored} for this call, through "
            "filters_for_call or its own __init__, and the server filled each one: a kwargs "
            "provider or extra_kwargs. The FilterSet would ignore the server's value, so a "
            "scope the server sets would be dropped. Declare the filter to every call the "
            "server fills it on, or fill it elsewhere."
        )
    if unread:
        raise InvalidArguments(unread)
    beyond = _choices_past_their_columns(bound)
    if beyond or not bound.is_valid():
        errors = {**bound.errors.as_data(), **beyond}
        raise InvalidArguments({name: coded_messages(found) for name, found in errors.items()})
    past = _past_their_columns(bound, queryset)
    if past:
        raise InvalidArguments(past)
    return bound.qs


def _keywords(filter_set: Any, pool: Mapping[str, Any]) -> dict[str, Any]:
    """What ``filter_set``'s constructor names from ``pool``, and ``request`` as before."""
    named = {
        param.name
        for param in inspect.signature(filter_set).parameters.values()
        if param.kind in _BY_KEYWORD
    }
    seen = {name: value for name, value in pool.items() if name not in FILTER_SET_NOT_HANDED}
    return {
        name: value
        for name, value in pool_kwargs(filter_set, seen).items()
        if name in named or name == "request"
    }


# What django-filter's constructor takes that the kernel hands itself, or never:
# ``data`` and ``queryset`` are the call's own, ``prefix`` a form's, ``shapes``
# a spec's (test_a_filter_naming_the_shapes_is_handed_none).
FILTER_SET_NOT_HANDED: Final = frozenset({"data", "queryset", "prefix", SHAPES})
_BY_KEYWORD: Final = (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)


def _unread(
    filter_set: Any, bound: Any, pool: Mapping[str, Any], *, call_context: dict[str, Any] | None
) -> dict[str, Any]:
    """Each filter argument sent that the call's declaration or the bound instance does not read."""
    declared = _argument_names(filter_set_filters(filter_set, call_context=call_context))
    bound_filters = getattr(bound, "filters", None)
    read = declared if bound_filters is None else _argument_names(bound_filters)
    every = _argument_names(getattr(filter_set, "base_filters", None) or {})
    return {
        name: [CodedMessage(gettext("Unknown argument."), "unknown")]
        for name in pool
        if name in every and (name not in declared or name not in read)
    }


def _argument_names(filters: Mapping[str, Any]) -> frozenset[str]:
    """The argument names ``filters`` read: a range filter's one per bound."""
    return frozenset(
        f"{name}_{suffix}" if suffix else name
        for name, filter_obj in filters.items()
        for suffix in (range_suffixes(filter_obj) or ("",))
    )


def _choices_past_their_columns(bound: Any) -> dict[str, Any]:
    """Each model choice filter sent a key no row's column can hold, taken off ``bound``'s form."""
    if not isinstance(bound, import_django_filters().FilterSet):
        return {}
    beyond = choices_past_their_columns(bound.form)
    for name in beyond:
        del bound.form.fields[name]
    return beyond


def _past_their_columns(bound: Any, queryset: Any) -> dict[str, Any]:
    """Each argument holding a number no integer column can hold, and its refusal."""
    refusals: dict[str, Any] = {}
    if not isinstance(bound, import_django_filters().FilterSet):
        return refusals
    for name, filter_obj in bound.filters.items():
        if filter_obj.method is not None:
            continue
        column = path_column(queryset.model, filter_obj.field_name)
        if not isinstance(column, IntegerField) or not getattr(
            column.get_lookup(filter_obj.lookup_expr), "prepare_rhs", False
        ):
            continue
        for key, index, value in _sent(name, filter_obj, bound.form.cleaned_data.get(name)):
            try:
                number = column.get_prep_value(value)
            except (TypeError, ValueError):
                continue
            refusal = integer_range_refusal(number, WIDEST_INTEGER)
            if refusal is None:
                continue
            if index is None:
                refusals[key] = coded_messages([refusal])
            else:
                refusals.setdefault(key, {})[index] = coded_messages([refusal])
    return refusals


def _sent(name: str, filter_obj: Any, value: Any) -> list[tuple[str, int | None, Any]]:
    """Each value a filter's cleaned ``value`` holds, with the argument it came in."""
    if isinstance(value, slice):
        keyed = [
            (f"{name}_{suffix}", None, end)
            for suffix, end in zip(
                range_suffixes(filter_obj), (value.start, value.stop), strict=False
            )
        ]
    elif isinstance(value, list):
        keyed = [(name, index, element) for index, element in enumerate(value)]
    else:
        keyed = [(name, None, value)]
    return [entry for entry in keyed if entry[2] is not None]


def _filter_data(
    filter_set: Any, pool: Mapping[str, Any], *, call_context: dict[str, Any] | None
) -> dict[str, Any]:
    """The pool's value for each filter declared to the call, as django-filter reads it."""
    names = filter_set_parameters(filter_set, call_context=call_context).names()
    data = {name: value for name, value in pool.items() if name in names}
    if not data:
        return data
    module = import_django_filters()
    for name, filter_obj in filter_set_filters(filter_set, call_context=call_context).items():
        value = data.get(name)
        if isinstance(filter_obj, module.BaseCSVFilter) and isinstance(value, list):
            data[name] = ",".join(str(element) for element in value)
    return data

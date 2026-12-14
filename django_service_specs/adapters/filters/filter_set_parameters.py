from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

import django
from django.utils.functional import Promise

from django_service_specs.adapters.filters.utils import import_django_filters, range_suffixes
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.validation.utils import filter_set_filters

_NUMBER_BOUND = 1e50
"""The bound on every decimal a FilterSet reads: django-filter's own.

``NumberFilter.get_max_validator`` returns ``MaxValueValidator(1e50)``, and it
is the only bound django-filter puts on a number. A range's two
``DecimalField`` bounds have none, and nothing bounds a number filter from
below, so either side past it reached the integer field's ``int()`` and built
every digit of the value: ``"1E+999999999"`` held a worker for minutes. Kept a
``float``, as django-filter's is, so the line falls where its validator draws
it. The minimum is the same bound mirrored: the kernel's own, with no
django-filter counterpart, because the cost is the same on either side.
"""


def filter_set_parameters(
    filter_set: Any, *, call_context: dict[str, Any] | None = None
) -> Parameters:
    """The arguments a ``FilterSet`` reads, as the Parameters a caller sends.

    This is what lets a filter be a read like any other: the schema describes
    it, the closed argument set admits it, the shape check judges it and each
    transport accepts it, all from the declaration rather than from
    django-filter. ``SelectorSpec`` puts these after its own ``reads``.

    **Named as django-filter reads them**, because a Parameter describes what a
    caller sends and the FilterSet is what receives it. A range filter
    (``RangeFilter``, ``DateFromToRangeFilter`` and the rest) reads one key per
    bound - ``price_min`` and ``price_max``, ``joined_after`` and
    ``joined_before`` - so it is one Parameter per bound, never an object
    called ``price`` that no FilterSet reads. A CSV filter (``BaseInFilter``,
    ``BaseRangeFilter``) reads one key holding several values, and is an array;
    its widget takes a list as it takes ``"1,2"``. A choice filter offers its
    values, flattened out of any group, as ``integer`` when every value is an
    ``int`` and otherwise as the strings Django's ``ChoiceField`` compares, each
    with the label it was declared with as its ``choice_labels``, so the schema
    names it for a reader; a choice set built by a callable, and a related row's
    key, offer only ``string``. Every other filter is its scalar: ``boolean``, a ``date``,
    ``date-time`` or ``duration`` string, and ``string`` for the rest. **A number filter, and
    each bound of a numeric range, is a** ``decimal`` **string**, because its
    form field is a ``DecimalField`` and reads one exactly, where a float read
    on the way loses a key past ``2**53``; a JSON number is still taken. **So
    is each value of a CSV number filter**: an array whose ``format`` and
    bounds describe each element, as its choices would, so a fraction keeps
    every digit it was sent with and ``?pks=1,2`` still splits over HTTP,
    since no decimal holds a comma. **Each decimal is bounded**,
    ``minimum=-1e50`` and ``maximum=1e50``, a CSV filter's values each: the
    line django-filter's number filter draws above, drawn below too and on a
    range's bounds, which it leaves open. A value past it is refused by the
    shape check, at its index in a CSV filter's list, before it reaches the
    database's integer conversion, which builds every digit of
    ``"1E+999999999"``.

    **Every one is optional**, because a filter narrows a read and never
    stands between a caller and it. ``help`` is the author's ``help_text`` when
    there is one; otherwise it says what the filter matches when the
    argument's name does not (``min_pk`` is ``pk`` with ``gte``), and for a
    bound, which bound of which field it is.

    Two filters that read one key - a range ``joined`` and a filter called
    ``joined_after`` - are refused, as any two Parameters of one name are,
    because django-filter would hand one value to both.

    An object whose ``base_filters`` is missing, empty or ``None`` declares
    nothing, and is read without django-filter. A
    [`SelectorSpec`][django_service_specs.specs.selector_spec.SelectorSpec]
    refuses one as its ``filter_set`` unless it is a django-filter
    ``FilterSet`` class, since none of the caller's data would be handed to
    it. Reading any filter needs the ``[filter]`` extra.

    **Declared per call.** Handed ``None``, the default, this describes every
    one of ``base_filters``: the declaration made to no call, which is a
    ``SelectorSpec``'s ``reads``. Handed a call's ``call_context``, it
    describes only the filters the ``FilterSet`` declares to that call, where
    it opts in with a classmethod naming the keyword:

    ```python
    class NoteFilters(django_filters.FilterSet):
        title = django_filters.CharFilter()
        owner = django_filters.ModelChoiceFilter(queryset=User.objects.all())

        @classmethod
        def filters_for_call(cls, *, call_context):
            if call_transport(call_context) == "mcp":
                return ("title",)
            return tuple(cls.base_filters)
    ```

    It answers the names of the ``base_filters`` the call may send, in any
    order; the Parameters keep ``base_filters``' order, and a name not among
    them is refused with ``ImproperlyConfigured``. It is asked only with a
    dict, and only where it names ``call_context`` as a keyword, as
    [`validator_parameters`][django_service_specs.validation.validator_parameters.validator_parameters]
    asks a Validator (test_a_classmethod_not_naming_call_context_is_never_asked);
    a ``FilterSet`` without it declares every filter to every call.

    A declaration reads the transport stamp, with ``call_transport``, and may
    read an entry a project adds to the call context, where its transport lets
    it. Read one with ``.get``, never ``[...]``, and let a missing entry mean
    the narrow set: a transport's registration and default listing describe a
    tool to no caller, so the entry is absent there and ``[...]`` raises
    ``KeyError``. That listing can then offer fewer filters than a call
    carrying the entry admits. A declaration never reads
    ``call_context["request"]``: a listing is described with no request on
    either agent route, so one reading it could advertise one set and admit
    another. An entry is the project's own value, which a transport may put in
    a listing's context as well as a call's.
    """
    base_filters = filter_set_filters(filter_set, call_context=call_context)
    if not base_filters:
        return Parameters()
    module = import_django_filters()
    return Parameters(
        tuple(
            parameter
            for name, filter_obj in base_filters.items()
            for parameter in _parameters_for(module, name, filter_obj)
        )
    )


def _parameters_for(module: Any, name: str, filter_obj: Any) -> Iterator[Parameter]:
    """The one Parameter a filter reads, or one per bound for a range."""
    field_name: str = getattr(filter_obj, "field_name", None) or name
    extra: dict[str, Any] = getattr(filter_obj, "extra", None) or {}
    help_text: Any = extra.get("help_text")
    suffixes = range_suffixes(filter_obj)
    if suffixes:
        type_, format_ = _bound_type(module, filter_obj)
        minimum, maximum = _bounds(format_)
        for suffix in suffixes:
            yield Parameter(
                f"{name}_{suffix}",
                type_,
                format=format_,
                help=str(help_text) if help_text else f"The `{suffix}` bound of `{field_name}`.",
                minimum=minimum,
                maximum=maximum,
            )
        return
    help_ = _help(name, field_name, filter_obj, help_text)
    offered = _choices(extra)
    if isinstance(filter_obj, (module.BaseCSVFilter, module.MultipleChoiceFilter)):
        if offered is not None:
            type_, values, labels = offered
            yield Parameter(
                name, "array", items=type_, choices=values, choice_labels=labels, help=help_
            )
            return
        items, format_ = _element(module, filter_obj)
        minimum, maximum = _bounds(format_)
        yield Parameter(
            name,
            "array",
            items=items,
            format=format_,
            help=help_,
            minimum=minimum,
            maximum=maximum,
        )
    elif offered is not None:
        type_, values, labels = offered
        yield Parameter(name, type_, choices=values, choice_labels=labels, help=help_)
    else:
        type_, format_ = _scalar(module, filter_obj)
        minimum, maximum = _bounds(format_)
        yield Parameter(name, type_, format=format_, help=help_, minimum=minimum, maximum=maximum)


def _help(name: str, field_name: str, filter_obj: Any, help_text: Any) -> str | None:
    """What the filter matches, when the argument's own name does not say."""
    if help_text:
        return str(help_text)
    lookup: str = getattr(filter_obj, "lookup_expr", None) or "exact"
    if field_name == name and lookup == "exact":
        return None
    return f"Matches `{field_name}` with the `{lookup}` lookup."


def _scalar(module: Any, filter_obj: Any) -> tuple[str, str | None]:
    """The JSON type and format of one value a filter reads; subclasses before bases."""
    if isinstance(filter_obj, module.BooleanFilter):
        return "boolean", None
    if isinstance(filter_obj, module.DateTimeFilter):
        return "string", "date-time"
    if isinstance(filter_obj, module.DateFilter):
        return "string", "date"
    if isinstance(filter_obj, module.DurationFilter):
        return "string", "duration"
    if isinstance(filter_obj, module.NumberFilter):
        return "string", "decimal"
    return "string", None


def _element(module: Any, filter_obj: Any) -> tuple[str, str | None]:
    """The JSON type and format of each value a CSV filter reads."""
    type_, format_ = _scalar(module, filter_obj)
    return type_, (format_ if format_ == "decimal" else None)


def _bound_type(module: Any, filter_obj: Any) -> tuple[str, str | None]:
    """The type of each bound of a range filter."""
    if isinstance(filter_obj, module.DateTimeFromToRangeFilter):
        return "string", "date-time"
    if isinstance(filter_obj, module.DateFromToRangeFilter):
        return "string", "date"
    if isinstance(filter_obj, module.TimeRangeFilter):
        return "string", None
    if isinstance(filter_obj, (module.RangeFilter, module.NumericRangeFilter)):
        return "string", "decimal"
    return "string", None


def _bounds(format_: str | None) -> tuple[float | None, float | None]:
    """``minimum`` and ``maximum`` for a decimal, and nothing for any other value."""
    if format_ == "decimal":
        return -_NUMBER_BOUND, _NUMBER_BOUND
    return None, None


def _choices(
    extra: dict[str, Any],
) -> tuple[str, tuple[Any, ...], tuple[tuple[Any, str], ...] | None] | None:
    """The type, values and labels a choice filter offers, or ``None`` when it offers none here."""
    choices: Any = extra.get("choices")
    if not choices or callable(choices):
        return None
    pairs = tuple(_labelled(choices))
    if all(type(value) is int for value, _label in pairs):
        type_ = "integer"
    else:
        type_ = "string"
        pairs = tuple((str(value), label) for value, label in pairs)
    labels = tuple(pair for pair in pairs if pair[1] is not None)
    return type_, tuple(value for value, _label in pairs), labels or None


# What holds a named group's choices as a choice's second element. A list or a tuple
# on every Django; a mapping from 5.0, whose ``normalize_choices`` reads one as the
# group's choices. Django 4.2 takes it for the choice's label and accepts the group's
# name as a value, so counting it a group there would offer ``draft`` to a form that
# refuses it. A ternary rather than an ``if``, so both jobs run the same lines
# (test_a_group_spelling_offers_what_the_filter_s_own_field_accepts).
_GROUPS: tuple[type, ...] = (tuple, list, Mapping) if django.VERSION >= (5, 0) else (tuple, list)


def _labelled(choices: Any) -> Iterator[tuple[Any, Any]]:
    """Each value of a choices list with its label: ``None`` for a bare value, which has none."""
    for choice in choices.items() if isinstance(choices, Mapping) else choices:
        if not isinstance(choice, (tuple, list)):
            yield choice, None
        elif isinstance(choice[1], _GROUPS):
            yield from _labelled(choice[1])
        else:
            yield choice[0], choice[1] if isinstance(choice[1], (str, Promise)) else None

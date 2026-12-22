from __future__ import annotations

import warnings
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import Field
from typing import Any

from django.core.exceptions import ImproperlyConfigured

from django_service_specs.output.presenter import Presenter
from django_service_specs.parameters.parameters import Parameters
from django_service_specs.pool.call_seeds import CALL_SEEDS
from django_service_specs.pool.provider_keys import provider_keys
from django_service_specs.pool.reserved_pool_seeds import RESERVED_POOL_SEEDS
from django_service_specs.pool.utils import return_unresolved, taken_keywords
from django_service_specs.specs.context_arguments import ContextArguments
from django_service_specs.specs.untyped_provider_overwrite_warning import (
    UntypedProviderOverwriteWarning,
)
from django_service_specs.specs.untyped_provider_warning import UntypedProviderWarning
from django_service_specs.types.unset import UNSET
from django_service_specs.types.utils import (
    CALL_SEEDS_NOTE,
    SHAPES,
    SHAPES_RENAME,
    callable_name,
    check_callable,
)


def check_changes(declared: tuple[Field[Any], ...], changes: Iterable[str], *, label: str) -> None:
    """Refuse a ``derive`` change naming anything but a field an author declares."""
    own = {declared_field.name for declared_field in declared}
    unknown = sorted(name for name in changes if name not in own or name.startswith("_"))
    if unknown:
        named = ", ".join(repr(name) for name in unknown)
        raise TypeError(f"{label}.derive() takes the spec's own fields, and not {named}.")


def check_providers(spec: Any, names: tuple[str, ...], *, label: str) -> None:
    """Refuse a provider field holding anything but a sync callable; ``None`` declares none."""
    for name in names:
        value = getattr(spec, name)
        if value is not None:
            check_callable(value, label=f"{label}.{name}", sync=True)


def check_preconditions(
    preconditions: Sequence[Callable[..., None]] | None, *, label: str
) -> tuple[Callable[..., None], ...] | None:
    """Normalize ``preconditions`` to a tuple in declaration order, refusing what is not one."""
    if preconditions is None:
        return None
    if isinstance(preconditions, str | bytes) or not isinstance(preconditions, Sequence):
        raise ImproperlyConfigured(
            f"{label}.preconditions takes a sequence of callables; got "
            f"{type(preconditions).__name__}. Wrap a single one in a list: preconditions=[...]."
        )
    declared = tuple(preconditions)
    for index, precondition in enumerate(declared):
        check_callable(precondition, label=f"{label}.preconditions[{index}]", sync=True)
    return declared


def check_presenter(presenter: Presenter | None, *, label: str) -> None:
    """Refuse a presenter that is not a ``Presenter``, or whose methods are async."""
    if presenter is None:
        return
    if not isinstance(presenter, Presenter):
        raise ImproperlyConfigured(
            f"{label}.presenter is {describe(presenter)}, which is not a Presenter instance."
        )
    for method in ("present", "presented", "presented_rows"):
        check_callable(getattr(presenter, method), label=f"{label}.presenter.{method}", sync=True)


def check_metadata(metadata: Mapping[str, Any] | None, *, label: str) -> None:
    if metadata is not None and not isinstance(metadata, Mapping):
        raise ImproperlyConfigured(
            f"{label}.metadata must be a mapping; got {type(metadata).__name__}."
        )


def check_allow_impersonation(value: Any, *, label: str) -> None:
    """Refuse an ``allow_impersonation`` that is no bool, which would be read for truth."""
    if not isinstance(value, bool):
        raise ImproperlyConfigured(
            f"{label}.allow_impersonation must be True or False; got {describe(value)}."
        )


def check_context_arguments(value: Any, beside: Parameters, *, label: str) -> None:
    """Refuse ``context_arguments`` of another type, or naming a parameter in ``beside``."""
    if value is None:
        return
    if not isinstance(value, ContextArguments):
        raise ImproperlyConfigured(
            f"{label}.context_arguments must be ContextArguments; got {describe(value)}."
        )
    taken = sorted(value.parameters.names() & beside.names())
    if taken:
        raise ImproperlyConfigured(
            f"{label}.context_arguments declares {taken}, which the {label} also takes as a "
            "parameter. A context argument is taken off the call, so the parameter would never "
            "be filled; rename one."
        )


def context_parameters(spec: Any) -> Parameters:
    """What ``spec``'s ``context_arguments`` take of the caller; none where it declares none."""
    declared: ContextArguments | None = spec.context_arguments
    return Parameters() if declared is None else declared.parameters


def check_reserved(parameters: Parameters, *, label: str) -> Parameters:
    """Refuse a parameter named after a pool seed, and return the parameters."""
    taken = sorted(parameters.names() & RESERVED_POOL_SEEDS)
    if taken:
        hint = SHAPES_RENAME if SHAPES in taken else ""
        raise ImproperlyConfigured(
            f"{label} declares the parameter(s) {taken}, which dispatch seeds itself. "
            f"An argument must never outrank a seeded value; rename the parameter.{hint}"
        )
    return parameters


def check_call_seeds(parameters: Parameters, *, label: str, reflected_seated: bool) -> None:
    """Refuse a parameter named ``request`` or ``view`` that the call's seat does not fill."""
    taken = sorted(
        param.name
        for param in parameters
        if param.name in CALL_SEEDS and not (reflected_seated and param.reflected)
    )
    if taken:
        hint = (
            " Mark a read reflected=True for its callable to be handed the call's own."
            if reflected_seated
            else ""
        )
        raise ImproperlyConfigured(
            f"{label} declares the parameter(s) {taken}, which dispatch hands every callable "
            "on every mount. A reserved name is never a caller's argument; "
            f"rename the parameter.{hint}{CALL_SEEDS_NOTE}"
        )


def describe(value: Any) -> str:
    """A refusal's name for what was declared: ``the class X`` for a class, else its type's name."""
    return f"the class {value.__name__}" if isinstance(value, type) else type(value).__name__


_DERIVING: ContextVar[bool] = ContextVar("deriving", default=False)


@contextmanager
def deriving() -> Generator[None]:
    """Build a derived spec without warning again of the provider its source was warned of."""
    token = _DERIVING.set(True)
    try:
        yield
    finally:
        _DERIVING.reset(token)


def warn_untyped_provider(
    run: Callable[..., Any],
    provider: Callable[..., Any] | None,
    reads: Parameters,
    *,
    label: str,
    also_takes: Callable[..., Any] | None = None,
) -> None:
    """Warn when untyped ``provider`` relaxes or may overwrite a read it does not take by name."""
    if (
        _DERIVING.get()
        or provider is None
        or provider_keys(provider) is not None
        or return_unresolved(provider)
    ):
        return
    own = taken_keywords(provider)
    taken = own | taken_keywords(also_takes)
    demanded = {read.name for read in reads if read.required and read.default is UNSET}
    relaxed = sorted(name for name in demanded if name not in taken)
    overwritten = sorted(read.name for read in reads if read.name not in demanded | own)
    named = f"{label} of {callable_name(run)}, {callable_name(provider)},"
    if relaxed:
        warnings.warn(
            f"{named} does not annotate its return as a TypedDict, so it may fill any read of "
            f"its seat: {relaxed} are no longer demanded of callers, and MCP and agent caller "
            "schemas offer them as optional. Annotate its return as a TypedDict naming the keys "
            "it fills, take a read by name to keep it the caller's, or silence this with "
            "warnings.filterwarnings('ignore', category=UntypedProviderWarning).",
            UntypedProviderWarning,
            stacklevel=4,
        )
    if overwritten:
        warnings.warn(
            f"{named} does not annotate its return as a TypedDict, so it may fill any read of "
            f"its seat: callers are still offered {overwritten}, and where its answer names one "
            "the operation gets the provider's value in place of the caller's. Annotate its "
            "return as a TypedDict naming the keys it fills, take a read by name to keep it the "
            "caller's, or silence this with "
            "warnings.filterwarnings('ignore', category=UntypedProviderOverwriteWarning).",
            UntypedProviderOverwriteWarning,
            stacklevel=4,
        )

from __future__ import annotations

import inspect
from typing import Any, Final

from django.core.exceptions import ImproperlyConfigured


def filter_set_filters(filter_set: Any, *, call_context: dict[str, Any] | None) -> dict[str, Any]:
    """The ``base_filters`` ``filter_set`` declares to the call, asking ``filters_for_call``."""
    base: dict[str, Any] = dict(getattr(filter_set, "base_filters", None) or {})
    asked = getattr(filter_set, _CLASSMETHOD, None)
    if call_context is None or asked is None or not _names_call_context(asked):
        return base
    declared = set(asked(call_context=call_context))
    unknown = sorted(declared - set(base))
    if unknown:
        raise ImproperlyConfigured(
            f"{filter_set.__qualname__}.{_CLASSMETHOD} answered {', '.join(unknown)}, which "
            "its base_filters do not hold. Answer only the names of filters it declares."
        )
    return {name: filter_obj for name, filter_obj in base.items() if name in declared}


def _names_call_context(asked: Any) -> bool:
    """Whether ``asked`` names ``call_context`` as a parameter a keyword reaches."""
    try:
        parameter = inspect.signature(asked).parameters.get("call_context")
    except (ValueError, TypeError):
        return False
    return parameter is not None and parameter.kind in _BY_KEYWORD


_CLASSMETHOD: Final = "filters_for_call"
_BY_KEYWORD: Final = (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)

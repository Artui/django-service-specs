from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from django.core.exceptions import ImproperlyConfigured

from django_service_specs.parameters.parameters import Parameters
from django_service_specs.pool.call_seeds import CALL_SEEDS
from django_service_specs.pool.reserved_pool_seeds import RESERVED_POOL_SEEDS
from django_service_specs.pool.resolve_callable_kwargs import resolve_callable_kwargs
from django_service_specs.types.transport_key import TRANSPORT_KEY
from django_service_specs.types.utils import callable_name, check_callable

HANDED_TO_BUILD: Final = ("user", "arguments", "call_context", "impersonator")
"""The keywords dispatch offers ``build``, which is handed those it declares."""


@dataclass(frozen=True, kw_only=True)
class ContextArguments:
    """Arguments that build a call's context, for a spec that reads its scope off a view.

    A spec written for HTTP may read ``view.kwargs["id"]``. Off HTTP there is no
    view, so the caller has no way to name that scope. Declared as a spec's
    ``context_arguments``, this takes the scope as arguments and builds the
    view the spec reads:

        GROUP_AND_ROW = ContextArguments(
            parameters=Parameters.of(
                Parameter("group", "integer", required=True),
                Parameter("id", "integer", required=True),
            ),
            build=group_view,
        )
        server.register_tool(name="...", spec=replace(SPEC, context_arguments=GROUP_AND_ROW))

    One spec serves every mount: an HTTP route capturing ``group`` and ``id``
    fills these arguments by the rules ``merge_sources`` holds. **For a new
    spec, declare the scope as** ``reads`` **instead**: a provider and a check
    handed the arguments by name need no view.

    **The call.** Dispatch checks these arguments with the spec's own, takes
    them off the call, asks ``build``, and adds its answer to the call's
    context before it resolves a seed or asks a check. The caller's schema
    lists them as the spec's own parameters, and no provider, typed or not,
    relaxes one
    (test_a_list_beside_an_untyped_provider_still_requires_them). The spec's
    checks, providers, selectors, Validator and service never see one as an
    argument: they read what ``build`` made of it.

    **Scope the lookup to** ``user``. ``build`` runs before the class-level
    check, and before a transport's rate limit, so a caller no check has
    admitted reaches it. One that finds a row the caller may not see, and
    answers differently for a row that does not exist, tells that caller which
    rows exist. Look the row up among the caller's own, and let a missing one
    raise: ``get_object_or_404(Group.objects.filter(members=user), pk=...)``.

    Attributes:
        parameters: What the caller sends, at least one. Refused when it names a
            pool seed, ``request``, ``view``, ``action`` or ``transport``, and, when the spec
            is declared, a name the spec's other parameters use. A Validator's
            field of the same name is refused when ``parameters()`` is
            assembled, as any name two sources declare is, and one named like
            a seed a mount registers by ``check_seeds`` and by dispatch. A
            provider's key may share a name: the argument stays the caller's,
            and the provider's value goes to its own callable.
        build: A sync callable, handed by keyword those of ``user``,
            ``arguments``, ``call_context`` and ``impersonator`` it declares, which returns a
            mapping of entries for this call's context, such as
            ``{"view": ...}``. ``arguments`` holds these parameters alone, as the
            shape check read them, one the caller left out absent;
            ``call_context`` is the transport's, read-only. An entry replaces
            the transport's of the same name, except ``transport`` and
            ``action``, which it may not write. It may query: under
            ``adispatch`` it runs off the event loop, with every other step. An
            ``async def`` one is refused when this is declared.

    ``build`` is asked once per call. A transport that admits a call and then
    runs it hands on ``check_call``'s ``.seeds``, which carries the answer. A
    task worker dispatches afresh and asks again, since access may be gone.
    **A prelude's grant travels with its** ``.seeds`` on such a spec: the grant
    covers the spec and the principal, not the scope these arguments build, so
    ``dispatch`` and ``adispatch`` refuse a ``target_checked`` grant handed with
    ``target`` and no ``seeds`` as a ``TypeError``, before ``build`` is asked
    (test_a_target_checked_grant_with_a_target_and_no_seeds_is_refused).
    Listing or describing a spec never asks it.

    What ``build`` raises is the spec's own refusal: ``NotPermitted`` as it is,
    Django's ``PermissionDenied`` as ``NotPermitted``, and ``Http404`` or a
    ``DoesNotExist`` as a missing row, dispatch's
    ``DispatchResult(kind="not_found")``.
    """

    parameters: Parameters
    build: Callable[..., Mapping[str, Any]]

    def __post_init__(self) -> None:
        # A keyword no call hands ``build`` fails here rather than on every call.
        if not isinstance(self.parameters, Parameters) or not self.parameters.items:
            raise ImproperlyConfigured(
                "ContextArguments.parameters must be Parameters naming at least one argument."
            )
        taken = sorted(
            self.parameters.names() & (RESERVED_POOL_SEEDS | CALL_SEEDS | {"action", TRANSPORT_KEY})
        )
        if taken:
            raise ImproperlyConfigured(
                f"ContextArguments.parameters declares {taken}, which dispatch or the call's "
                "context holds itself. An argument must never stand in for one; rename the "
                "parameter."
            )
        label = "ContextArguments.build"
        check_callable(self.build, label=label, sync=True)
        try:
            handed = resolve_callable_kwargs(self.build, dict.fromkeys(HANDED_TO_BUILD))
            inspect.signature(self.build).bind(**handed)
        except (ValueError, TypeError) as refused:
            raise ImproperlyConfigured(
                f"{label} is {callable_name(self.build)}, which cannot be called with the "
                f"keywords dispatch hands it, user, arguments, call_context and "
                f"impersonator: {refused}."
            ) from None

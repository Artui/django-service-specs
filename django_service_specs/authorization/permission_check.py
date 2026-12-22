from __future__ import annotations

import abc
from typing import Any


class PermissionCheck(abc.ABC):
    """Whether a principal may run a spec, and whether they may act on a row.

    A principal and a spec, and nothing else: no request and no view, because
    most transports have neither. Instances rather than classes, so a check can
    carry its own configuration (a codename, a group) and a spec reads as the
    list of checks it applies.

    ``has_permission`` is the class-level check, run before any row is resolved,
    so a principal refused here learns nothing about which rows exist.
    ``has_object_permission`` runs against the resolved target of a retrieve or
    an update; it allows by default, because most checks are class-level only.

    ``has_scope_permission`` is the same question for a call that resolves no
    single row: it is asked of the set a bulk call acts on or a collection
    reads, and of ``None`` where the call acts on no existing row (a create).
    It is a separate method rather than ``has_object_permission`` handed a set
    or ``None``, because a check written for a row would read an attribute off
    it and fail on neither; it allows by default for the same reason.

    **A method may ask for the call's arguments** by declaring a keyword
    ``arguments``: dispatch then hands it the call's shape-checked arguments,
    as a read-only mapping, at each of the three questions - a route's captured ``pk``, a
    filter the caller sent - and a method that does not declare it is asked
    without them. The base methods do not declare it, so every check
    written without it stays a valid override; a ``many`` call's rows are
    not among them, as they are validated after every check. Opt-in is by
    name, read layer by layer down the ``__wrapped__`` chain
    ``functools.wraps`` leaves: a layer spreading ``**kwargs`` passes the
    keyword to the one beneath, so it is handed only where a layer names it
    before any layer without ``**kwargs``, and a forwarding decorator keeps a
    check opted in. ``arguments`` is ``None`` where a transport calls
    ``authorize()`` without them, and a check that needs them decides for
    itself what that means; reading it as an allow fails open. Only the mapping
    is read-only: its values are the call's own objects, the ones the run
    receives, so a check must not mutate them.

    **A method may ask for the call's context and for a registered seed** the
    same way: a keyword ``call_context`` is handed the one ``dict`` every stage
    of the call shares, a fresh one where the transport passed none, and a
    keyword named after a seed in the call's ``PoolSeeds`` is handed that
    seed's value. Only the seeds a spec's checks name are resolved before the
    class-level check, and the run reuses those values, so each resolves once
    per call and the check and the service see one object; a seed raising
    ``PrincipalUnavailable`` there ends the call as a refusal does. A
    parameter the call fills by position - the principal, the spec, the
    target or scope, whatever a method calls them - is never read as an
    opt-in, so a DRF-style ``has_permission(self, request, spec)`` under a
    transport registering a ``request`` seed is asked as before. A seed named
    ``arguments`` is never handed this way: ``arguments`` is always the
    call's arguments.

    **A principal acting for another** is an
    [`ActingFor`][django_service_specs.authorization.acting_for.ActingFor], and
    no method is ever handed one: each question is asked once per link, with
    that link as ``principal``. What a method opts into is the call's, not the
    link's: a seed is resolved once, for the whole chain, so a check reads who
    it is judging off ``principal`` and never off a seed, nor off ``request``,
    ``view`` or anything else the transport put in ``call_context``:
    ``request.user`` is whom the transport authenticated, not the link asked.
    ``call_context`` is a copy for each link and each question, so an answer a
    check keeps there about one link is never read as another's
    (test_what_a_check_keeps_about_one_link_never_answers_for_another); but
    each copy starts from what the context holds already, so an answer kept
    there earlier answers for every link.

    **A principal logged in as another** is an
    [`Impersonating`][django_service_specs.types.impersonating.Impersonating],
    and no method is handed that either: ``principal`` is the subject, the
    person the call runs as. A keyword ``impersonator`` is handed the person
    really making it, and ``None`` on any other call, so a check can refuse what
    only the person themselves may do on one row or at one amount.

    ``message`` is what
    [`NotPermitted`][django_service_specs.authorization.not_permitted.NotPermitted]
    says when this check refuses; ``None`` keeps the generic wording.

    **Sync-only**, like every concept: a check may query, so the async path runs
    it in the executor. An ``async def`` method would answer with a coroutine,
    which is truthy and would allow every call, so a spec refuses a check
    declaring one when it is built, with ``ImproperlyConfigured`` naming the
    method; and an answer that is still to be awaited - from a plain ``def``
    wrapping an ``async def`` - is refused where it is read, failing closed.

    ``spec`` is typed ``Any`` in each method, and is always the ``ServiceSpec``
    or ``SelectorSpec`` being run. The spec modules import this one to declare
    their ``permissions`` field, so naming either class here would make the
    package that declares specs and the one that judges them import each
    other. A subclass may annotate it ``ServiceSpec | SelectorSpec``.
    """

    message: str | None = None

    @abc.abstractmethod
    def has_permission(self, principal: Any, spec: Any) -> bool:
        """Whether ``principal`` may run ``spec`` at all.

        ``spec`` is the ``ServiceSpec`` or ``SelectorSpec`` being run.
        """

    def has_object_permission(self, principal: Any, spec: Any, target: Any) -> bool:
        """Whether ``principal`` may act on ``target``. Allows unless overridden.

        ``spec`` is the ``ServiceSpec`` or ``SelectorSpec`` being run.
        """
        return True

    def has_scope_permission(self, principal: Any, spec: Any, scope: Any) -> bool:
        """Whether ``principal`` may act on ``scope``. Allows unless overridden.

        ``spec`` is the ``ServiceSpec`` or ``SelectorSpec`` being run.
        ``scope`` is the resolved set of a bulk or collection call, or ``None``
        for a call that acts on no existing row.
        """
        return True

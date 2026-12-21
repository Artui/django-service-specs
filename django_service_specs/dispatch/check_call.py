from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django_service_specs.dispatch.checked_call import CheckedCall
from django_service_specs.dispatch.grant import Grant
from django_service_specs.dispatch.utils import CheckKeywords, ContextNotFound, open_call
from django_service_specs.pool.pool_seeds import DEFAULT_POOL_SEEDS, PoolSeeds
from django_service_specs.services.context_row_not_found import ContextRowNotFound
from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource
from django_service_specs.types.unknown_arguments import UnknownArguments


def check_call(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    *,
    principal: Any,
    arguments: Mapping[str, Any],
    grant: Grant | None = None,
    pool_seeds: PoolSeeds = DEFAULT_POOL_SEEDS,
    unknown_arguments: UnknownArguments = UnknownArguments.REJECT,
    call_context: dict[str, Any] | None = None,
    rows_pending: bool = False,
) -> CheckedCall:
    """``dispatch``'s prelude, run alone: the checked arguments and the grant, or its refusal.

    For a transport that answers a call before it runs - a task queue
    refusing at enqueue what the worker's ``dispatch`` would refuse before it
    resolves anything. Only that: no lookup runs, so no object or scope
    check, no Validator, no affordance and no precondition, and a call this
    passes may still be refused by ``dispatch`` at any of those
    (test_a_scope_check_is_left_to_dispatch). The steps are
    [`dispatch`][django_service_specs.dispatch.dispatch.dispatch]'s own, in
    its order, and the same function runs them for both, so the two cannot
    drift apart:

    1. A deactivated principal is refused as ``PrincipalUnavailable``, with
       or without a ``grant``.
    2. A parameter a registered seed in ``pool_seeds`` is named like, or
       one named ``request`` or ``view`` on any mount, is answered as
       dispatch answers it: a ``reflected`` read leaves the argument set, a
       top-level Validator field named like a registered seed stays in it, and
       anything else, a field named ``request`` or ``view`` included, is
       refused as ``ImproperlyConfigured``.
    3. [`check_arguments`][django_service_specs.parameters.check_arguments.check_arguments]
       under ``unknown_arguments``, relaxed exactly as dispatch relaxes it: a
       parameter a provider fills or may fill - a typed provider's filled and
       declinable keys, and every parameter an untyped provider's values
       reach, less a read a provider requires itself
       (test_a_read_its_own_untyped_provider_requires_is_demanded_of_the_caller) -
       and a Validator field under ``partial``. No provider runs
       here, so a call this passes without such a value may still be refused
       by ``dispatch`` where the provider's answer is merged
       (test_check_call_relaxes_a_may_fill_read).
       A spec's ``context_arguments`` are checked with the rest, then taken
       off, and ``build`` is asked for the context step four reads.
    4. [`authorize`][django_service_specs.dispatch.authorize.authorize],
       honouring ``grant`` if it covers this spec and principal.

    The keywords are ``dispatch``'s, less what only a run reads. The kernel's
    own steps run no query; a project's ``PermissionCheck`` or ``build`` may.

    It returns the checked arguments and the grant the call ran under, which
    ``dispatch`` honours for the same spec and principal, so the
    class-level check is not asked twice: a
    [`CheckedCall`][django_service_specs.dispatch.checked_call.CheckedCall],
    still the 2-tuple ``(arguments, grant)``. Its ``.seeds`` are the values the
    checks were offered of each registered seed one of them names, which
    ``dispatch(grant=grant, seeds=checked.seeds)`` takes as they are, so the
    checks here and the run there see one value of each, resolved once
    (test_check_call_then_dispatch_resolves_a_check_named_seed_once). The
    carrier is bound to this call's ``call_context`` dict, so a transport
    passes ``dispatch`` the dict it passed here; a carrier from a call
    handed no ``call_context`` is bound to a dict only this function held,
    readable as ``checked.seeds.call_context``, and covers only a call handed
    that same dict: a later call that passes none, or a fresh one, is refused.
    The arguments returned hold the ``context_arguments`` too, since they are
    what ``dispatch`` is called with, and ``.seeds`` holds what ``build``
    answered, so it is asked once for both
    (test_build_is_asked_once_when_a_call_is_admitted_and_run).
    **A** ``many`` **spec's rows** come
    back as a list of checked rows under ``many_argument``, and a refused row
    is raised here, after step four, in the tree ``dispatch`` raises it in -
    though ``dispatch`` reports it beside the Validator's refusals of the
    other rows, and this runs no Validator.

    That refusal is marked: its ``after_authorize`` is ``True``, and it is
    ``False`` on every refusal of steps one to three and on ``dispatch``'s own
    (test_a_refused_row_is_marked_as_raised_after_the_class_level_check,
    test_a_failed_shape_is_not_marked_as_raised_after_the_class_level_check).
    A transport that calls this before charging a rate limit reads it to tell
    a refused row, which was refused after the class-level check passed, so the
    call is admitted and only its rows are wrong, from a refused call, which
    was not admitted. The checks are not asked again to find out.

    ``rows_pending=True`` **checks a** ``many`` **call before its rows are
    known**, for a transport that needs the grant and the scope to find or read
    them, such as a page of forms with one scope for all its rows. Everything
    above runs on the spec itself except its rows: ``many_argument`` is left
    out of the check, so neither its presence nor its
    ``many_min_length`` is asked for, and the arguments returned hold no rows.
    The grant and ``.seeds`` are the spec's own, so ``dispatch`` takes both
    with the rows added, and ``build`` and the class-level check are asked once
    for the two
    (test_a_call_is_checked_before_its_rows_and_its_seeds_dispatch_it). The
    list, its bounds and each row are ``dispatch``'s to refuse
    (test_the_row_minimum_is_dispatch_s_after_a_check_with_no_rows). A list
    sent all the same is an argument nobody declares, answered as
    ``unknown_arguments`` says
    (test_rows_sent_while_they_are_pending_are_an_argument_nobody_declares).

    It is the complement of
    [`bind_arguments`][django_service_specs.dispatch.bind_arguments.bind_arguments]:
    this authorizes and does not validate, and ``bind_arguments`` validates
    and does not authorize. Neither resolves a target; for a service spec
    that acts on a row,
    [`resolve_target`][django_service_specs.dispatch.resolve_target.resolve_target]
    finds and checks it.

    ``spec`` may be a declaration with ``as_kernel_spec()``, read as the spec
    it compiles to, and the grant is for that compiled spec, which the same
    object answers on every later call.

    ``call_context`` is offered to the checks as ``dispatch`` offers it, the
    very dict passed, or a fresh one; a check naming a registered seed is
    handed it, resolved as dispatch resolves it before the class-level check.

    Raises:
        PrincipalUnavailable: step one.
        ImproperlyConfigured: step two, or a spec that declares no
            permissions.
        InvalidArguments: step three, or a refused row of a ``many`` call.
        NotPermitted: step four, or ``build``'s own refusal.
        ContextRowNotFound: ``build`` found no row: what ``dispatch`` answers as
            ``kind="not_found"``.
        TypeError: ``rows_pending=True`` for a spec that is not ``many``.
        ValueError: ``unknown_arguments`` is no policy, ``PASSTHROUGH``
            included.
    """
    keywords = CheckKeywords({} if call_context is None else call_context)
    try:
        checked, granted = open_call(
            kernel_spec(spec),
            principal,
            arguments,
            grant=grant,
            pool_seeds=pool_seeds,
            unknown_arguments=unknown_arguments,
            settle_rows=True,
            rows_pending=rows_pending,
            keywords=keywords,
            carried=None,
        )
    except ContextNotFound as missing:
        raise ContextRowNotFound from missing
    seeds = keywords.handed_on(spec, principal, pool_seeds)
    return CheckedCall({**seeds.context_arguments, **checked}, granted, seeds)

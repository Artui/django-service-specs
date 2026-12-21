from __future__ import annotations

from typing import Any

from django_service_specs.authorization.not_permitted import NotPermitted
from django_service_specs.authorization.permission_check import PermissionCheck
from django_service_specs.types.denial_stage import DenialStage


class PermissionCheckDenied(NotPermitted):
    """A permission check the spec declares answered ``False``.

    Raised by [`authorize`][django_service_specs.dispatch.authorize.authorize],
    [`authorize_target`][django_service_specs.dispatch.authorize_target.authorize_target]
    and [`authorize_scope`][django_service_specs.dispatch.authorize_scope.authorize_scope]
    when one of the spec's checks answers ``False``, and by nothing else. Every
    other ``NotPermitted`` stays bare: a grant or a seeds carrier that does not
    cover the call, a service's own refusal, and a check that raises
    ``NotPermitted`` itself, which propagates as raised. So a transport can
    answer a check's denial of an anonymous caller as an authentication
    challenge, as DRF's ``permission_denied`` does, without turning any other
    refusal into a sign-in prompt.

    ``check`` is the check that answered: the combinator, for a check inside
    [`AllOf`][django_service_specs.authorization.all_of.AllOf],
    [`AnyOf`][django_service_specs.authorization.any_of.AnyOf] or
    [`NoneOf`][django_service_specs.authorization.none_of.NoneOf], since that is
    the rule the spec declares. The message is the check's ``message``, or the
    default wording when it has none.

    ``spec`` is the spec the check was asked about, as a spec of this
    package's: a declaration of another library's is named by what
    [`kernel_spec`][django_service_specs.specs.kernel_spec.kernel_spec] compiles
    it to. It is there because a denial inside a service's own ``dispatch``
    propagates out of the outer call as the same class, so the class alone
    cannot say whose check refused: a transport treats a denial as its own
    call's only where ``exc.spec is kernel_spec(spec)`` for the spec it
    dispatched. ``Any``, as ``PermissionCheck`` names it, because the spec
    modules import this package.

    ``stage`` is the question the check answered ``False`` to, a
    [`DenialStage`][django_service_specs.types.denial_stage.DenialStage]:
    ``"caller"`` from ``authorize`` (``has_permission``), ``"target"`` from
    ``authorize_target`` (``has_object_permission``) and ``"scope"`` from
    ``authorize_scope`` (``has_scope_permission``). Only a caller's denial
    cannot reveal that a row exists, so a transport may hand it back to the
    caller to act on and treat the other two as final. The kernel always sets
    it; ``None`` is a denial built by hand without one, which a transport
    treats as the stricter case. A check that raises ``NotPermitted`` itself is
    not this class and carries no stage.

    ``principal`` is whom the check was asked about: the call's principal, or,
    for an [`ActingFor`][django_service_specs.authorization.acting_for.ActingFor],
    the one link refused, so a transport can say whose permission is missing. A
    denial built by hand without one carries ``None``. A check that raises its
    own denial names no link: only the denials the kernel raises do.
    """

    principal: Any = None

    def __init__(
        self,
        *,
        check: PermissionCheck,
        spec: Any,
        stage: DenialStage | None = None,
        principal: Any = None,
    ) -> None:
        super().__init__(check.message)
        self.check: PermissionCheck = check
        self.spec: Any = spec
        self.stage: DenialStage | None = stage
        self.principal: Any = principal

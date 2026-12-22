from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NoReturn

from django_service_specs.types.composite_principal import CompositePrincipal


@dataclass(frozen=True)
class Impersonating(CompositePrincipal):
    """A principal logged in as another: the call runs as ``subject``, and ``actor`` is behind it.

    Handed to ``dispatch``, ``adispatch`` or any function a transport runs ahead
    of them, as ``principal``:

        dispatch(spec, principal=Impersonating(staff, customer), arguments=arguments)

    **Refused until the project says who may.** The policy
    ``SERVICE_SPECS_IMPERSONATION_POLICY`` names is asked ``(actor, subject)`` on
    every call, after both people are found active and before anything of the
    spec's runs. With no policy named, or one answering false, the call is
    ``NotPermitted``. A spec declaring ``allow_impersonation=False`` then refuses it.

    **Everything after that sees the subject.** The permission checks are asked
    about ``subject`` alone, and ``user``, the ``principal`` of a Validator's and a
    presenter's contexts, and what a seed's resolver reads are that person, so a
    spec written for one user runs unchanged. This is the opposite of an
    [`ActingFor`][django_service_specs.authorization.acting_for.ActingFor], where
    every link must be allowed and ``user`` is the chain: here the actor's own
    permissions decide nothing, and the policy is the only gate on them.

    **The actor is read by name.** A check, a condition, a provider, a selector, a
    service or a seed's resolver declaring ``impersonator`` is handed ``actor``, and
    ``None`` on every other call. The name is reserved, so no caller can send it,
    and a callable taking ``**kwargs`` is not handed it. ``request.user`` is
    whoever the transport put there, which the kernel does not change.

    A ``Grant`` or a seeds carrier covers the ``Impersonating`` it was minted for,
    by identity, and never the subject alone.

    **Not serializable**: pickling one raises ``TypeError``. A queue carries a
    ``(kind, id)`` pair for each person and the worker resolves both with
    [`resolve_impersonating`][django_service_specs.authorization.resolve_impersonating.resolve_impersonating].

    Attributes:
        actor: The person really making the call.
        subject: The person the call runs as.

    Raises:
        TypeError: either side is ``None``, an ``ActingFor`` or an ``Impersonating``.
    """

    actor: Any
    subject: Any

    def __post_init__(self) -> None:
        for side in ("actor", "subject"):
            person = getattr(self, side)
            if person is None or isinstance(person, CompositePrincipal):
                raise TypeError(
                    f"Impersonating.{side} is {type(person).__name__}, which is no single "
                    "principal. An impersonation is one person logged in as one other."
                )

    def __reduce__(self) -> NoReturn:
        raise TypeError(
            "An Impersonating holds live principals and cannot be serialized. Carry each person as "
            "a (kind, id) pair, and resolve both again with resolve_impersonating()."
        )

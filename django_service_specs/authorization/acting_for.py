from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NoReturn

from django_service_specs.types.composite_principal import CompositePrincipal


@dataclass(frozen=True)
class ActingFor(CompositePrincipal):
    """A principal acting for another: a chain of two or more, the actor first.

    Support staff acting for a customer, an API client on a user's behalf, an
    agent for a person: the first link acts, the last is whom the call is for,
    and any it was handed on through stand between them.

    Handed to ``dispatch`` or ``adispatch`` as ``principal``, it lets a call run
    only where every link may run it. The deactivation rule is applied to every
    link, then the class-level checks are asked of each link in turn, and the
    target-level checks too; the first refusal refuses the call:

        dispatch(spec, principal=ActingFor((staff, customer)), arguments=arguments)

    That is delegation: the call may do only what every link may. It is not
    logging in as someone, which is
    [`Impersonating`][django_service_specs.types.impersonating.Impersonating].

    **A permission check never sees one.** It is asked about one link at a time,
    so a check that reads ``principal`` needs no change to judge one principal
    acting for another. A check that reads ``request.user``, or any identity
    the transport put in ``call_context``, judges that one person for every
    link.

    **Everything else sees the whole chain.** ``user`` in the pool of a service,
    a selector, a provider, a precondition, an affordance condition and a seed's
    resolver, what a spec's ``context_arguments`` hand ``build``, and the
    ``principal`` of the Validator's and the presenter's contexts, are this
    value, and the host picks the link it means: ``user.chain[-1]`` is whom the
    call is for. Code that reads ``user`` and expects a user fails on it, rather
    than answering with the rows only one link may see; a selector filtering on
    ``request.user`` does not read it, and answers for the transport's person.

    The links are principals of any type, compared by nothing here. The kernel
    puts no cap on how many there are: that limit is for whoever
    builds the chain.

    **Not serializable**, as a ``Grant`` is not: pickling one raises
    ``TypeError``. A queue carries ``(kind, id)`` pairs and the worker resolves
    every link again with
    [`resolve_acting_for`][django_service_specs.authorization.resolve_acting_for.resolve_acting_for].

    Attributes:
        chain: The links, as a tuple; a list is copied into one.

    Raises:
        TypeError: ``chain`` is neither a tuple nor a list, or a link is
            ``None``, an ``Impersonating`` or itself an ``ActingFor``: whoever an
            inner chain names belongs in this one, link by link.
        ValueError: ``chain`` has fewer than two links. A principal acting for
            nobody is handed to dispatch as itself.
    """

    chain: tuple[Any, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.chain, (tuple, list)):
            raise TypeError(
                f"ActingFor.chain is a tuple of principals; got {type(self.chain).__name__}."
            )
        object.__setattr__(self, "chain", tuple(self.chain))
        for index, link in enumerate(self.chain):
            if link is None or isinstance(link, CompositePrincipal):
                raise TypeError(
                    f"ActingFor.chain[{index}] is {type(link).__name__}, which is no principal. "
                    "Pass each principal as a link of its own."
                )
        if len(self.chain) < 2:
            raise ValueError(
                f"ActingFor.chain has {len(self.chain)} link(s) and takes two or more: the one "
                "acting, first, and whom it acts for. Hand a principal acting for nobody to "
                "dispatch as itself."
            )

    def __reduce__(self) -> NoReturn:
        raise TypeError(
            "An ActingFor holds live principals and cannot be serialized. Carry each link as a "
            "(kind, id) pair, and resolve every one again with resolve_acting_for()."
        )

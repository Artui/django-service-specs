from __future__ import annotations

from django_service_specs.services.service_not_found import ServiceNotFound


class ContextRowNotFound(ServiceNotFound):
    """``ContextArguments.build`` found no row: what ``check_call`` and ``bind_arguments`` raise.

    A [`ServiceNotFound`][django_service_specs.services.service_not_found.ServiceNotFound]
    in every other respect, so code catching that sees no difference. A transport that
    matches this class first knows the call named a scope that does not exist, rather
    than a check, a seed or the service refusing with ``ServiceNotFound`` of its own,
    and can stop at the first answer. ``dispatch`` and ``adispatch`` report the same
    case as ``kind="not_found"`` and raise nothing.
    """

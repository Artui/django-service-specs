from __future__ import annotations


class UntypedProviderWarning(UserWarning):
    """A spec's ``kwargs`` provider says nothing about its keys, so callers need not send its reads.

    Warned when a ``ServiceSpec`` or ``SelectorSpec`` is built whose ``kwargs``
    returns no ``TypedDict`` (no annotation, a plain ``dict``, ``dict[str, Any]``,
    a lambda) beside a read that is required with no default and that the
    provider does not take by name. Such a provider may fill any read of its
    seat, so dispatch does not demand those reads of the caller and an MCP or
    agent caller's schema offers them as optional
    ([`provider_reached`][django_service_specs.dispatch.provider_reached.provider_reached]).
    A read that is optional or has a default warns with the sibling
    [`UntypedProviderOverwriteWarning`][django_service_specs.specs.untyped_provider_overwrite_warning.UntypedProviderOverwriteWarning]
    instead. Annotate the provider's return as a ``TypedDict`` naming the keys it
    fills, or silence it with
    ``warnings.filterwarnings("ignore", category=UntypedProviderWarning)``.
    """

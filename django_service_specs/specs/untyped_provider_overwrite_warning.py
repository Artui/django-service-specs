from __future__ import annotations


class UntypedProviderOverwriteWarning(UserWarning):
    """A spec's untyped ``kwargs`` provider may replace a value the caller is still invited to send.

    Warned when a ``ServiceSpec`` or ``SelectorSpec`` is built whose ``kwargs``
    returns no ``TypedDict`` (no annotation, a plain ``dict``, ``dict[str, Any]``,
    a lambda) beside a read that is optional or has a default, a ``filter_set``'s
    filters included, and that the provider does not take by name. The caller's
    schema still offers such a read, and when the provider's answer names it,
    dispatch hands the operation the provider's value in place of the caller's.
    The documented semantics are unchanged; this says so where the spec is built.

    A sibling of
    [`UntypedProviderWarning`][django_service_specs.specs.untyped_provider_warning.UntypedProviderWarning],
    which warns of the required reads such a provider relaxes, so a host silences
    each on its own. Annotate the provider's return as a ``TypedDict`` naming the
    keys it fills (they leave the caller's schema), take the read by name to keep
    it the caller's, or silence it with
    ``warnings.filterwarnings("ignore", category=UntypedProviderOverwriteWarning)``.
    """

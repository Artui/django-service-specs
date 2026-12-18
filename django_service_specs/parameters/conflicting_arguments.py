from __future__ import annotations

from typing import ClassVar

from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.types.utils import gettext_noop


class ConflictingArguments(InvalidArguments):
    """A route capture and the caller's value of the same name differ, refused at that name.

    Raised by [`merge_sources`][django_service_specs.sources.merge_sources.merge_sources]
    under rule P4 of [where an argument comes from](argument-sources.md): the URL names
    the resource, and the query or body may repeat it but not contradict it. An
    ``InvalidArguments``, so every transport answers it as it answers bad arguments, a
    ``400`` on HTTP; each message carries the code ``"conflict"``.
    """

    default_message: ClassVar[str] = gettext_noop("The arguments contradict the route.")

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, kw_only=True)
class SourceCase:
    """One row of [`SOURCE_CASES`][django_service_specs.sources.source_cases.SOURCE_CASES]: a call
    a mount makes on its own endpoint, and the answer every mount must give it.

    The endpoint serves a spec whose reads are ``club``, a required integer the
    route captures as ``<club>``, ``note``, an optional string, and ``owner``,
    an optional integer the mount binds to a server value of its own (its
    ``server_arguments``); ``team``, captured beside ``club``, is declared by
    nothing.

    Attributes:
        rule: The rule the case holds, ``"P3"`` to ``"P5"``.
        name: A short identifier, for a test's id.
        route: The URL's captures, as the route's converters hand them.
        sent: What the caller sends, in each channel the mount reads a name
            from or checks it in: the query, and on a write the body too.
        arguments: What the call's reads receive when it is admitted,
            ``owner`` aside, which holds the mount's server value on every
            admitted call, the caller's never.
        conflict: The names a ``400`` refuses, sorted, when it is not; each
            message is coded ``"conflict"``.
    """

    rule: str
    name: str
    route: Mapping[str, Any]
    sent: Mapping[str, Any]
    arguments: Mapping[str, Any] = field(default_factory=dict)
    conflict: tuple[str, ...] = ()

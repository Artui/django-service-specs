from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, kw_only=True)
class SourceCase:
    """One row of [`SOURCE_CASES`][django_service_specs.sources.source_cases.SOURCE_CASES]: a call
    a mount makes on its own endpoint, and the answer every mount must give it.

    The endpoint serves a spec whose reads are ``club``, a required integer the
    route captures as ``<club>``, and ``note``, an optional string; the mount
    fills ``owner`` from the server, and ``team``, captured beside ``club``,
    is declared by nothing.

    Attributes:
        rule: The rule the case holds, ``"P3"`` to ``"P5"``.
        name: A short identifier, for a test's id.
        route: The URL's captures, as the route's converters hand them.
        sent: What the caller sends in the query, or in the body on a write.
        arguments: What the call's reads receive, when it is admitted.
        conflict: The names a ``400`` refuses, sorted, when it is not; each
            message is coded ``"conflict"``.
    """

    rule: str
    name: str
    route: Mapping[str, Any]
    sent: Mapping[str, Any]
    arguments: Mapping[str, Any] = field(default_factory=dict)
    conflict: tuple[str, ...] = ()

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.parameters.expected_type_refusal import expected_type_refusal
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.types.raw_values_argument import RAW_VALUES_ARGUMENT


def split_raw_values(
    arguments: Mapping[str, Any], projection: AudienceProjection
) -> tuple[Mapping[str, Any], AudienceProjection]:
    """A call's arguments without ``raw_values``, and the projection to present it with.

    For a transport to call before it dispatches, with the projection it
    registered the tool under: the spec's own argument set is closed and
    declares no ``raw_values``, so the transport takes it off, as it does a
    page's arguments.

    - Where the projection's ``offers_raw_values()`` is false, both come back
      as they were given, so a spec declaring a ``raw_values`` of its own
      receives it.
    - Absent, ``None`` or ``False``, the call is formatted: the projection
      comes back as it was given.
    - ``True`` gives the projection's
      [`raw`][django_service_specs.output.audience_projection.AudienceProjection.raw].

    Never modifies ``arguments``.

    Raises:
        InvalidArguments: ``raw_values`` is anything else, ``0`` and ``1``
            included, refused at that name. Formatting the call instead would
            give a wrong total, and refusing it after the run would leave a
            write done.
    """
    if not projection.offers_raw_values():
        return arguments, projection
    remaining = {name: value for name, value in arguments.items() if name != RAW_VALUES_ARGUMENT}
    asked = arguments.get(RAW_VALUES_ARGUMENT)
    if asked is None or asked is False:
        return remaining, projection
    if asked is True:
        return remaining, projection.raw()
    raise InvalidArguments({RAW_VALUES_ARGUMENT: [expected_type_refusal("boolean")]})

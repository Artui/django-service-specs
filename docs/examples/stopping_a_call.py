from __future__ import annotations

from typing import Any

from django_service_specs import AdditionalInputRequired, Parameter, Parameters
from docs.examples.quickstart import Rename, rename_note_spec
from tests.dispatch_app.models import Note


# --8<-- [start:stop]
def confirm(
    instance: Note, data: Rename, call_context: Any, confirmation: str | None = None
) -> None:
    wanted = f"rename {instance.pk}"
    if confirmation != wanted:
        raise AdditionalInputRequired(
            f"Send confirmation={wanted!r} to rename {instance.title!r}.",
            schema={"confirmation": {"type": "string"}},
        )


CONFIRMED_RENAME = rename_note_spec.derive(
    reads=Parameters.of(*rename_note_spec.reads, Parameter("confirmation", "string")),
    preconditions=(*(rename_note_spec.preconditions or ()), confirm),
)
# --8<-- [end:stop]

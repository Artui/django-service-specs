from __future__ import annotations

from django_service_specs import ConflictingArguments as exported
from django_service_specs.parameters.conflicting_arguments import ConflictingArguments
from django_service_specs.parameters.invalid_arguments import InvalidArguments


def test_it_is_invalid_arguments_so_every_transport_answers_it_as_bad_arguments() -> None:
    assert exported is ConflictingArguments
    assert issubclass(ConflictingArguments, InvalidArguments)
    assert ConflictingArguments({"club": ["x"]}).detail == {"club": ["x"]}
    assert ConflictingArguments.default_message != InvalidArguments.default_message

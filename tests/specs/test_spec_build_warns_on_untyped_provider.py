from __future__ import annotations

import sys
import warnings
from collections.abc import Callable
from typing import Any, TypedDict

import django_filters
import pytest

from django_service_specs import (
    UntypedProviderOverwriteWarning,
    UntypedProviderWarning,
    spec_caller_input_schema,
    spec_input_schema,
)
from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.utils import OPEN, Titled, make_user
from tests.dispatch_app.models import Note

_PK = Parameters.of(Parameter("pk", "integer", required=True))


class _Fills(TypedDict):
    pk: int


def _scoped(view: Any, request: Any) -> dict[str, Any]:
    return {}


def _typed(view: Any, request: Any) -> _Fills:
    return {"pk": 1}


def _takes_pk(*, pk: int) -> dict[str, Any]:
    return {}


def _target(kwargs: Callable[..., Any] | None = None, reads: Parameters = _PK) -> SelectorSpec:
    return SelectorSpec(
        kind=SelectorKind.RETRIEVE,
        selector=lambda **_: None,
        permissions=OPEN,
        reads=reads,
        kwargs=kwargs,
    )


def _untyped_warnings(build: Callable[[], object]) -> list[warnings.WarningMessage]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        build()
    return [w for w in caught if type(w.message).__name__ == "UntypedProviderWarning"]


def test_an_untyped_target_provider_warns_naming_the_reads_callers_no_longer_send() -> None:
    caught = _untyped_warnings(lambda: _target(kwargs=_scoped))
    assert len(caught) == 1
    message = str(caught[0].message)
    assert "_scoped" in message
    assert "['pk']" in message
    assert "TypedDict" in message
    assert "UntypedProviderWarning" in message


def test_it_points_at_the_line_that_builds_the_spec() -> None:
    caught = _untyped_warnings(lambda: _target(kwargs=_scoped))
    assert caught[0].filename == __file__


def test_a_service_spec_s_own_untyped_provider_warns_and_names_the_spec() -> None:
    def archive(**_: Any) -> None: ...

    caught = _untyped_warnings(
        lambda: ServiceSpec(service=archive, permissions=OPEN, reads=_PK, kwargs=_scoped)
    )
    assert len(caught) == 1
    assert "archive" in str(caught[0].message)
    assert "ServiceSpec.kwargs" in str(caught[0].message)


def test_a_typed_provider_does_not_warn() -> None:
    assert _untyped_warnings(lambda: _target(kwargs=_typed)) == []


def test_a_provider_that_takes_the_read_by_name_does_not_warn() -> None:
    assert _untyped_warnings(lambda: _target(kwargs=_takes_pk)) == []


def test_a_read_the_service_s_input_data_takes_by_name_does_not_warn() -> None:
    def own(*, pk: int) -> dict[str, Any]:
        return {}

    caught = _untyped_warnings(
        lambda: ServiceSpec(
            service=lambda **_: None,
            permissions=OPEN,
            validator=Titled(),
            reads=_PK,
            kwargs=_scoped,
            input_data=own,
        )
    )
    assert caught == []


def test_a_read_with_a_default_or_not_required_does_not_warn() -> None:
    reads = Parameters.of(
        Parameter("page", "integer", required=True, default=1),
        Parameter("query", "string"),
    )
    assert _untyped_warnings(lambda: _target(kwargs=_scoped, reads=reads)) == []


def test_no_provider_does_not_warn() -> None:
    assert _untyped_warnings(lambda: _target()) == []


def test_the_reads_it_names_are_those_the_caller_schema_stops_requiring() -> None:
    built: list[ServiceSpec] = []

    def build() -> None:
        built.append(
            ServiceSpec(
                service=lambda **_: None,
                permissions=OPEN,
                instance_selector_spec=_target(kwargs=_scoped).derive(permissions=None),
                reads=Parameters.of(Parameter("note", "string", required=True)),
                kwargs=_scoped,
            )
        )

    caught = _untyped_warnings(build)
    named = {name for w in caught for name in ("pk", "note") if f"'{name}'" in str(w.message)}
    declared = set(spec_input_schema(built[0])["required"])
    asked = set(spec_caller_input_schema(built[0]).get("required", ()))
    assert named == declared - asked == {"pk", "note"}


def _later(view: Any, request: Any) -> _Later:  # noqa: F821
    return {"pk": 1}


def test_a_typed_dict_return_that_resolves_only_later_does_not_warn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caught = _untyped_warnings(lambda: _target(kwargs=_later))
    monkeypatch.setitem(vars(sys.modules[__name__]), "_Later", _Fills)
    assert caught == []
    assert "pk" not in spec_caller_input_schema(_target(kwargs=_later)).get("required", ())


def _spelled(view: Any, request: Any) -> "dict[str, Any]":  # noqa: UP037
    return {}


def test_a_string_annotation_that_resolves_to_a_plain_dict_still_warns() -> None:
    assert len(_untyped_warnings(lambda: _target(kwargs=_spelled))) == 1


def test_a_builtin_with_no_annotations_still_warns() -> None:
    assert len(_untyped_warnings(lambda: _target(kwargs=dict))) == 1


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"permissions": None}, id="a-field-the-warning-does-not-read"),
        pytest.param({"kwargs": _scoped}, id="the-same-untyped-provider"),
        pytest.param(
            {"reads": Parameters.of(Parameter("pk", "integer", required=True))},
            id="reads-it-relaxes-again",
        ),
    ],
)
def test_a_derived_selector_spec_does_not_warn_again(changes: dict[str, Any]) -> None:
    with pytest.warns(UntypedProviderWarning):
        spec = _target(kwargs=_scoped)
    assert _untyped_warnings(lambda: spec.derive(**changes)) == []


def test_a_derived_service_spec_does_not_warn_again() -> None:
    with pytest.warns(UntypedProviderWarning):
        spec = ServiceSpec(service=lambda **_: None, permissions=OPEN, reads=_PK, kwargs=_scoped)
    assert _untyped_warnings(lambda: spec.derive(permissions=None)) == []


def test_a_spec_built_after_a_derive_still_warns() -> None:
    with pytest.warns(UntypedProviderWarning):
        spec = _target(kwargs=_scoped)
    caught = _untyped_warnings(lambda: (spec.derive(permissions=None), _target(kwargs=_scoped)))
    assert len(caught) == 1


class _ByOwner(django_filters.FilterSet):
    owner = django_filters.NumberFilter(field_name="owner")


def _overwrite_warnings(build: Callable[[], object]) -> list[warnings.WarningMessage]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        build()
    return [w for w in caught if isinstance(w.message, UntypedProviderOverwriteWarning)]


def _filtered(kwargs: Callable[..., Any]) -> SelectorSpec:
    return SelectorSpec(
        kind=SelectorKind.LIST,
        selector=notes_of_all,
        permissions=OPEN,
        filter_set=_ByOwner,
        kwargs=kwargs,
    )


def notes_of_all() -> Any:
    return Note.objects.all()


def _owner_fills(view: Any, request: Any) -> dict[str, Any]:
    return {"owner": 1}


class _FillsOwner(TypedDict):
    owner: int


def _owner_typed(view: Any, request: Any) -> _FillsOwner:
    return {"owner": 1}


def _owner_taken(*, owner: int) -> dict[str, Any]:
    return {"owner": owner}


def test_an_untyped_provider_beside_a_filter_warns_that_it_overwrites_it() -> None:
    caught = _overwrite_warnings(lambda: _filtered(_owner_fills))
    assert len(caught) == 1
    message = str(caught[0].message)
    assert "SelectorSpec.kwargs" in message
    assert "_owner_fills" in message
    assert "['owner']" in message
    assert "UntypedProviderOverwriteWarning" in message
    assert caught[0].filename == __file__


def test_an_untyped_provider_beside_an_optional_service_read_warns_naming_it() -> None:
    def listing(*, limit: int = 10) -> None: ...

    caught = _overwrite_warnings(
        lambda: ServiceSpec(
            service=listing,
            permissions=OPEN,
            reads=Parameters.of(Parameter("limit", "integer")),
            kwargs=lambda: {"limit": 3},
        )
    )
    assert len(caught) == 1
    assert "ServiceSpec.kwargs" in str(caught[0].message)
    assert "['limit']" in str(caught[0].message)


def test_a_defaulted_read_warns_of_the_overwrite_and_a_required_one_of_the_relaxing() -> None:
    reads = Parameters.of(
        Parameter("page", "integer", required=True, default=1),
        Parameter("query", "string"),
        Parameter("pk", "integer", required=True),
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        _target(kwargs=_scoped, reads=reads)
    kinds = {type(w.message): str(w.message) for w in caught}
    assert "['page', 'query']" in kinds[UntypedProviderOverwriteWarning]
    assert "['pk']" in kinds[UntypedProviderWarning]
    assert "'pk'" not in kinds[UntypedProviderOverwriteWarning]


@pytest.mark.parametrize(
    "provider",
    [pytest.param(_owner_typed, id="typed"), pytest.param(_owner_taken, id="takes-it-by-name")],
)
def test_a_typed_provider_or_one_taking_the_filter_by_name_does_not_warn(
    provider: Callable[..., Any],
) -> None:
    assert _overwrite_warnings(lambda: _filtered(provider)) == []


def test_a_read_only_the_service_s_input_data_takes_still_warns_of_the_overwrite() -> None:
    def own(*, query: str) -> dict[str, Any]:
        return {}

    caught = _overwrite_warnings(
        lambda: ServiceSpec(
            service=lambda **_: None,
            permissions=OPEN,
            validator=Titled(),
            reads=Parameters.of(Parameter("query", "string")),
            kwargs=_scoped,
            input_data=own,
        )
    )
    assert len(caught) == 1


def test_only_required_reads_and_no_reads_do_not_warn_of_the_overwrite() -> None:
    assert _overwrite_warnings(lambda: _target(kwargs=_scoped)) == []
    assert _overwrite_warnings(lambda: _target(kwargs=_scoped, reads=Parameters())) == []


def test_a_derived_spec_does_not_warn_of_the_overwrite_again() -> None:
    with pytest.warns(UntypedProviderOverwriteWarning):
        spec = _filtered(_owner_fills)
    assert _overwrite_warnings(lambda: spec.derive(permissions=None)) == []


@pytest.mark.django_db
def test_the_read_it_names_is_the_one_whose_sent_value_the_provider_replaces() -> None:
    ada, bea = make_user("ada"), make_user("bea")
    Note.objects.create(owner=ada, title="a")
    Note.objects.create(owner=bea, title="b")
    with pytest.warns(UntypedProviderOverwriteWarning, match="'owner'"):
        spec = _filtered(lambda: {"owner": ada.pk})
    result = dispatch(spec, principal=ada, arguments={"owner": bea.pk})
    assert [note.title for note in result.value] == ["a"]

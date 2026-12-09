from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import Any, ClassVar

import django_filters
import pytest
from django.db.models import QuerySet

from django_service_specs.adapters.filters.filter_set_parameters import filter_set_parameters
from django_service_specs.authorization.unrestricted import Unrestricted
from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.parameters import Parameters
from django_service_specs.pool.pool_seeds import DEFAULT_POOL_SEEDS
from django_service_specs.schema.spec_caller_input_schema import spec_caller_input_schema
from django_service_specs.selectors import utils as selector_utils
from django_service_specs.selectors.shape_queryset import shape_queryset
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.types.build_call_context import build_call_context
from django_service_specs.types.call_transport import call_transport
from django_service_specs.types.selector_kind import SelectorKind
from tests.dispatch.utils import make_user
from tests.dispatch_app.models import Note
from tests.parameters.utils import coded

_UNKNOWN = [("Unknown argument.", "unknown")]


def _notes() -> QuerySet[Note]:
    return Note.objects.all()


def _spec(filter_set: Any) -> SelectorSpec:
    return SelectorSpec(
        kind=SelectorKind.LIST,
        selector=_notes,
        permissions=[Unrestricted()],
        filter_set=filter_set,
    )


def _titles(rows: Any) -> list[str]:
    return sorted(row.title for row in rows)


def _three_notes() -> Any:
    ada = make_user("ada")
    for title, archived in (("draft", False), ("final", True), ("other", False)):
        Note.objects.create(owner=ada, title=title, archived=archived)
    return ada


class Kinds(django_filters.FilterSet):
    """Two filters; ``archived`` is declared to every transport but MCP."""

    title = django_filters.CharFilter()
    archived = django_filters.BooleanFilter()
    pk = django_filters.RangeFilter()

    class Meta:
        model = Note
        fields: ClassVar[list[str]] = []

    @classmethod
    def filters_for_call(cls, *, call_context: dict[str, Any]) -> Iterable[str]:
        if call_context.get("transport") == "mcp":
            return ("title",)
        return tuple(cls.base_filters)


class AsDocumented(django_filters.FilterSet):
    """The documented declaration, verbatim."""

    title = django_filters.CharFilter()
    archived = django_filters.BooleanFilter()

    class Meta:
        model = Note
        fields: ClassVar[list[str]] = []

    @classmethod
    def filters_for_call(cls, *, call_context: dict[str, Any]) -> Iterable[str]:
        if call_transport(call_context) == "mcp":
            return ("title",)
        return tuple(cls.base_filters)


class PopsInInit(django_filters.FilterSet):
    """django-filter's request-scoped idiom: a filter dropped from the bound instance."""

    title = django_filters.CharFilter()
    pk = django_filters.RangeFilter()

    class Meta:
        model = Note
        fields: ClassVar[list[str]] = []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.filters.pop("title")
        self.filters.pop("pk")


_MCP = build_call_context("mcp")
_REST = build_call_context("rest")


@pytest.mark.django_db
class TestAFilterTheBoundInstanceDroppedIsRefused:
    def test_through_shape_queryset(self) -> None:
        _three_notes()
        with pytest.raises(InvalidArguments) as caught:
            shape_queryset(Note.objects.all(), _spec(PopsInInit), {"title": "a"}, source_label="x")
        assert coded(caught.value.detail) == {"title": _UNKNOWN}

    def test_each_bound_of_a_dropped_range_is_refused_by_its_own_name(self) -> None:
        _three_notes()
        with pytest.raises(InvalidArguments) as caught:
            shape_queryset(Note.objects.all(), _spec(PopsInInit), {"pk_min": "1"}, source_label="x")
        assert coded(caught.value.detail) == {"pk_min": _UNKNOWN}

    def test_through_dispatch(self) -> None:
        ada = _three_notes()
        with pytest.raises(InvalidArguments) as caught:
            dispatch(_spec(PopsInInit), principal=ada, arguments={"title": "draft"})
        assert coded(caught.value.detail) == {"title": _UNKNOWN}

    def test_a_dropped_filter_not_sent_narrows_nothing(self) -> None:
        ada = _three_notes()
        assert _titles(dispatch(_spec(PopsInInit), principal=ada, arguments={}).value) == [
            "draft",
            "final",
            "other",
        ]


class TestTheSchemaFollowsTheCall:
    def test_a_filter_dropped_under_a_stamp_is_absent_under_it(self) -> None:
        schema = spec_caller_input_schema(_spec(Kinds), call_context=_MCP)
        assert sorted(schema["properties"]) == ["title"]

    def test_and_present_under_another(self) -> None:
        schema = spec_caller_input_schema(_spec(Kinds), call_context=_REST)
        assert sorted(schema["properties"]) == ["archived", "pk_max", "pk_min", "title"]

    def test_reads_stay_the_declaration_made_to_no_call(self) -> None:
        spec = _spec(Kinds)
        assert spec.reads.names() == spec.parameters().names()
        assert sorted(spec.reads.names()) == ["archived", "pk_max", "pk_min", "title"]


@pytest.mark.django_db
class TestOneSetUnderOneCallContext:
    def test_advertised_admitted_and_applied_agree(self) -> None:
        ada = _three_notes()
        spec = _spec(Kinds)
        advertised = set(spec.parameters(call_context=_MCP).names())
        pool = {"title": "draft", "archived": False, "pk_min": "1", "call_context": _MCP}
        handed = set(selector_utils._filter_data(Kinds, pool, call_context=_MCP))
        assert advertised == handed == {"title"}
        with pytest.raises(InvalidArguments) as caught:
            dispatch(spec, principal=ada, arguments={"archived": False}, call_context=_MCP)
        assert list(caught.value.detail) == ["archived"]
        result = dispatch(spec, principal=ada, arguments={"title": "draft"}, call_context=_MCP)
        assert _titles(result.value) == ["draft"]

    def test_with_no_context_every_filter_is_one_set(self) -> None:
        ada = _three_notes()
        spec = _spec(AsDocumented)
        pool = {"title": "draft", "archived": False}
        handed = set(selector_utils._filter_data(AsDocumented, pool, call_context=None))
        assert set(spec.parameters().names()) == handed == {"title", "archived"}
        result = dispatch(spec, principal=ada, arguments={"archived": True})
        assert _titles(result.value) == ["final"]

    def test_the_documented_declaration_drops_its_filter_under_mcp(self) -> None:
        ada = _three_notes()
        with pytest.raises(InvalidArguments) as caught:
            dispatch(
                _spec(AsDocumented), principal=ada, arguments={"archived": True}, call_context=_MCP
            )
        assert list(caught.value.detail) == ["archived"]

    def test_a_filter_declared_to_the_call_narrows_it(self) -> None:
        ada = _three_notes()
        result = dispatch(
            _spec(Kinds), principal=ada, arguments={"archived": True}, call_context=_REST
        )
        assert _titles(result.value) == ["final"]

    def test_shape_queryset_refuses_a_filter_not_declared_to_its_call(self) -> None:
        _three_notes()
        pool = {"archived": True, "call_context": _MCP}
        with pytest.raises(InvalidArguments) as caught:
            shape_queryset(Note.objects.all(), _spec(Kinds), pool, source_label="x")
        assert coded(caught.value.detail) == {"archived": _UNKNOWN}


@pytest.mark.django_db
class TestWhatTheFilterSetIsHanded:
    def test_one_naming_call_context_receives_the_call_s(self) -> None:
        handed: list[Any] = []

        class NamesTheContext(Kinds):
            def __init__(
                self, data: Any = None, queryset: Any = None, *, call_context: Any = None
            ) -> None:
                handed.append(call_context)
                super().__init__(data=data, queryset=queryset)

        ada = _three_notes()
        dispatch(_spec(NamesTheContext), principal=ada, arguments={}, call_context=_REST)
        assert handed == [_REST]

    def test_one_naming_a_seed_receives_it(self) -> None:
        handed: list[Any] = []

        class NamesASeed(Kinds):
            def __init__(
                self, data: Any = None, queryset: Any = None, *, tenant: Any = None
            ) -> None:
                handed.append(tenant)
                super().__init__(data=data, queryset=queryset)

        ada = _three_notes()
        seeds = DEFAULT_POOL_SEEDS.extend(tenant=lambda: "acme")
        dispatch(_spec(NamesASeed), principal=ada, arguments={}, pool_seeds=seeds)
        assert handed == ["acme"]

    def test_one_naming_prefix_is_never_handed_the_pool_s(self) -> None:
        handed: list[Any] = []

        class NamesPrefix(Kinds):
            def __init__(
                self, data: Any = None, queryset: Any = None, *, prefix: Any = None
            ) -> None:
                handed.append(prefix)
                super().__init__(data=data, queryset=queryset, prefix=prefix)

        _three_notes()
        pool = {"title": "draft", "prefix": "p"}
        rows = shape_queryset(Note.objects.all(), _spec(NamesPrefix), pool, source_label="x")
        assert _titles(rows) == ["draft"]
        assert handed == [None]

    def test_one_taking_keywords_is_handed_no_seed_and_no_context(self) -> None:
        handed: list[dict[str, Any]] = []

        class TakesKeywords(Kinds):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                handed.append(dict(kwargs))
                super().__init__(*args, **kwargs)

        ada = _three_notes()
        seeds = DEFAULT_POOL_SEEDS.extend(tenant=lambda: "acme")
        dispatch(
            _spec(TakesKeywords),
            principal=ada,
            arguments={"title": "draft"},
            pool_seeds=seeds,
            call_context=_REST,
        )
        [kwargs] = handed
        assert sorted(kwargs) == ["data", "queryset"]
        assert kwargs["data"] == {"title": "draft"}


class Kinded(django_filters.FilterSet):
    """A choice filter declared to every transport but MCP."""

    kind = django_filters.ChoiceFilter(field_name="title", choices=[("draft", "Draft")])

    class Meta:
        model = Note
        fields: ClassVar[list[str]] = []

    @classmethod
    def filters_for_call(cls, *, call_context: dict[str, Any]) -> Iterable[str]:
        return () if call_transport(call_context) == "mcp" else ("kind",)


def _restated(filter_set: Any, name: str, **changes: Any) -> Parameters:
    [found] = [p for p in filter_set_parameters(filter_set) if p.name == name]
    return Parameters.of(replace(found, **changes))


@pytest.mark.django_db
class TestAnOwnReadAlikeToAFilterFollowsIt:
    def test_out_of_a_call_that_drops_the_filter(self) -> None:
        spec = _spec(Kinds).derive(reads=_restated(Kinds, "archived"))
        assert sorted(spec_caller_input_schema(spec, call_context=_MCP)["properties"]) == ["title"]
        assert spec.parameters(call_context=_MCP).names() == {"title"}
        with pytest.raises(InvalidArguments) as caught:
            dispatch(
                spec, principal=_three_notes(), arguments={"archived": True}, call_context=_MCP
            )
        assert coded(caught.value.detail) == {"archived": _UNKNOWN}

    def test_and_stays_in_one_that_keeps_it(self) -> None:
        spec = _spec(Kinds).derive(reads=_restated(Kinds, "archived"))
        assert "archived" in spec_caller_input_schema(spec, call_context=_REST)["properties"]
        ada = _three_notes()
        arguments = {"archived": True}
        result = dispatch(spec, principal=ada, arguments=arguments, call_context=_REST)
        assert _titles(result.value) == ["final"]

    def test_a_selector_defaulting_it_gets_its_default_where_it_is_dropped(self) -> None:
        handed: list[Any] = []

        def notes(*, archived: Any = "unsent") -> QuerySet[Note]:
            handed.append(archived)
            return Note.objects.all()

        spec = _spec(Kinds).derive(selector=notes, reads=_restated(Kinds, "archived"))
        ada = _three_notes()
        dispatch(spec, principal=ada, arguments={}, call_context=_MCP)
        dispatch(spec, principal=ada, arguments={"archived": True}, call_context=_REST)
        assert handed == ["unsent", True]

    def test_relabelled_it_is_absent_where_dropped_and_present_with_its_labels_elsewhere(
        self,
    ) -> None:
        labels = {"draft": "First draft"}
        spec = _spec(Kinded).derive(reads=_restated(Kinded, "kind", choice_labels=labels))
        assert spec.parameters(call_context=_MCP).names() == set()
        [kind] = spec.parameters(call_context=_REST)
        assert dict(kind.choice_labels) == labels
        result = dispatch(
            spec, principal=_three_notes(), arguments={"kind": "draft"}, call_context=_REST
        )
        assert _titles(result.value) == ["draft"]

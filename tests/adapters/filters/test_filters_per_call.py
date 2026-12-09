from __future__ import annotations

from collections.abc import Iterable
from typing import Any, ClassVar

import django_filters
import pytest
from django.core.exceptions import ImproperlyConfigured

from django_service_specs.adapters.filters.filter_set_parameters import filter_set_parameters
from django_service_specs.types.build_call_context import build_call_context
from django_service_specs.validation.utils import filter_set_filters
from tests.dispatch_app.models import Note

_MCP = build_call_context("mcp")


class _Three(django_filters.FilterSet):
    title = django_filters.CharFilter()
    archived = django_filters.BooleanFilter()
    pk = django_filters.RangeFilter()

    class Meta:
        model = Note
        fields: ClassVar[list[str]] = []


class _Answers(_Three):
    asked: ClassVar[list[Any]] = []

    @classmethod
    def filters_for_call(cls, *, call_context: dict[str, Any]) -> Iterable[str]:
        cls.asked.append(call_context)
        return ["pk", "title"]


class _Unreadable:
    __signature__ = "not a signature"

    def __call__(self, **kwargs: Any) -> Iterable[str]:
        raise AssertionError("never asked")


class TestFilterSetFilters:
    def test_a_declaring_filter_set_answers_its_names_in_base_order(self) -> None:
        assert list(filter_set_filters(_Answers, call_context=_MCP)) == ["title", "pk"]

    def test_with_no_call_context_the_classmethod_is_not_asked(self) -> None:
        _Answers.asked.clear()
        assert list(filter_set_filters(_Answers, call_context=None)) == ["title", "archived", "pk"]
        assert _Answers.asked == []

    def test_the_classmethod_is_handed_the_call_s_dict(self) -> None:
        _Answers.asked.clear()
        filter_set_filters(_Answers, call_context=_MCP)
        assert _Answers.asked == [_MCP]

    def test_a_filter_set_with_no_classmethod_declares_every_filter(self) -> None:
        assert list(filter_set_filters(_Three, call_context=_MCP)) == ["title", "archived", "pk"]

    def test_a_classmethod_not_naming_call_context_is_never_asked(self) -> None:
        class Other(_Three):
            @classmethod
            def filters_for_call(cls, **kwargs: Any) -> Iterable[str]:
                raise AssertionError("never asked")

        assert list(filter_set_filters(Other, call_context=_MCP)) == ["title", "archived", "pk"]

    def test_one_whose_signature_cannot_be_read_is_never_asked(self) -> None:
        class Other(_Three):
            filters_for_call = _Unreadable()

        assert list(filter_set_filters(Other, call_context=_MCP)) == ["title", "archived", "pk"]

    def test_one_whose_signature_raises_value_error_is_never_asked(self) -> None:
        class Other(_Three):
            filters_for_call = max

        assert list(filter_set_filters(Other, call_context=_MCP)) == ["title", "archived", "pk"]

    def test_call_context_taken_positionally_only_is_never_asked(self) -> None:
        class Other(_Three):
            @classmethod
            def filters_for_call(cls, call_context: dict[str, Any], /) -> Iterable[str]:
                raise AssertionError("never asked")

        assert list(filter_set_filters(Other, call_context=_MCP)) == ["title", "archived", "pk"]

    def test_call_context_as_the_catch_all_s_name_is_never_asked(self) -> None:
        class Other(_Three):
            @classmethod
            def filters_for_call(cls, **call_context: Any) -> Iterable[str]:
                raise AssertionError("never asked")

        assert list(filter_set_filters(Other, call_context=_MCP)) == ["title", "archived", "pk"]

    def test_a_name_no_base_filter_holds_is_refused(self) -> None:
        class Other(_Three):
            @classmethod
            def filters_for_call(cls, *, call_context: dict[str, Any]) -> Iterable[str]:
                return ("title", "owner", "kind")

        with pytest.raises(ImproperlyConfigured, match=r"answered kind, owner, which"):
            filter_set_filters(Other, call_context=_MCP)

    def test_an_object_with_no_base_filters_declares_none(self) -> None:
        assert filter_set_filters(object(), call_context=_MCP) == {}


class TestFilterSetParametersPerCall:
    def test_with_a_call_context_only_the_declared_filters(self) -> None:
        assert [p.name for p in filter_set_parameters(_Answers, call_context=_MCP).items] == [
            "title",
            "pk_min",
            "pk_max",
        ]

    def test_with_none_every_filter_as_before(self) -> None:
        assert filter_set_parameters(_Answers).names() == filter_set_parameters(_Three).names()

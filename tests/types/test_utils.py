from __future__ import annotations

import dataclasses
import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Exists, F, OuterRef, Q
from django.utils.translation import gettext_lazy

from django_service_specs.output.output import OutputField
from django_service_specs.parameters.parameters import Parameter
from django_service_specs.pool.reserved_pool_seeds import RESERVED_POOL_SEEDS
from django_service_specs.types.affordance import Affordance
from django_service_specs.types.unset import UNSET
from django_service_specs.types.utils import (
    OUTPUT_FIELD_SCHEMA_KEYWORDS,
    PARAMETER_SCHEMA_KEYWORDS,
    PER_CALL_POOL_NAMES,
    affordance_alias,
    gettext_noop,
    is_json_native,
    is_row_condition,
    parse_iso_duration,
)
from tests.dispatch_app.models import Note


def test_the_per_call_names_and_the_ambient_seeds_partition_the_reserved_names() -> None:
    # ``types/`` cannot import ``pool/``, so the per-call names are written out rather than derived.
    assert PER_CALL_POOL_NAMES - {"serializer"} <= RESERVED_POOL_SEEDS
    ambient = RESERVED_POOL_SEEDS - PER_CALL_POOL_NAMES
    assert ambient == {"user", "impersonator", "progress", "call_context"}


def test_a_condition_naming_the_shapes_is_refused_at_its_declaration() -> None:
    """A condition reading what the caller sent would let the caller decide availability."""

    def by_query(*, shapes: Any) -> bool:
        return "query" in shapes

    with pytest.raises(ImproperlyConfigured, match="'shapes'"):
        Affordance(code="c", reason="r", when=by_query)


def test_an_orm_expression_is_a_row_condition_and_a_callable_is_not() -> None:
    assert is_row_condition(Q(archived=False))
    assert is_row_condition(Exists(Note.objects.filter(pk=OuterRef("pk"))))
    assert is_row_condition(F("archived"))
    assert not is_row_condition(lambda: True)
    assert not is_row_condition(True)


def test_an_alias_cannot_shadow_a_model_field() -> None:
    # Django refuses ``__`` in a field name, so a double-underscored alias is never one.
    assert affordance_alias("rename", "note_archived") == "affordance__rename__note_archived"


class TestIsJsonNative:
    @pytest.mark.parametrize(
        "value",
        [None, "text", 0, 1.5, True, [1, "a", None], (1, 2), {"key": [{"nested": False}]}],
    )
    def test_a_value_json_encodes_as_itself_is_native(self, value: Any) -> None:
        assert is_json_native(value) is True

    @pytest.mark.parametrize(
        "value",
        [
            Decimal("1.5"),
            dt.date(2026, 1, 1),
            dt.datetime(2026, 1, 1, 12, 0),
            len,
            UNSET,
            [1, Decimal("2")],
            (dt.date(2026, 1, 1),),
            {1: "an int key"},
            {"key": Decimal("1")},
            gettext_lazy("a lazy translation"),
            ["a", {"nested": gettext_lazy("deeper")}],
            {"a", "set"},
        ],
    )
    def test_a_value_json_cannot_carry_is_not_native_however_deep(self, value: Any) -> None:
        assert is_json_native(value) is False


class TestSchemaKeywords:
    @pytest.mark.parametrize(
        ("keywords", "declaration"),
        [
            pytest.param(PARAMETER_SCHEMA_KEYWORDS, Parameter, id="parameter"),
            pytest.param(OUTPUT_FIELD_SCHEMA_KEYWORDS, OutputField, id="output-field"),
        ],
    )
    def test_every_owner_named_is_a_field_of_the_declaration(
        self, keywords: Any, declaration: Any
    ) -> None:
        """The refusal sends an author to these names, so each must be one they can set."""
        fields = {field.name for field in dataclasses.fields(declaration)}
        owners = {owner for named in keywords.values() for owner in named}
        assert owners <= fields

    def test_neither_table_can_be_changed_by_a_reader(self) -> None:
        with pytest.raises(TypeError):
            PARAMETER_SCHEMA_KEYWORDS["pattern"] = ("format",)  # ty: ignore[invalid-assignment]


def test_gettext_noop_returns_the_msgid_unchanged_and_reads_no_setting() -> None:
    # Unlike Django's public marker, which reads USE_I18N when called.
    message = "Not found."
    assert gettext_noop(message) is message


@pytest.mark.parametrize(
    ("value", "parsed"),
    [
        ("P1Y", dt.timedelta(days=365)),
        ("P1Y35DT1H", dt.timedelta(days=400, hours=1)),
        ("-P1Y35DT1H", -dt.timedelta(days=400, hours=1)),
        ("P2Y70DT1.5S", dt.timedelta(days=800, seconds=1.5)),
        ("PT1H30M", dt.timedelta(hours=1, minutes=30)),
        ("1 01:30:00", dt.timedelta(days=1, hours=1, minutes=30)),
    ],
)
def test_parse_iso_duration_reads_pydantics_years_as_365_days(
    value: str, parsed: dt.timedelta
) -> None:
    assert parse_iso_duration(value) == parsed


@pytest.mark.parametrize(
    ("value", "parsed"),
    [
        ("P1W", dt.timedelta(days=7)),
        ("P2W", dt.timedelta(days=14)),
        ("-P1W", -dt.timedelta(days=7)),
        ("+P1W", dt.timedelta(days=7)),
        ("P1W2DT1H", dt.timedelta(days=9, hours=1)),
        ("-P1W2DT1H", -dt.timedelta(days=9, hours=1)),
        ("P1Y2W", dt.timedelta(days=379)),
        ("P1.5W", dt.timedelta(days=10, hours=12)),
        ("P1,5W", dt.timedelta(days=10, hours=12)),
        ("P1.5W2D", dt.timedelta(days=12, hours=12)),
        ("-P1.5W", -dt.timedelta(days=10, hours=12)),
    ],
)
def test_parse_iso_duration_reads_iso_weeks_as_7_days(value: str, parsed: dt.timedelta) -> None:
    assert parse_iso_duration(value) == parsed


@pytest.mark.parametrize("value", ["P1YX", "P1Y1M", "soon", "P1W1Y", "P1WX"])
def test_parse_iso_duration_answers_none_for_what_it_cannot_read(value: str) -> None:
    assert parse_iso_duration(value) is None

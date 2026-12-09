from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, Optional

import pytest
from django.db import models
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy
from pydantic import BaseModel, TypeAdapter

from django_service_specs.adapters.dataclass.dataclass_presenter import DataclassPresenter
from django_service_specs.adapters.dataclass.dataclass_validator import DataclassValidator
from django_service_specs.adapters.pydantic.pydantic_presenter import PydanticPresenter
from django_service_specs.adapters.pydantic.pydantic_validator import PydanticValidator
from django_service_specs.adapters.utils import (
    SCALARS,
    choice_labels,
    choice_pairs,
    scalar_type,
    strip,
)
from django_service_specs.output.output import OutputField
from django_service_specs.parameters.parameters import Parameter
from django_service_specs.types.unset import UnsetType
from django_service_specs.validation.validation_context import ValidationContext


class TestScalars:
    def test_each_scalar_declares_its_json_type_and_format(self) -> None:
        expected = {
            str: ("string", None),
            int: ("integer", None),
            float: ("number", None),
            bool: ("boolean", None),
            Decimal: ("string", "decimal"),
            dt.datetime: ("string", "date-time"),
            dt.date: ("string", "date"),
            dt.timedelta: ("string", "duration"),
        }
        assert expected == SCALARS

    def test_a_subclass_is_not_read_as_its_base(self) -> None:
        # Looked up by identity: bool is not an integer, datetime is not a date.
        assert SCALARS[bool] != SCALARS[int]
        assert SCALARS[dt.datetime] != SCALARS[dt.date]


class TestScalarType:
    @pytest.mark.parametrize(
        ("value", "json_type"),
        [
            (True, "boolean"),
            (1, "integer"),
            (1.5, "number"),
            ("a", "string"),
            ("1", "string"),
            (None, None),
            (Decimal("1"), None),
            ([], None),
        ],
    )
    def test_the_json_type_of_a_value_bool_first(self, value: Any, json_type: str | None) -> None:
        assert scalar_type(value) == json_type


class TestStrip:
    @pytest.mark.parametrize(
        "annotation",
        [
            Annotated[Optional[str], "m"],  # noqa: UP045 - typing.Union is what this spells
            Optional[Annotated[str, "m"]],  # noqa: UP045
            Annotated[str | None, "m"],
            Annotated[str, "m"] | None,
        ],
    )
    def test_annotated_and_none_nest_either_way_round(self, annotation: Any) -> None:
        assert strip(annotation) == (str, True, False, ("m",))

    def test_extras_are_collected_from_every_level_innermost_first(self) -> None:
        # The order a library building the type applies them in: each layer as written.
        annotation = Annotated[Annotated[int, "a", "b"] | None, "c", "d"]
        assert strip(annotation) == (int, True, False, ("a", "b", "c", "d"))

    def test_unset_type_is_omittable_and_adds_no_type(self) -> None:
        assert strip(str | None | UnsetType) == (str, True, True, ())

    def test_a_union_of_two_types_is_returned_as_the_union(self) -> None:
        base, nullable, omittable, extras = strip(int | str | None)
        assert (base, nullable, omittable, extras) == (int | str | None, True, False, ())

    def test_a_plain_annotation_is_returned_unchanged(self) -> None:
        assert strip(int) == (int, False, False, ())


class _Plain(Enum):
    RED = "red"


class _Shade(models.TextChoices):
    LIGHT = "l", "Light"
    DARK = "d", gettext_lazy("Dark")


def test_a_literal_has_no_labels() -> None:
    assert choice_labels(None) is None


def test_a_plain_enum_has_no_labels() -> None:
    assert choice_labels(_Plain) is None


def test_a_django_choices_enum_labels_each_value_and_keeps_a_lazy_label_lazy() -> None:
    labels = choice_labels(_Shade)
    assert labels == (("l", "Light"), ("d", "Dark"))
    assert labels is not None
    assert isinstance(labels[1][1], Promise)


def test_the_pairs_an_output_field_presents_render_a_lazy_label() -> None:
    # The pairs are the display a payload carries, so a lazy label is rendered here.
    pairs = choice_pairs(("l", "d"), _Shade)
    assert pairs == (("l", "Light"), ("d", "Dark"))
    assert pairs is not None
    assert all(type(display) is str for _, display in pairs)


def test_the_pairs_of_choices_with_no_labels_are_each_value_s_str() -> None:
    assert choice_pairs((1, 2), None) == ((1, "1"), (2, "2"))
    assert choice_pairs(None, None) is None


@dataclass
class _TookOut:
    took: dt.timedelta | None


class _TookModel(BaseModel):
    took: dt.timedelta | None


_DURATIONS = [
    dt.timedelta(0),
    dt.timedelta(days=2),
    dt.timedelta(days=1, hours=2, minutes=3, seconds=4),
    dt.timedelta(hours=1, minutes=30),
    dt.timedelta(hours=-1),
    dt.timedelta(days=-1, seconds=1),
    dt.timedelta(days=-3),
    dt.timedelta(microseconds=1),
    dt.timedelta(microseconds=-1),
    dt.timedelta(seconds=0.5),
    dt.timedelta(seconds=59, microseconds=999999),
    dt.timedelta(days=364, hours=23),
]


class TestDuration:
    def test_both_presenters_declare_a_duration_string(self) -> None:
        expected = OutputField("took", "string", format="duration", nullable=True)
        assert DataclassPresenter(_TookOut).output().get("took") == expected
        assert PydanticPresenter(_TookModel).output().get("took") == expected

    def test_both_validators_declare_a_duration_string(self) -> None:
        expected = Parameter("took", "string", required=True, format="duration", nullable=True)
        assert DataclassValidator(_TookOut).parameters().get("took") == expected
        assert PydanticValidator(_TookModel).parameters().get("took") == expected

    @pytest.mark.parametrize("value", _DURATIONS, ids=str)
    def test_both_presenters_spell_a_duration_as_pydantic_does(self, value: dt.timedelta) -> None:
        spelled = TypeAdapter(dt.timedelta).dump_python(value, mode="json")
        assert DataclassPresenter(_TookOut).present(_TookOut(value)) == {"took": spelled}
        assert PydanticPresenter(_TookModel).present(_TookModel(took=value)) == {"took": spelled}

    @pytest.mark.parametrize("value", [*_DURATIONS, dt.timedelta(days=400)], ids=str)
    def test_the_dataclass_spelling_decodes_back_through_both_validators(
        self, value: dt.timedelta
    ) -> None:
        (encoded,) = DataclassPresenter(_TookOut).present(_TookOut(value)).values()
        context = ValidationContext(principal=None)
        assert DataclassValidator(_TookOut).validate({"took": encoded}, context) == {"took": value}
        assert PydanticValidator(_TookModel).validate({"took": encoded}, context) == {"took": value}

    @pytest.mark.parametrize(
        "value",
        [dt.timedelta(days=400), -dt.timedelta(days=400, hours=1), dt.timedelta(days=730)],
        ids=str,
    )
    def test_pydantics_spelling_past_a_year_decodes_back_through_both_validators(
        self, value: dt.timedelta
    ) -> None:
        (encoded,) = PydanticPresenter(_TookModel).present(_TookModel(took=value)).values()
        assert "Y" in encoded
        context = ValidationContext(principal=None)
        assert DataclassValidator(_TookOut).validate({"took": encoded}, context) == {"took": value}
        assert PydanticValidator(_TookModel).validate({"took": encoded}, context) == {"took": value}

    def test_past_a_year_the_dataclass_spells_days_which_django_reads(self) -> None:
        presented = DataclassPresenter(_TookOut).present(_TookOut(dt.timedelta(days=400)))
        assert presented == {"took": "P400D"}

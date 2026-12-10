from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any, Literal

import pytest
from annotated_types import Len, MaxLen, MinLen
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.test import override_settings
from django.utils import translation
from pydantic import StringConstraints

from django_service_specs.adapters.dataclass.dataclass_validator import DataclassValidator
from django_service_specs.parameters.check_arguments import check_arguments
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.non_field_errors import NON_FIELD_ERRORS
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.unset import UNSET, UnsetType
from django_service_specs.validation.validated import Validated
from django_service_specs.validation.validation_context import ValidationContext
from tests.adapter_app.models import Status
from tests.adapters.dataclass.utils import (
    Address,
    Answer,
    Booking,
    Colour,
    Computed,
    Everything,
    Line,
    Priority,
    Range,
    Schedule,
)
from tests.adapters.utils import everything_arguments, line_arguments
from tests.parameters.utils import coded

CONTEXT = ValidationContext(principal=None)

REQUIRED = "This field is required."


def _refusal(cls: type[Any], arguments: dict[str, Any]) -> dict[Any, Any]:
    with pytest.raises(InvalidArguments) as caught:
        DataclassValidator(cls).validate(arguments, CONTEXT)
    return caught.value.detail


@dataclass
class _Price:
    price: Decimal


@dataclass
class _When:
    at: dt.datetime


@dataclass
class _Day:
    on: dt.date


@dataclass
class _Took:
    took: dt.timedelta


@dataclass
class _Patch:
    # No default: UnsetType alone is what makes it optional.
    bio: str | None | UnsetType


@dataclass
class _Maybe:
    address: Address | None
    scores: list[int | None]


@dataclass
class _Defaults:
    price: Decimal = Decimal("9.99")
    colour: Colour = Colour.RED
    on: dt.date = dt.date(2024, 1, 1)
    address: Address | UnsetType = UNSET


@dataclass
class _Unmappable:
    blob: set[int]


# --- construction ----------------------------------------------------------------


@pytest.mark.parametrize("cls", [dict, Address("Oslo")])
def test_refuses_anything_but_a_dataclass_type(cls: Any) -> None:
    with pytest.raises(ImproperlyConfigured, match="DataclassValidator takes a dataclass type"):
        DataclassValidator(cls)


def test_annotations_are_read_on_first_use_not_at_construction() -> None:
    validator = DataclassValidator(_Unmappable)
    with pytest.raises(ImproperlyConfigured, match="_Unmappable.blob"):
        validator.parameters()


# --- parameters() ---------------------------------------------------------------------


def test_parameters_map_every_supported_annotation() -> None:
    address = Parameters.of(
        Parameter("city", "string", required=True),
        Parameter("postcode", "string", nullable=True, default=None),
    )
    line = Parameters.of(
        Parameter("pk", "integer", nullable=True, default=None),
        Parameter("sku", "string", required=True),
        Parameter("quantity", "integer", required=True),
        Parameter("ship_to", "object", required=True, fields=address),
    )
    assert DataclassValidator(Everything).parameters() == Parameters.of(
        Parameter("name", "string", required=True),
        Parameter("count", "integer", required=True),
        Parameter("ratio", "number", required=True),
        Parameter("active", "boolean", required=True),
        Parameter("price", "string", required=True, format="decimal"),
        Parameter("at", "string", required=True, format="date-time"),
        Parameter("on", "string", required=True, format="date"),
        # A Django ``Choices`` enum labels its values.
        Parameter(
            "status",
            "string",
            required=True,
            choices=("draft", "published"),
            choice_labels=(("draft", "Draft"), ("published", "Published")),
        ),
        Parameter(
            "priority",
            "integer",
            required=True,
            choices=(1, 2),
            choice_labels=((1, "Low"), (2, "High")),
        ),
        Parameter("colour", "string", required=True, choices=("red", "blue")),
        Parameter("mode", "string", required=True, choices=("fast", "slow")),
        Parameter("tags", "array", required=True, items="string"),
        Parameter("address", "object", required=True, fields=address),
        Parameter("lines", "array", required=True, items=line),
        Parameter("note", "string", nullable=True, default=None),
        Parameter("bio", "string", nullable=True),
        Parameter("level", "integer", default=3),
        Parameter("extras", "array", items="integer"),
    )


def test_a_default_is_reported_as_the_argument_that_would_send_it() -> None:
    parameters = DataclassValidator(_Defaults).parameters()
    assert [p.default for p in parameters] == ["9.99", "red", "2024-01-01", UNSET]
    assert not any(p.required for p in parameters)


def test_unset_type_alone_makes_a_field_optional() -> None:
    (bio,) = DataclassValidator(_Patch).parameters()
    assert (bio.required, bio.nullable, bio.default) == (False, True, UNSET)


def test_a_field_the_dataclass_computes_is_not_a_parameter() -> None:
    assert DataclassValidator(Computed).parameters().names() == {"base"}


# --- validate(): values -----------------------------------------------------------------


def test_validate_decodes_into_the_declared_types() -> None:
    values = DataclassValidator(Everything).validate(everything_arguments(), CONTEXT)
    assert values == {
        "name": "Order",
        "count": 2,
        "ratio": 0.5,
        "active": True,
        "price": Decimal("12.50"),
        "at": dt.datetime(2024, 6, 1, 12, tzinfo=dt.timezone.utc),
        "on": dt.date(2024, 6, 1),
        "status": Status.DRAFT,
        "priority": Priority.HIGH,
        "colour": Colour.RED,
        "mode": "fast",
        "tags": ["a", "b"],
        "address": Address("Oslo", "0150"),
        # A dataclass equals only an instance of its own class, so this also holds each row.
        "lines": [Line(sku="A-1", quantity=1, ship_to=Address("Oslo"))],
        "note": None,
        "bio": UNSET,
        "level": 3,
        "extras": [],
    }
    assert type(values["colour"]) is Colour
    assert type(values["status"]) is Status


def test_a_row_declaring_its_key_carries_it() -> None:
    values = DataclassValidator(Everything).validate(
        everything_arguments(lines=[line_arguments(pk=7), line_arguments()]), CONTEXT
    )
    assert [line.pk for line in values["lines"]] == [7, None]


def test_a_number_takes_an_integer_and_holds_a_float() -> None:
    values = DataclassValidator(Everything).validate(everything_arguments(ratio=2), CONTEXT)
    assert values["ratio"] == 2.0
    assert type(values["ratio"]) is float


@pytest.mark.parametrize(
    ("argument", "expected"),
    [("3.10", Decimal("3.10")), (3, Decimal("3")), (0.1, Decimal("0.1"))],
)
def test_a_decimal_takes_a_string_or_a_json_number(argument: Any, expected: Decimal) -> None:
    values = DataclassValidator(_Price).validate({"price": argument}, CONTEXT)
    assert values["price"] == expected
    # Equal is not enough: Decimal(0.1) == Decimal("0.1") is False.
    assert str(values["price"]) == str(expected)


@pytest.mark.parametrize(
    ("argument", "expected"),
    [
        ("12.50", Decimal("12.50")),
        ("\u0661\u0662.\u0665", Decimal("12.5")),
        ("\uff15", Decimal("5")),
    ],
)
def test_a_decimal_string_is_read_as_decimal_reads_it_in_any_digit_script(
    argument: str, expected: Decimal
) -> None:
    # Django's ``DecimalField``.
    values = DataclassValidator(_Price).validate({"price": argument}, CONTEXT)
    assert str(values["price"]) == str(expected)


def test_unset_type_with_no_default_is_filled_with_unset() -> None:
    assert DataclassValidator(_Patch).validate({}, CONTEXT) == {"bio": UNSET}
    assert DataclassValidator(_Patch).validate({"bio": None}, CONTEXT) == {"bio": None}


def test_nullable_objects_and_elements_take_null() -> None:
    values = DataclassValidator(_Maybe).validate({"address": None, "scores": [1, None]}, CONTEXT)
    assert values == {"address": None, "scores": [1, None]}


def test_a_computed_field_is_neither_taken_nor_returned() -> None:
    assert DataclassValidator(Computed).validate({"base": 2}, CONTEXT) == {"base": 2}
    detail = _refusal(Computed, {"base": 2, "doubled": 4})
    assert detail == {"doubled": ["Unknown argument."]}


# --- validate(): time zones -------------------------------------------------------------


@override_settings(TIME_ZONE="Europe/Paris")
def test_an_offset_less_date_time_is_made_aware_in_the_current_time_zone() -> None:
    # USE_TZ and naive: the one combination that converts.
    at = DataclassValidator(_When).validate({"at": "2024-06-01T12:00:00"}, CONTEXT)["at"]
    assert at.utcoffset() == dt.timedelta(hours=2)
    assert at == dt.datetime(2024, 6, 1, 10, tzinfo=dt.timezone.utc)


@override_settings(TIME_ZONE="Europe/Paris")
def test_a_date_time_with_an_offset_keeps_it() -> None:
    # USE_TZ and aware: nothing to convert, and the offset sent is the one kept.
    at = DataclassValidator(_When).validate({"at": "2024-06-01T12:00:00-05:00"}, CONTEXT)["at"]
    assert at.utcoffset() == dt.timedelta(hours=-5)


@override_settings(USE_TZ=False)
def test_without_use_tz_an_offset_less_date_time_stays_naive() -> None:
    at = DataclassValidator(_When).validate({"at": "2024-06-01T12:00:00"}, CONTEXT)["at"]
    assert at == dt.datetime(2024, 6, 1, 12)
    assert at.tzinfo is None


# --- validate(): refusals ------------------------------------------------------------------


def test_every_required_field_is_reported_not_the_first() -> None:
    detail = _refusal(Everything, {})
    required = {p.name for p in DataclassValidator(Everything).parameters() if p.required}
    assert detail == {name: [REQUIRED] for name in required}


@pytest.mark.parametrize(
    ("overrides", "detail"),
    [
        ({"name": 5}, {"name": ["Expected a string."]}),
        ({"count": "3"}, {"count": ["Expected an integer."]}),
        # bool subclasses int in Python and is not an integer on the wire.
        ({"count": True}, {"count": ["Expected an integer."]}),
        ({"count": 2.0}, {"count": ["Expected an integer."]}),
        ({"ratio": "0.5"}, {"ratio": ["Expected a number."]}),
        ({"active": 1}, {"active": ["Expected a boolean."]}),
        ({"count": None}, {"count": ["This field cannot be null."]}),
        ({"tags": "a"}, {"tags": ["Expected an array."]}),
        ({"address": "Oslo"}, {"address": ["Expected an object."]}),
        ({"address": None}, {"address": ["This field cannot be null."]}),
        ({"tenant": "acme"}, {"tenant": ["Unknown argument."]}),
    ],
)
def test_a_wrong_json_type_is_refused_not_a_crash(overrides: dict, detail: dict) -> None:
    assert _refusal(Everything, everything_arguments(**overrides)) == detail


@pytest.mark.parametrize(
    ("overrides", "detail"),
    [
        (
            {"status": "archived"},
            {"status": ["Select a valid choice. archived is not one of the available choices."]},
        ),
        (
            {"colour": "green"},
            {"colour": ["Select a valid choice. green is not one of the available choices."]},
        ),
        (
            {"mode": "idle"},
            {"mode": ["Select a valid choice. idle is not one of the available choices."]},
        ),
        # The JSON type is checked before membership: ``True == 1`` in Python.
        ({"priority": True}, {"priority": ["Expected an integer."]}),
        ({"mode": 1}, {"mode": ["Expected a string."]}),
    ],
)
def test_a_value_outside_the_choices_is_refused(overrides: dict, detail: dict) -> None:
    assert _refusal(Everything, everything_arguments(**overrides)) == detail


@pytest.mark.parametrize(
    "argument",
    [
        # A Decimal is the case only the JSON type check answers: its str parses.
        Decimal("1.5"),
        True,
        [1],
    ],
)
def test_a_decimal_that_is_neither_a_string_nor_a_number_is_refused(argument: Any) -> None:
    assert _refusal(_Price, {"price": argument}) == {
        "price": ["Expected a decimal string or a number."]
    }


@pytest.mark.parametrize("argument", ["twelve", "NaN", "Infinity"])
def test_a_decimal_that_is_not_a_finite_number_is_refused(argument: Any) -> None:
    assert _refusal(_Price, {"price": argument}) == {"price": ["Enter a number."]}


@pytest.mark.parametrize("argument", [10**400, -(10**400)], ids=["above", "below"])
def test_an_integer_past_a_float_s_range_is_no_number(argument: int) -> None:
    # JSON's number has no range, so the shape check passes the integer on.
    detail = _refusal(Everything, everything_arguments(ratio=argument))
    assert coded(detail) == {"ratio": [("Enter a number.", "invalid")]}


def test_a_decimal_sent_as_an_integer_is_read_whatever_its_digits() -> None:
    # Past the 4300 digits ``str`` writes an int in from Python 3.10.7 on.
    argument = 10**5000
    assert DataclassValidator(_Price).validate({"price": argument}, CONTEXT) == {
        "price": Decimal(argument)
    }


@pytest.mark.parametrize(
    "argument",
    [
        1717243200,  # not a string
        "next tuesday",
        "2024-02-30T10:00:00",
    ],
)
def test_a_date_time_django_cannot_parse_is_refused(argument: Any) -> None:
    assert _refusal(_When, {"at": argument}) == {"at": ["Enter a valid date/time."]}


@pytest.mark.parametrize("argument", [20240601, "June", "2024-02-30"])
def test_a_date_django_cannot_parse_is_refused(argument: Any) -> None:
    assert _refusal(_Day, {"on": argument}) == {"on": ["Enter a valid date."]}


def test_a_duration_in_iso_weeks_is_read_as_seven_days_each() -> None:
    assert DataclassValidator(_Took).validate({"took": "P1W"}, CONTEXT) == {
        "took": dt.timedelta(days=7)
    }


@pytest.mark.parametrize(
    "argument",
    [5400, "soon", "P1M", "P1000000000D", "P9999999Y"],
    ids=["number", "text", "months", "past-timedelta-range", "years-past-timedelta-range"],
)
def test_a_duration_django_cannot_parse_is_refused(argument: Any) -> None:
    """Past a ``timedelta``'s range Django's parser raises ``OverflowError``, not ``ValueError``."""
    assert _refusal(_Took, {"took": argument}) == {"took": ["Enter a valid duration."]}


def test_a_scalar_element_is_refused_at_its_index() -> None:
    detail = _refusal(Everything, everything_arguments(tags=["a", 1, "c", None]))
    assert detail == {
        "tags": {1: ["Expected a string."], 3: ["This field cannot be null."]},
    }


def test_bad_rows_are_refused_by_index_and_only_the_rows_that_failed() -> None:
    lines = [
        line_arguments(),
        line_arguments(quantity="two", tenant="acme"),
        "A-3",
        None,
        line_arguments(ship_to={"postcode": 150}),
    ]
    detail = _refusal(Everything, everything_arguments(lines=lines))
    assert detail == {
        "lines": {
            1: {"quantity": ["Expected an integer."], "tenant": ["Unknown argument."]},
            # A message about a row itself sits inside the row.
            2: {"non_field_errors": ["Expected an object."]},
            3: {"non_field_errors": ["This field cannot be null."]},
            4: {"ship_to": {"city": [REQUIRED], "postcode": ["Expected a string."]}},
        }
    }


def test_the_tree_holds_int_row_keys_and_str_messages() -> None:
    detail = _refusal(
        Everything, everything_arguments(name=None, lines=[line_arguments(), line_arguments(sku=1)])
    )
    (row,) = detail["lines"]
    assert type(row) is int
    # A ``str`` each, carrying its code: never a lazy translation.
    assert all(isinstance(message, str) for message in detail["name"])
    assert coded(detail["name"]) == [("This field cannot be null.", "null")]


def test_every_failure_is_collected_across_levels() -> None:
    detail = _refusal(Everything, everything_arguments(count="x", address={}, lines=[{}]))
    assert set(detail) == {"count", "address", "lines"}
    assert detail["lines"][0] == {
        "sku": [REQUIRED],
        "quantity": [REQUIRED],
        "ship_to": [REQUIRED],
    }


def test_post_init_value_error_is_a_message_about_that_object() -> None:
    assert _refusal(Range, {"start": 5, "end": 1}) == {
        "non_field_errors": ["The range ends before it starts."]
    }


def test_post_init_value_error_in_a_row_lands_inside_the_row() -> None:
    ranges = [{"start": 1, "end": 2}, {"start": 5, "end": 1}]
    assert _refusal(Schedule, {"ranges": ranges}) == {
        "ranges": {1: {"non_field_errors": ["The range ends before it starts."]}}
    }


def test_post_init_django_validation_error_is_a_message_about_that_object() -> None:
    assert _refusal(Booking, {"nights": 40}) == {
        "non_field_errors": ["A booking is at most 30 nights."]
    }


def test_messages_are_translated_when_raised() -> None:
    with translation.override("fr"):
        detail = _refusal(_Price, {})
    assert detail == {"price": ["Ce champ est obligatoire."]}


@dataclass
class _Typed:
    count: int
    price: Decimal
    status: Status
    prices: list[Decimal]


@pytest.mark.parametrize(
    "arguments",
    [
        {"count": "three"},
        {"price": True},
        {"status": "archived"},
        {"prices": ["1", "many"]},
        {"prices": [True]},
        {"prices": ["NaN"]},
    ],
    ids=[
        "type",
        "decimal",
        "choice",
        "decimal-element",
        "decimal-element-type",
        "decimal-element-not-finite",
    ],
)
def test_the_validator_and_the_shape_check_refuse_a_fault_in_the_same_words(
    arguments: dict[str, Any],
) -> None:
    # Dispatch puts the shape check in front of the Validator.
    valid = {"count": 1, "price": "1.5", "status": Status.values[0], "prices": []}
    validator = DataclassValidator(_Typed)
    with pytest.raises(InvalidArguments) as shape:
        check_arguments(validator.parameters(), {**valid, **arguments})
    assert shape.value.detail == _refusal(_Typed, {**valid, **arguments})


@dataclass
class _Dated:
    prices: list[Decimal]
    at: list[dt.datetime]
    on: list[dt.date]


def test_a_list_of_decimals_declares_each_element_a_decimal() -> None:
    # A date or a date-time element takes no format on an array.
    params = DataclassValidator(_Dated).parameters()
    assert [(p.name, p.items, p.format) for p in params] == [
        ("prices", "string", "decimal"),
        ("at", "string", None),
        ("on", "string", None),
    ]


def test_the_shape_check_takes_each_decimal_element_as_the_validator_does() -> None:
    # A scalar decimal takes a JSON number as well as a string.
    validator = DataclassValidator(_Dated)
    arguments = {"prices": [1.5, "2.25", 3], "at": [], "on": []}
    assert check_arguments(validator.parameters(), arguments) == arguments
    assert validator.validate(arguments, CONTEXT)["prices"] == [
        Decimal("1.5"),
        Decimal("2.25"),
        Decimal("3"),
    ]


def test_a_list_declares_no_length_and_the_setting_bounds_it() -> None:
    parameters = DataclassValidator(_Dated).parameters()
    assert {(p.min_length, p.max_length) for p in parameters} == {(None, None)}
    with (
        override_settings(SERVICE_SPECS_MAX_ARRAY_LENGTH=2),
        pytest.raises(InvalidArguments) as caught,
    ):
        check_arguments(parameters, {"prices": ["1", "2", "3"], "at": [], "on": []})
    assert coded(caught.value.detail) == {
        "prices": [("Ensure this field has no more than 2 elements.", "max_length")]
    }


@dataclass
class _Tagged:
    modes: list[Literal["fast", "slow"]]
    colours: list[Colour]
    statuses: list[Status]


def test_a_list_of_choices_declares_them_for_each_element() -> None:
    # ``items`` holds only the element's JSON type, and an array's choices constrain each element.
    params = DataclassValidator(_Tagged).parameters()
    assert [(p.name, p.items, p.choices) for p in params] == [
        ("modes", "string", ("fast", "slow")),
        ("colours", "string", ("red", "blue")),
        ("statuses", "string", ("draft", "published")),
    ]


@dataclass
class _Gaps:
    scores: list[int | None]
    addresses: list[Address | None]
    modes: list[Literal["fast", None]]
    tags: list[str]


def test_a_nullable_element_is_declared_on_the_array_and_not_as_the_array() -> None:
    params = DataclassValidator(_Gaps).parameters()
    assert [(p.name, p.items_nullable, p.nullable) for p in params] == [
        ("scores", True, False),
        ("addresses", True, False),
        # ``Literal["fast", None]`` spells a nullable choice: the null is the element's to take.
        ("modes", True, False),
        ("tags", False, False),
    ]
    modes = params.get("modes")
    assert modes is not None and modes.choices == ("fast",)


def test_the_shape_check_passes_the_null_elements_the_validator_takes() -> None:
    # Dispatch runs the shape check before the Validator.
    params = DataclassValidator(_Gaps).parameters()
    arguments = {
        "scores": [1, None],
        "addresses": [None, {"city": "Oslo"}],
        "modes": [None, "fast"],
        "tags": ["a"],
    }
    values = DataclassValidator(_Gaps).validate(check_arguments(params, arguments), CONTEXT)
    assert values == {
        "scores": [1, None],
        "addresses": [None, Address(city="Oslo")],
        "modes": [None, "fast"],
        "tags": ["a"],
    }
    with pytest.raises(InvalidArguments) as caught:
        check_arguments(params, {**arguments, "tags": [None]})
    assert caught.value.detail == {"tags": {0: ["Expected a string."]}}


@dataclass
class _Statuses:
    statuses: list[Status]


def test_a_list_of_django_choices_labels_each_element_s_choices() -> None:
    (statuses,) = DataclassValidator(_Statuses).parameters()
    assert statuses.choices == ("draft", "published")
    assert statuses.choice_labels == (("draft", "Draft"), ("published", "Published"))


@dataclass
class _Poll:
    answer: Answer


def test_a_label_stays_lazy_until_a_reader_renders_it() -> None:
    (answer,) = DataclassValidator(_Poll).parameters()
    assert answer.choice_labels is not None
    (_, label), _ = answer.choice_labels
    # Not rendered here: the schema renders it, in the language active then.
    with translation.override("fr"):
        assert str(label) == "Oui"
    assert str(label) == "Yes"


def test_the_call_s_data_is_the_instance_and_its_fields_are_the_values() -> None:
    validated = DataclassValidator(Everything).validated(everything_arguments(), CONTEXT)
    assert isinstance(validated.data, Everything)
    assert validated.values == DataclassValidator(Everything).validate(
        everything_arguments(), CONTEXT
    )
    # The values are the instance's own, not a second build of it.
    assert all(validated.values[name] is getattr(validated.data, name) for name in validated.values)
    assert dict(validated.pool) == {}


def test_the_values_leave_out_a_field_the_dataclass_computes() -> None:
    validated = DataclassValidator(Computed).validated({"base": 2}, CONTEXT)
    assert validated.values == {"base": 2}
    assert validated.data == Computed(base=2)
    assert validated.data.doubled == 4


@pytest.mark.parametrize("method", ["validate", "validated"])
def test_a_partial_call_is_refused_as_the_spec_s_error(method: str) -> None:
    # A dataclass instance holds every field, so a call that may leave some out cannot build one.
    validator = DataclassValidator(_Price)
    with pytest.raises(
        ImproperlyConfigured,
        match=re.escape(
            "DataclassValidator(_Price) cannot validate a partial call: a dataclass "
            "instance holds every field."
        ),
    ):
        getattr(validator, method)({"price": "1.00"}, ValidationContext(None, partial=True))


def test_a_partial_spec_over_it_is_refused_when_declared() -> None:
    # Not on the first call: a spec reaches transports that dispatch it without ever asking.
    with pytest.raises(ImproperlyConfigured) as refused:
        ServiceSpec(service=print, validator=DataclassValidator(_Price), partial=True)
    message = str(refused.value)
    assert "declares partial=True with a DataclassValidator" in message
    assert "which cannot validate a partial call" in message


def test_a_subclass_that_handles_a_partial_call_says_so() -> None:
    # The flag is the class's statement, so a subclass that returns only what
    # was sent sets it back and is declared partial.
    class _PartialPrice(DataclassValidator):
        supports_partial = True

    spec = ServiceSpec(service=print, validator=_PartialPrice(_Price), partial=True)
    assert spec.partial is True


def test_a_subclass_may_extend_validated_through_validate() -> None:
    # The base class's default reads this way round, so a subclass that adds a
    # bound value on top of ``validate()`` must not loop back into itself.
    class Binding(DataclassValidator):
        def validated(self, arguments: Any, context: ValidationContext) -> Validated:
            values = self.validate(arguments, context)
            return Validated(values=values, data=values, pool={"bound": "yes"})

    validated = Binding(_Price).validated({"price": "1.00"}, CONTEXT)
    assert (validated.values, dict(validated.pool)) == (
        {"price": Decimal("1.00")},
        {"bound": "yes"},
    )


@dataclass
class _Coded:
    title: str
    kind: Literal["draft", "final"] = "draft"
    price: Decimal = Decimal("1")
    at: dt.datetime | None = None
    on: dt.date | None = None


class TestRefusalCodes:
    """Each refusal carries the code a DRF field gives the same mistake."""

    @pytest.mark.parametrize(
        ("arguments", "expected"),
        [
            pytest.param({}, {"title": [("This field is required.", "required")]}, id="required"),
            pytest.param(
                {"title": None}, {"title": [("This field cannot be null.", "null")]}, id="null"
            ),
            pytest.param(
                {"title": "t", "extra": 1},
                {"extra": [("Unknown argument.", "unknown")]},
                id="unknown",
            ),
            pytest.param(
                {"title": "t", "kind": "gone"},
                {
                    "kind": [
                        (
                            "Select a valid choice. gone is not one of the available choices.",
                            "invalid_choice",
                        )
                    ]
                },
                id="choice",
            ),
            pytest.param(
                {"title": "t", "price": "abc"},
                {"price": [("Enter a number.", "invalid")]},
                id="decimal",
            ),
            pytest.param(
                {"title": "t", "price": "NaN"},
                {"price": [("Enter a number.", "invalid")]},
                id="decimal-not-finite",
            ),
            pytest.param(
                {"title": "t", "at": "soon"},
                {"at": [("Enter a valid date/time.", "invalid")]},
                id="date-time",
            ),
            pytest.param(
                {"title": "t", "on": "soon"},
                {"on": [("Enter a valid date.", "invalid")]},
                id="date",
            ),
            pytest.param({"title": 3}, {"title": [("Expected a string.", "invalid")]}, id="type"),
        ],
    )
    def test_each_refusal_carries_its_code(
        self, arguments: dict[str, Any], expected: dict[str, Any]
    ) -> None:
        assert coded(_refusal(_Coded, arguments)) == expected

    @pytest.mark.parametrize(
        ("raised", "expected"),
        [
            pytest.param(
                ValueError("Out of range."), [("Out of range.", "invalid")], id="value-error"
            ),
            pytest.param(
                ValidationError("Taken.", code="taken"), [("Taken.", "taken")], id="its-own-code"
            ),
            pytest.param(ValidationError("Bad."), [("Bad.", "invalid")], id="no-code"),
            pytest.param(
                ValidationError("Over %(limit)s.", code="over", params={"limit": 3}),
                [("Over 3.", "over")],
                id="params",
            ),
            pytest.param(
                ValidationError(
                    {
                        "title": [ValidationError("Short.", code="short")],
                        "body": [ValidationError("Empty.")],
                    }
                ),
                [("Short.", "short"), ("Empty.", "invalid")],
                id="by-field",
            ),
        ],
    )
    def test_a_post_init_refusal_keeps_django_s_code_or_says_invalid(
        self, raised: Exception, expected: list[tuple[str, str]]
    ) -> None:
        # DRF's own default for a message raised with no code is ``invalid``.
        @dataclass
        class Checked:
            title: str

            def __post_init__(self) -> None:
                raise raised

        assert coded(_refusal(Checked, {"title": "t"})) == {"non_field_errors": expected}


def test_unsendable_is_empty_since_every_required_field_is_a_parameter() -> None:
    validator = DataclassValidator(Address)

    required = validator.parameters().get("city")
    assert required is not None
    assert required.required
    assert validator.unsendable == frozenset()


@dataclass
class _Scored:
    scores: dict[str, int]
    weights: dict[str, Decimal | None] | None = None
    stops: dict[str, Address] | None = None


class TestStrKeyedMap:
    def test_it_is_declared_an_object_with_no_fields(self) -> None:
        # Parameters cannot say "every value is an X".
        assert DataclassValidator(_Scored).parameters() == Parameters(
            (
                Parameter("scores", "object", required=True),
                Parameter("weights", "object", required=False, default=None, nullable=True),
                Parameter("stops", "object", required=False, default=None, nullable=True),
            )
        )

    def test_each_value_is_decoded_into_the_declared_type(self) -> None:
        values = DataclassValidator(_Scored).validate(
            {
                "scores": {"clarity": 4, "rigour": 5},
                "weights": {"clarity": "0.5", "rigour": None},
                "stops": {"home": {"city": "Oslo"}},
            },
            CONTEXT,
        )
        assert values == {
            "scores": {"clarity": 4, "rigour": 5},
            "weights": {"clarity": Decimal("0.5"), "rigour": None},
            "stops": {"home": Address("Oslo")},
        }

    def test_the_shape_check_passes_the_map_the_validator_takes(self) -> None:
        arguments = {"scores": {"clarity": 4}, "stops": {"home": {"city": "Oslo"}}}
        parameters = DataclassValidator(_Scored).parameters()
        assert check_arguments(parameters, arguments) == arguments

    def test_a_value_is_refused_at_its_key_and_only_the_values_that_failed(self) -> None:
        # The tree pydantic's own adapter gives a str-keyed dict.
        detail = _refusal(
            _Scored,
            {
                "scores": {"clarity": 4, "rigour": "x"},
                "weights": {"clarity": None, "rigour": True},
                "stops": {"home": {}, "work": 3},
            },
        )
        assert coded(detail) == {
            "scores": {"rigour": [("Expected an integer.", "invalid")]},
            "weights": {"rigour": [("Expected a decimal string or a number.", "invalid")]},
            "stops": {
                "home": {"city": [(REQUIRED, "required")]},
                "work": {NON_FIELD_ERRORS: [("Expected an object.", "invalid")]},
            },
        }

    @pytest.mark.parametrize(
        "argument",
        [
            [4],
            "clarity",
            # Only a caller skipping the shape check can send one: JSON's keys are strings.
            {1: 4},
        ],
    )
    def test_a_map_that_is_not_a_json_object_is_refused(self, argument: Any) -> None:
        detail = _refusal(_Scored, {"scores": argument})
        assert coded(detail) == {"scores": [("Expected an object.", "invalid")]}

    def test_a_null_map_is_refused_unless_it_is_nullable(self) -> None:
        detail = _refusal(_Scored, {"scores": None})
        assert coded(detail) == {"scores": [("This field cannot be null.", "null")]}
        values = DataclassValidator(_Scored).validate({"scores": {}, "weights": None}, CONTEXT)
        assert values["weights"] is None


@dataclass
class _Held:
    rows: tuple[Address, ...]
    tags: tuple[str, ...]


def test_a_homogeneous_tuple_is_declared_an_array_and_decoded_to_a_tuple() -> None:
    validator = DataclassValidator(_Held)
    assert [(p.name, p.type) for p in validator.parameters()] == [
        ("rows", "array"),
        ("tags", "array"),
    ]
    held = validator.validate(
        {"rows": [{"city": "Oslo", "postcode": None}], "tags": ["a", "b"]}, CONTEXT
    )
    assert held["tags"] == ("a", "b")
    assert held["rows"] == (Address("Oslo", None),)


class _Text(str):
    pass


@dataclass
class _Lengths:
    title: Annotated[str, MaxLen(100)]
    code: Annotated[str, MinLen(2)] = "ab"
    both: Annotated[str, Len(2, 4)] | None = None
    later: Annotated[str, MaxLen(6), MaxLen(8)] = ""
    tags: list[Annotated[str, MaxLen(3)]] | None = None
    open: str = ""


class TestStringLengths:
    def test_a_str_s_length_is_its_json_schema_extra(self) -> None:
        params = DataclassValidator(_Lengths).parameters()
        assert [(p.name, p.json_schema_extra, p.min_length, p.max_length) for p in params] == [
            ("title", {"maxLength": 100}, None, None),
            ("code", {"minLength": 2}, None, None),
            ("both", {"minLength": 2, "maxLength": 4}, None, None),
            ("later", {"maxLength": 8}, None, None),
            ("tags", None, None, None),
            ("open", None, None, None),
        ]

    @pytest.mark.parametrize(
        ("arguments", "name", "expected"),
        [
            pytest.param(
                {"title": "x" * 101},
                "title",
                [("Ensure this value has at most 100 characters (it has 101).", "max_length")],
                id="too-long",
            ),
            pytest.param(
                {"title": "", "code": "a"},
                "code",
                [("Ensure this value has at least 2 characters (it has 1).", "min_length")],
                id="too-short",
            ),
            pytest.param(
                {"title": "", "both": "abcde"},
                "both",
                [("Ensure this value has at most 4 characters (it has 5).", "max_length")],
                id="grouped",
            ),
            pytest.param(
                {"title": "", "later": "x" * 9},
                "later",
                [("Ensure this value has at most 8 characters (it has 9).", "max_length")],
                id="the-last-stated",
            ),
        ],
    )
    def test_each_stated_length_is_enforced_in_django_s_words(
        self, arguments: dict[str, Any], name: str, expected: list[tuple[str, str]]
    ) -> None:
        assert coded(_refusal(_Lengths, arguments)) == {name: expected}

    def test_an_element_s_length_is_enforced_under_its_index(self) -> None:
        refused = coded(_refusal(_Lengths, {"title": "", "tags": ["ok", "long"]}))
        assert refused == {
            "tags": {1: [("Ensure this value has at most 3 characters (it has 4).", "max_length")]}
        }

    def test_a_string_within_its_lengths_is_taken(self) -> None:
        arguments = {"title": "x" * 100, "code": "ab", "both": "abcd", "later": "x" * 8}
        assert DataclassValidator(_Lengths).validate(arguments, CONTEXT)["title"] == "x" * 100

    @pytest.mark.parametrize(
        ("annotation", "message"),
        [
            pytest.param(Annotated[int, MaxLen(3)], "on a plain str only", id="not-a-str"),
            pytest.param(Annotated[list[str], MaxLen(3)], "on a plain str only", id="a-list"),
            pytest.param(Annotated[str, MaxLen(-1)], "got -1", id="negative"),
            pytest.param(Annotated[str, MaxLen(True)], "got True", id="a-bool"),
            pytest.param(Annotated[str, Len(5, 2)], "minimum length of 5 past", id="crossed"),
            pytest.param(
                Annotated[str, StringConstraints(strip_whitespace=True, max_length=3)],
                "also states [_PydanticGeneralMetadata(strip_whitespace=True)]",
                id="a-group-stating-more-than-a-length",
            ),
            pytest.param(Annotated[_Text, MaxLen(3)], "_Text", id="a-str-subclass"),
        ],
    )
    def test_a_length_that_takes_no_string_is_refused(self, annotation: Any, message: str) -> None:
        refused = dataclass(type("_Bad", (), {"__annotations__": {"field": annotation}}))
        with pytest.raises(ImproperlyConfigured, match=re.escape(message)) as caught:
            DataclassValidator(refused).parameters()
        assert "_Bad.field" in str(caught.value)

    def test_a_fixed_length_takes_a_string_of_exactly_that_length(self) -> None:
        @dataclass
        class _Code:
            code: Annotated[str, Len(2, 2)]

        assert DataclassValidator(_Code).parameters().get("code").json_schema_extra == {
            "minLength": 2,
            "maxLength": 2,
        }
        assert DataclassValidator(_Code).validate({"code": "ab"}, CONTEXT) == {"code": "ab"}

    def test_a_group_of_lengths_alone_is_read(self) -> None:
        @dataclass
        class _Grouped:
            code: Annotated[str, StringConstraints(min_length=1, max_length=3)]

        stated = DataclassValidator(_Grouped).parameters().get("code").json_schema_extra
        assert stated == {"minLength": 1, "maxLength": 3}

    @pytest.mark.parametrize(
        ("annotation", "default", "bound"),
        [
            pytest.param(Annotated[str, MaxLen(3)], "abcdef", "a maximum length of 3", id="long"),
            pytest.param(Annotated[str, MinLen(2)], "", "a minimum length of 2", id="short"),
        ],
    )
    def test_a_default_outside_its_own_lengths_is_refused(
        self, annotation: Any, default: str, bound: str
    ) -> None:
        refused = dataclass(
            type("_Bad", (), {"__annotations__": {"field": annotation}, "field": default})
        )
        with pytest.raises(ImproperlyConfigured, match=re.escape(f"is outside {bound}")):
            DataclassValidator(refused).parameters()

    def test_a_default_at_exactly_its_lengths_is_taken(self) -> None:
        @dataclass
        class _Edge:
            longest: Annotated[str, MaxLen(3)] = "abc"
            shortest: Annotated[str, MinLen(2)] = "ab"

        assert DataclassValidator(_Edge).validate({}, CONTEXT) == {
            "longest": "abc",
            "shortest": "ab",
        }

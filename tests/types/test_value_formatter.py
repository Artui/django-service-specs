from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.dispatch.paginate_output import paginate_output
from django_service_specs.dispatch.present_for_audience import present_for_audience
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.output.output import Output, OutputField
from django_service_specs.output.presenter import Presenter
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.value_formatter import ValueFormatter
from tests.dispatch.utils import OPEN, make_user, notes_of
from tests.dispatch_app.models import Note

MONEY = ValueFormatter(
    lambda amount: f"EUR {amount}", produces="string", schema={"examples": ["EUR 1240.00"]}
)


class StampedNotes(Presenter):
    """A note's title served as a timestamp, which is where a row's stored text
    meets the formatter."""

    def output(self) -> Output:
        return Output(
            (
                OutputField(
                    "stamp",
                    "string",
                    format="date-time",
                    marking=FieldMarking.formatted(ValueFormatter.timestamp()),
                ),
            )
        )

    def present(self, value: Any) -> Any:
        return {"stamp": value.title}


def refuse(value: Any) -> Any:
    raise AssertionError(f"rendered {value!r}")


class TestDeclaration:
    def test_the_schema_is_the_declared_type_with_the_fragment_merged_over_it(self) -> None:
        assert MONEY.json_schema() == {"examples": ["EUR 1240.00"], "type": "string"}

    def test_no_fragment_is_the_type_alone(self) -> None:
        assert ValueFormatter(str, produces="integer").json_schema() == {"type": "integer"}

    @pytest.mark.parametrize("produces", ["object", "array", "null", "str"])
    def test_a_formatter_produces_a_json_scalar(self, produces: Any) -> None:
        with pytest.raises(ImproperlyConfigured, match=rf"produces={produces!r}\) is not a JSON"):
            ValueFormatter(str, produces=produces)

    def test_the_produced_type_is_checked_first(self) -> None:
        """djangorestframework-services' order."""
        with pytest.raises(ImproperlyConfigured, match="is not a JSON type") as raised:
            ValueFormatter(str, produces="object", schema={"type": "integer"})  # type: ignore[arg-type]
        assert "may not set" not in str(raised.value)

    def test_the_fragment_may_not_name_the_type(self) -> None:
        """``produces`` declares it, so a formatter cannot contradict its own advertisement."""
        with pytest.raises(ImproperlyConfigured, match=r"Set produces='integer' instead\.$"):
            ValueFormatter(str, produces="string", schema={"type": "integer"})

    def test_a_formatter_is_frozen(self) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            MONEY.produces = "number"  # type: ignore[misc]


class TestApply:
    def test_a_value_is_rendered(self) -> None:
        assert MONEY.apply("9.99") == "EUR 9.99"

    def test_a_null_is_never_rendered(self) -> None:
        """A null is the absence of the value formatted."""
        assert ValueFormatter(refuse, produces="string").apply(None) is None


class TestTimestamp:
    def test_an_aware_string_is_rendered_in_the_active_zone(self) -> None:
        with timezone.override("Europe/Paris"):
            assert ValueFormatter.timestamp().apply("2026-01-31T13:05:09Z") == "31 Jan 2026 14:05"

    def test_an_aware_datetime_is_rendered_as_its_string_is(self) -> None:
        moment = datetime(2026, 1, 31, 13, 5, 9, tzinfo=dt_timezone.utc)

        with timezone.override("Asia/Tokyo"):
            assert ValueFormatter.timestamp().apply(moment) == "31 Jan 2026 22:05"

    def test_a_naive_date_time_is_formatted_as_it_is(self) -> None:
        """A project with ``USE_TZ = False`` has naive date-times that are already local."""
        with timezone.override("Asia/Tokyo"):
            assert ValueFormatter.timestamp().apply("2026-01-31T14:05:09") == "31 Jan 2026 14:05"

    def test_a_bare_date_is_read_as_midnight(self) -> None:
        assert ValueFormatter.timestamp().apply("2026-01-31") == "31 Jan 2026 00:00"

    def test_a_date_takes_a_format_without_a_time(self) -> None:
        assert ValueFormatter.timestamp("%d %B %Y").apply("2026-01-31") == "31 January 2026"

    @pytest.mark.parametrize("value", ["soon", 3, ["2026-01-31"]], ids=["text", "number", "list"])
    def test_anything_that_is_not_a_date_time_passes_through(self, value: Any) -> None:
        assert ValueFormatter.timestamp().apply(value) == value

    @pytest.mark.parametrize(
        "value",
        ["2026-02-30T10:00:00", "2026-13-01T10:00:00", "2026-01-31T25:00:00", "2026-02-30T10:00Z"],
        ids=["february-30th", "month-13", "hour-25", "february-30th-zoned"],
    )
    def test_a_date_time_string_naming_no_real_moment_is_reported_as_stored(
        self, value: str
    ) -> None:
        """Django's parser accepts the shape and then refuses the day with a ``ValueError``."""
        assert ValueFormatter.timestamp().apply(value) == value

    @pytest.mark.django_db
    def test_one_bad_row_does_not_fail_its_page(self) -> None:
        """Paging is what turned one row's bad data into a failed page."""
        ada = make_user("ada")
        stored = ["2026-01-31T14:05:09", "2026-02-30T10:00:00", "2026-03-01T08:00:00"]
        Note.objects.bulk_create([Note(owner=ada, title=title) for title in stored])
        spec = SelectorSpec(
            kind=SelectorKind.LIST, selector=notes_of, permissions=OPEN, presenter=StampedNotes()
        )

        result = dispatch(spec, principal=ada, arguments={})
        page = paginate_output(result.value, page=1, limit=3)
        rendered = present_for_audience(spec, dataclasses.replace(result, value=page.items))

        assert [row["stamp"] for row in page.envelope(rendered)["items"]] == [
            "31 Jan 2026 14:05",
            "2026-02-30T10:00:00",
            "01 Mar 2026 08:00",
        ]

    def test_the_example_is_rendered_from_the_format_in_use(self) -> None:
        """A day past the twelfth and an hour past noon."""
        assert ValueFormatter.timestamp().schema == {"examples": ["31 Jan 2026 14:05"]}
        assert ValueFormatter.timestamp("%m/%d %I%p").schema == {"examples": ["01/31 02PM"]}

    def test_a_timestamp_is_a_string(self) -> None:
        assert ValueFormatter.timestamp().json_schema() == {
            "examples": ["31 Jan 2026 14:05"],
            "type": "string",
        }


class TestDuration:
    @pytest.mark.parametrize(
        ("value", "rendered"),
        [
            (timedelta(hours=1, minutes=30), "1h 30m"),
            (timedelta(days=2, seconds=5), "2d 5s"),
            (timedelta(days=1, hours=2, minutes=3, seconds=4), "1d 2h 3m 4s"),
            (timedelta(0), "0s"),
            (timedelta(seconds=1.5), "1.5s"),
            (timedelta(microseconds=250), "0.00025s"),
            (timedelta(hours=1, milliseconds=500), "1h 0.5s"),
            (timedelta(hours=-1, minutes=-30), "-1h 30m"),
            (timedelta(days=400), "400d"),
        ],
        ids=str,
    )
    def test_a_timedelta_is_rendered_by_unit(self, value: timedelta, rendered: str) -> None:
        assert ValueFormatter.duration().apply(value) == rendered

    @pytest.mark.parametrize(
        ("value", "rendered"),
        [
            ("PT1H30M", "1h 30m"),
            ("-P1DT2H", "-1d 2h"),
            ("P400D", "400d"),
            ("1 01:00:00", "1d 1h"),
            ("P1Y35D", "400d"),
            ("P2W1D", "15d"),
        ],
    )
    def test_a_duration_string_is_rendered_as_its_timedelta_is(
        self, value: str, rendered: str
    ) -> None:
        """What a presenter returned: the ISO spelling, or Django's own."""
        assert ValueFormatter.duration().apply(value) == rendered

    @pytest.mark.parametrize(
        "value",
        ["soon", 90, 1.5, ["PT1H"], "P1000000000D", "P1M"],
        ids=["text", "integer", "float", "list", "past-timedelta-range", "months"],
    )
    def test_anything_that_is_not_a_duration_passes_through(self, value: Any) -> None:
        assert ValueFormatter.duration().apply(value) == value

    def test_a_null_is_never_rendered(self) -> None:
        assert ValueFormatter.duration().apply(None) is None

    def test_the_example_is_rendered_from_its_own_output(self) -> None:
        formatter = ValueFormatter.duration()
        assert formatter.schema == {"examples": [formatter.apply(timedelta(hours=1, minutes=30))]}

    def test_a_duration_is_a_string_with_no_format(self) -> None:
        """The rendering is for a reader, not ISO 8601, so it names no format."""
        assert ValueFormatter.duration().json_schema() == {
            "examples": ["1h 30m"],
            "type": "string",
        }


class TestKind:
    def test_a_timestamp_is_a_moment(self) -> None:
        assert ValueFormatter.timestamp().kind == "moment"
        assert ValueFormatter.timestamp("%d %b %Y").kind == "moment"

    def test_a_duration_is_a_duration(self) -> None:
        assert ValueFormatter.duration().kind == "duration"

    def test_a_host_formatter_names_any_kind(self) -> None:
        assert ValueFormatter(str, produces="string", kind="amount").kind == "amount"

    def test_a_formatter_declares_no_kind_by_default(self) -> None:
        assert MONEY.kind is None
        assert ValueFormatter(str, "string", None).kind is None

    def test_the_kind_never_reaches_the_schema(self) -> None:
        formatter = ValueFormatter(str, produces="string", schema={"examples": ["x"]}, kind="k")
        assert formatter.json_schema() == {"examples": ["x"], "type": "string"}

    def test_the_kind_is_part_of_equality(self) -> None:
        assert ValueFormatter(str, "string", kind="a") != ValueFormatter(str, "string", kind="b")
        assert ValueFormatter(str, "string", kind="a") == ValueFormatter(str, "string", kind="a")


class TestRawOnRequest:
    def test_no_formatter_opts_in_by_default(self) -> None:
        formatters = [
            ValueFormatter(str, "string"),
            ValueFormatter.timestamp(),
            ValueFormatter.duration(),
        ]

        assert [formatter.raw_on_request for formatter in formatters] == [False, False, False]

    def test_each_constructor_opts_in_by_keyword(self) -> None:
        formatters = [
            ValueFormatter(str, "string", raw_on_request=True),
            ValueFormatter.timestamp(raw_on_request=True),
            ValueFormatter.duration(raw_on_request=True),
        ]

        assert [formatter.raw_on_request for formatter in formatters] == [True, True, True]

    def test_the_constructors_take_it_by_keyword_alone(self) -> None:
        with pytest.raises(TypeError):
            ValueFormatter.timestamp("%d", True)  # ty: ignore[too-many-positional-arguments]
        with pytest.raises(TypeError):
            ValueFormatter.duration(True)  # ty: ignore[too-many-positional-arguments]

    def test_it_is_the_last_field(self) -> None:
        assert [field.name for field in dataclasses.fields(ValueFormatter)][-1] == "raw_on_request"

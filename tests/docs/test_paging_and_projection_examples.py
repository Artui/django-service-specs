from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured

from django_service_specs import (
    DispatchResult,
    FieldAudience,
    FieldMarking,
    InvalidArguments,
    PresentationContext,
    audience_projection_for_spec,
    dispatch,
    present,
    present_for_audience,
    spec_input_schema,
    spec_output_schema,
)
from docs.examples import paging_and_projection
from tests.adapter_app.models import Author, Book, Status
from tests.output.raw_values import admits

ROOT = Path(__file__).resolve().parents[2]


def json_blocks() -> list[Any]:
    page = (ROOT / "docs" / "paging-and-projection.md").read_text()
    return [json.loads(block) for block in re.findall(r"```json\n(.*?)```", page, re.DOTALL)]


SCHEMA, RAW_ROW, RAW_ARGUMENT, RAW_PRICE, ROLES, PAGE, WITH_AUTHORS, OVER_HTTP = json_blocks()


@pytest.fixture
def ada() -> Any:
    return get_user_model().objects.create_user(username="ada")


@pytest.fixture
def books() -> list[Book]:
    le_guin = Author.objects.create(name="Ursula K. Le Guin")
    return [
        Book.objects.create(
            author=le_guin,
            title=title,
            price=Decimal("9.99"),
            status=status,
            published_on=published_on,
        )
        for title, status, published_on in [
            ("The Dispossessed", Status.PUBLISHED, date(1974, 5, 1)),
            ("The Lathe of Heaven", Status.DRAFT, None),
            ("A Wizard of Earthsea", Status.PUBLISHED, date(1968, 11, 1)),
        ]
    ]


def as_stored(payload: dict[str, Any], book: Book) -> dict[str, Any]:
    """A block's row with the identifiers this database assigned."""
    stored = {**payload, "id": book.pk}
    if "author_id" in payload:
        stored["author_id"] = book.author_id
    return stored


def test_the_schema_is_the_one_the_page_shows() -> None:
    assert paging_and_projection.output_schema == SCHEMA


def test_the_roles_are_the_ones_the_page_shows() -> None:
    assert paging_and_projection.roles == ROLES


@pytest.mark.django_db
class TestServingAPage:
    def test_page_two_is_the_one_the_page_shows(self, ada: Any, books: list[Book]) -> None:
        served = paging_and_projection.list_books_tool(ada, page=2, limit=2)

        assert served == {**PAGE, "items": [as_stored(PAGE["items"][0], books[2])]}

    def test_only_the_count_and_the_page_are_read(
        self, ada: Any, books: list[Book], django_assert_num_queries: Any
    ) -> None:
        with django_assert_num_queries(2) as captured:
            paging_and_projection.list_books_tool(ada, page=2, limit=2)

        count, rows = (query["sql"] for query in captured.captured_queries)
        assert "COUNT(" in count
        assert "LIMIT 2 OFFSET 2" in rows

    def test_a_clamped_request_is_told_what_it_was_served(
        self, ada: Any, books: list[Book]
    ) -> None:
        served = paging_and_projection.list_books_tool(ada, page=10, limit=500)

        assert (served["page"], served["totalPages"], served["hasNext"]) == (1, 1, False)
        assert len(served["items"]) == 3

    def test_the_ceiling_is_the_mounts(self, ada: Any, books: list[Book]) -> None:
        more = paging_and_projection.MAX_PAGE_SIZE + 1 - len(books)
        Book.objects.bulk_create(
            Book(author=books[0].author, title=f"b{n}", price=Decimal(1)) for n in range(more)
        )

        served = paging_and_projection.list_books_tool(ada, limit=500)

        assert (len(served["items"]), served["totalPages"]) == (50, 2)

    def test_every_served_row_meets_the_advertised_item(self, ada: Any, books: list[Book]) -> None:
        item = SCHEMA["properties"]["items"]["items"]
        values = {entry["const"] for entry in item["properties"]["status"]["oneOf"]}
        json_type = {str: "string", type(None): "null"}

        served = paging_and_projection.list_books_tool(ada)

        for row in served["items"]:
            assert set(row) == set(item["properties"]) == set(item["required"])
            assert row["status"] in values
            assert json_type[type(row["price"])] == item["properties"]["price"]["type"]
            assert (
                json_type[type(row["published_on"])] in item["properties"]["published_on"]["type"]
            )
        # The draft has no publication date, and its null was served as one.
        assert [row["published_on"] for row in served["items"]] == [
            "01 May 1974",
            None,
            "01 November 1968",
        ]

    def test_each_formatted_example_is_the_shape_its_rows_are_served_in(
        self, ada: Any, books: list[Book]
    ) -> None:
        """The page says each example shows what the field looks like."""
        properties = SCHEMA["properties"]["items"]["items"]["properties"]

        served = paging_and_projection.list_books_tool(ada)["items"][0]

        assert properties["price"]["examples"] == [served["price"]]
        for value in (*properties["published_on"]["examples"], served["published_on"]):
            datetime.strptime(value, "%d %B %Y")


@pytest.mark.django_db
class TestTwoMounts:
    def test_the_override_keeps_the_author_as_a_handle(self, ada: Any, books: list[Book]) -> None:
        first = paging_and_projection.books_with_authors_tool(ada)[0]

        assert first == as_stored(WITH_AUTHORS, books[0])

    def test_the_override_is_this_mounts_alone(self) -> None:
        assert paging_and_projection.projection.audience("author_id") is FieldAudience.HIDDEN

    def test_an_override_leaving_two_labels_is_refused_in_the_mounts_name(self) -> None:
        with pytest.raises(ImproperlyConfigured, match=r"^Tool 'by_id': overrides leave"):
            audience_projection_for_spec(
                paging_and_projection.list_books_spec,
                overrides={"id": FieldMarking.label()},
                name="Tool 'by_id'",
            )

    def test_a_caller_naming_no_audience_is_served_every_field(
        self, ada: Any, books: list[Book]
    ) -> None:
        first = paging_and_projection.books_over_http(ada)[0]

        assert first == as_stored(OVER_HTTP, books[0])


@pytest.mark.django_db
class TestShapes:
    def test_a_shape_is_an_argument_in_the_input_schema(self) -> None:
        assert spec_input_schema(paging_and_projection.pick_books_spec) == {
            "type": "object",
            "properties": {
                "fields": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["title", "price"]},
                    "maxItems": 1000,
                    "uniqueItems": True,
                }
            },
            "additionalProperties": False,
        }

    def test_a_shape_is_checked_and_never_reaches_the_selector(
        self, ada: Any, books: list[Book]
    ) -> None:
        spec = paging_and_projection.pick_books_spec
        # The selector declares no ``fields``: handed one, it would raise.
        result = dispatch(spec, principal=ada, arguments={"fields": ["title"]})
        assert len(result.value) == 3
        with pytest.raises(InvalidArguments) as refused:
            dispatch(spec, principal=ada, arguments={"fields": ["author"]})
        assert refused.value.detail == {
            "fields": {0: ["Select a valid choice. author is not one of the available choices."]}
        }

    def test_the_presenter_renders_the_fields_the_call_chose(
        self, ada: Any, books: list[Book]
    ) -> None:
        spec = paging_and_projection.pick_books_spec
        rows = list(paging_and_projection.catalogue(user=ada))
        chosen = PresentationContext(ada, shapes=MappingProxyType({"fields": ["price"]}))

        shaped = present(spec, DispatchResult("list", rows, context=chosen))
        whole = present(spec, DispatchResult("list", rows, context=PresentationContext(ada)))

        assert shaped[0] == {"id": books[0].pk, "price": "9.99"}
        assert whole[0] == {"id": books[0].pk, "title": "The Dispossessed", "price": "9.99"}

    def test_a_shaped_list_requires_no_field_of_a_row(self) -> None:
        # ``id`` is in every row this presenter renders, and still not promised.
        schema = spec_output_schema(paging_and_projection.pick_books_spec)
        assert schema is not None
        assert "required" not in schema["items"]
        assert set(schema["items"]["properties"]) == {"id", "title", "price"}

    def test_dispatch_hands_the_presenter_the_shapes_the_caller_sent(
        self, ada: Any, books: list[Book]
    ) -> None:
        spec = paging_and_projection.pick_books_spec

        chosen = present(spec, dispatch(spec, principal=ada, arguments={"fields": ["price"]}))
        whole = present(spec, dispatch(spec, principal=ada, arguments={}))

        assert chosen[0] == {"id": books[0].pk, "price": "9.99"}
        assert whole[0] == {"id": books[0].pk, "title": "The Dispossessed", "price": "9.99"}

    @pytest.mark.parametrize(
        ("arguments", "joined"),
        [
            ({"fields": ["author"]}, {"author": {}}),
            ({"fields": ["title"]}, False),
            ({}, {"author": {}}),
        ],
        ids=["author-chosen", "author-left-out", "nothing-chosen"],
    )
    def test_the_selector_joins_what_the_chosen_fields_need_and_each_page_is_one_query(
        self,
        ada: Any,
        books: list[Book],
        arguments: dict[str, Any],
        joined: Any,
        django_assert_num_queries: Any,
    ) -> None:
        """The ``shapes`` seed hands the selector what the presenter renders."""
        spec = paging_and_projection.pick_books_and_authors_spec
        result = dispatch(spec, principal=ada, arguments=arguments)
        assert result.value.query.select_related == joined
        with django_assert_num_queries(1):
            rows = present(spec, result)
        assert len(rows) == len(books)
        assert set(rows[0]) == {"id", *arguments.get("fields", ["title", "price", "author"])}


@pytest.mark.django_db
class TestRawValues:
    """The page's account of a call asking for values without their formatting."""

    def test_a_raw_call_is_the_one_the_page_shows(self, ada: Any, books: list[Book]) -> None:
        served = paging_and_projection.list_sales_tool(ada, {"raw_values": True})

        assert served[0] == RAW_ROW

    @pytest.mark.parametrize("sent", [{}, {"raw_values": None}, {"raw_values": False}])
    def test_any_other_call_is_formatted(
        self, ada: Any, books: list[Book], sent: dict[str, Any]
    ) -> None:
        served = paging_and_projection.list_sales_tool(ada, sent)

        assert served[0] == {
            "title": "The Dispossessed",
            "price": "$9.99",
            "published_on": "01 May 1974",
            "status": "p.",
            "author": "Ursula K. Le Guin",
        }

    def test_one_is_refused_before_the_spec_runs(
        self, ada: Any, django_assert_num_queries: Any
    ) -> None:
        with django_assert_num_queries(0), pytest.raises(InvalidArguments) as refused:
            paging_and_projection.list_sales_tool(ada, {"raw_values": 1})

        assert refused.value.detail == {"raw_values": ["Expected a boolean."]}

    def test_with_nothing_marked_below_it_the_whole_object_is_sent(
        self, ada: Any, books: list[Book]
    ) -> None:
        spec = paging_and_projection.sales_spec
        unmarked = replace(paging_and_projection.sales_projection, nested={})
        result = dispatch(spec, principal=ada, arguments={})

        rows = present_for_audience(spec, result, projection=unmarked.raw())

        assert rows[0]["author"] == {"id": books[0].author_id, "name": "Ursula K. Le Guin"}

    def test_the_schemas_are_the_ones_the_page_shows(self) -> None:
        schema = paging_and_projection.sales_schema

        assert paging_and_projection.raw_values_argument == RAW_ARGUMENT
        assert schema is not None
        assert schema["items"]["properties"]["price"] == RAW_PRICE

    def test_one_schema_admits_both_calls(self, ada: Any, books: list[Book]) -> None:
        schema = paging_and_projection.sales_schema
        assert schema is not None

        for sent in ({}, {"raw_values": True}):
            served = paging_and_projection.list_sales_tool(ada, sent)
            assert len(served) == 3
            assert admits(schema, served)

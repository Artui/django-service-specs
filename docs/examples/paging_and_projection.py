from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from django.db.models import QuerySet

from django_service_specs import (
    DataclassPresenter,
    FieldMarking,
    Output,
    OutputField,
    Parameter,
    Parameters,
    PresentationContext,
    Presenter,
    SelectorKind,
    SelectorSpec,
    ValueFormatter,
    audience_projection_for_spec,
    dispatch,
    output_field_roles,
    paginate_output,
    present,
    present_for_audience,
    raw_values_schema,
    spec_output_schema,
    split_raw_values,
)
from docs.examples.declaring import IsSignedIn
from tests.adapter_app.models import Book, Status

# --8<-- [start:declare]
euros = ValueFormatter(
    lambda amount: f"EUR {amount}",
    produces="string",
    schema={"examples": ["EUR 9.99"]},
)


@dataclass
class BookRow:
    id: Annotated[int, FieldMarking.handle()]
    title: Annotated[str, FieldMarking.label()]
    status: Status
    price: Annotated[Decimal, FieldMarking.formatted(euros)]
    published_on: Annotated[date | None, FieldMarking.timestamp("%d %B %Y")]
    author_id: Annotated[int, FieldMarking.hidden()]


def catalogue(*, user: Any) -> QuerySet[Book]:
    return Book.objects.order_by("pk")


list_books_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=catalogue,
    permissions=[IsSignedIn()],
    presenter=DataclassPresenter(BookRow),
)
# --8<-- [end:declare]


# --8<-- [start:register]
# The transport's own wording and bound, not the spec's.
HANDLE_DESCRIPTION = "An identifier to pass to other tools. Never read it out."
MAX_PAGE_SIZE = 50

# Built once, where the transport registers the spec: the projection a payload
# is shaped by and the schema it is advertised under, from one declaration.
projection = audience_projection_for_spec(list_books_spec, name="Tool 'list_books'")
output_schema = spec_output_schema(
    list_books_spec,
    paginate=True,
    projection=projection,
    handle_description=HANDLE_DESCRIPTION,
)
# --8<-- [end:register]


# --8<-- [start:call]
def list_books_tool(
    user: Any, *, page: int | None = None, limit: int | None = None, **arguments: Any
) -> dict[str, Any]:
    result = dispatch(list_books_spec, principal=user, arguments=arguments)
    shaped = paginate_output(result.value, page=page, limit=limit, max_page_size=MAX_PAGE_SIZE)
    rows = present_for_audience(
        list_books_spec, replace(result, value=shaped.items), projection=projection
    )
    return shaped.envelope(rows)


# --8<-- [end:call]


# --8<-- [start:override]
# A second mount whose callers do need the author, as a handle to pass on.
with_authors = audience_projection_for_spec(
    list_books_spec,
    overrides={"author_id": FieldMarking.handle()},
    name="Tool 'books_with_authors'",
)


def books_with_authors_tool(user: Any) -> Any:
    result = dispatch(list_books_spec, principal=user, arguments={})
    return present_for_audience(list_books_spec, result, projection=with_authors)


# --8<-- [end:override]


# --8<-- [start:unprojected]
def books_over_http(user: Any) -> Any:
    return present(list_books_spec, dispatch(list_books_spec, principal=user, arguments={}))


# --8<-- [end:unprojected]


# --8<-- [start:shapes]
class ChosenFields(Presenter):
    """Each book with its handle and the fields the caller chose, or every field."""

    def output(self) -> Output:
        return Output(
            (
                OutputField("id", "integer"),
                # Left out of a row whose caller did not choose them.
                OutputField("title", "string", always_present=False),
                OutputField("price", "string", always_present=False),
            )
        )

    def present(self, value: Book) -> dict[str, Any]:
        return {"id": value.pk, "title": value.title, "price": str(value.price)}

    def presented(self, value: Book, context: PresentationContext | None) -> dict[str, Any]:
        row = self.present(value)
        chosen = context.shapes.get("fields") if context is not None else None
        if chosen is None:  # not sent: every field
            return row
        return {name: row[name] for name in ("id", *chosen)}


pick_books_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=catalogue,  # never handed "fields"
    permissions=[IsSignedIn()],
    presenter=ChosenFields(),
    shapes=Parameters.of(
        Parameter(
            "fields",
            "array",
            items="string",
            choices=["title", "price"],
            required=False,
            json_schema_extra={"uniqueItems": True},
        )
    ),
)
# --8<-- [end:shapes]


# --8<-- [start:shapes_seed]
class ChosenFieldsAndAuthor(Presenter):
    """Each book with its handle and the fields the caller chose, its author among them."""

    def output(self) -> Output:
        return Output(
            (
                OutputField("id", "integer"),
                OutputField("title", "string", always_present=False),
                OutputField("price", "string", always_present=False),
                OutputField("author", "string", always_present=False),
            )
        )

    def present(self, value: Book) -> dict[str, Any]:
        return self.presented(value, None)

    def presented(self, value: Book, context: PresentationContext | None) -> dict[str, Any]:
        chosen = context.shapes.get("fields") if context is not None else None
        fields = {
            "title": lambda: value.title,
            "price": lambda: str(value.price),
            # Read only when chosen: the author is a row of its own.
            "author": lambda: value.author.name,
        }
        names = fields if chosen is None else chosen
        return {"id": value.pk, **{name: fields[name]() for name in names}}


def catalogue_for(*, user: Any, shapes: Mapping[str, Any]) -> QuerySet[Book]:
    books = Book.objects.order_by("pk")
    if "author" in shapes.get("fields", ["author"]):
        books = books.select_related("author")
    return books


pick_books_and_authors_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=catalogue_for,  # handed the "shapes" seed, never "fields"
    permissions=[IsSignedIn()],
    presenter=ChosenFieldsAndAuthor(),
    shapes=Parameters.of(
        Parameter(
            "fields",
            "array",
            items="string",
            choices=["title", "price", "author"],
            required=False,
            json_schema_extra={"uniqueItems": True},
        )
    ),
)
# --8<-- [end:shapes_seed]


# --8<-- [start:roles]
class InvoiceRow(Presenter):
    def output(self) -> Output:
        return Output(
            (
                OutputField("id", "integer", marking=FieldMarking.handle()),
                OutputField("number", "string", marking=FieldMarking.label()),
                OutputField("due_at", "string", format="date-time"),
            )
        )

    def present(self, value: Book) -> dict[str, Any]:
        return {"id": value.pk, "number": value.title, "due_at": None}


invoices = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=catalogue,
    permissions=[IsSignedIn()],
    presenter=InvoiceRow(),
)

roles = output_field_roles(invoices)
# --8<-- [end:roles]


# --8<-- [start:raw_declare]
dollars = ValueFormatter(
    lambda amount: f"${Decimal(amount):,.2f}",
    produces="string",
    schema={"description": "US dollars."},
    raw_on_request=True,
)
byline = ValueFormatter(lambda author: author["name"], produces="string", raw_on_request=True)
initial = ValueFormatter(lambda name: f"{name[0]}.", produces="string")


@dataclass
class AuthorRow:
    id: Annotated[int, FieldMarking.hidden()]
    name: str


@dataclass
class SaleRow:
    title: Annotated[str, FieldMarking.label()]
    price: Annotated[Decimal, FieldMarking.formatted(dollars)]
    published_on: Annotated[date | None, FieldMarking.timestamp("%d %B %Y", raw_on_request=True)]
    status: Annotated[Status, FieldMarking.formatted(initial)]
    author: Annotated[AuthorRow, FieldMarking.formatted(byline)]


sales_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=catalogue,
    permissions=[IsSignedIn()],
    presenter=DataclassPresenter(SaleRow),
)
# --8<-- [end:raw_declare]


# --8<-- [start:raw_call]
sales_projection = audience_projection_for_spec(sales_spec, name="Tool 'list_sales'")
sales_schema = spec_output_schema(sales_spec, projection=sales_projection, raw_values=True)
raw_values_argument = raw_values_schema(sales_projection)


def list_sales_tool(user: Any, arguments: Mapping[str, Any]) -> Any:
    arguments, shown = split_raw_values(arguments, sales_projection)
    result = dispatch(sales_spec, principal=user, arguments=arguments)
    return present_for_audience(sales_spec, result, projection=shown)


# --8<-- [end:raw_call]

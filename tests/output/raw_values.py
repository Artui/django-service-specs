from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.output.output import Output, OutputField
from django_service_specs.output.presenter import Presenter
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.value_formatter import ValueFormatter
from tests.dispatch.test_audience_projection_for_spec import of
from tests.output.utils import STATUSES


def dollars() -> ValueFormatter:
    """An opted-in amount that says its unit."""
    return ValueFormatter(
        lambda amount: f"${amount}",
        "string",
        {"description": "US dollars.", "examples": ["$9.99"]},
        raw_on_request=True,
    )


def summed() -> ValueFormatter:
    """An opted-in object, read as one line of text."""
    return ValueFormatter(
        lambda total: f"${total['net']} net", "string", {"description": "Net"}, raw_on_request=True
    )


MASK = ValueFormatter(lambda iban: f"****{str(iban)[-4:]}", "string")


def invoice() -> Output:
    """Every way a formatter can be reached, or not, beside fields nothing formats."""
    amount = FieldMarking.formatted(dollars())
    masked = FieldMarking.formatted(MASK)
    hidden = FieldMarking.hidden()
    net = OutputField("net", "string", marking=amount)
    iban = OutputField("iban", "integer", marking=masked)
    token = OutputField("token", "string", marking=hidden)
    parts = Output((net, iban, token, OutputField("note", "string")))
    return Output(
        (
            OutputField("id", "integer", marking=FieldMarking.handle()),
            OutputField(
                "ref", "integer", marking=FieldMarking(FieldAudience.HANDLE, formatter=dollars())
            ),
            OutputField("number", "string", marking=FieldMarking.label("The number.")),
            OutputField("net", "string", label="Net", marking=amount),
            OutputField(
                "fee",
                "number",
                nullable=True,
                marking=FieldMarking.formatted(dollars(), "What the bank took."),
            ),
            OutputField(
                "due_at",
                "string",
                format="date-time",
                nullable=True,
                marking=FieldMarking.timestamp(raw_on_request=True),
            ),
            OutputField(
                "state",
                "string",
                choices=STATUSES,
                marking=FieldMarking.formatted(
                    ValueFormatter(lambda _: "ok", "string", raw_on_request=True)
                ),
            ),
            iban,
            token,
            OutputField("customer", "object", fields=parts, nullable=True),
            OutputField("lines", "array", items=parts),
            OutputField(
                "total",
                "object",
                fields=parts,
                nullable=True,
                marking=FieldMarking.formatted(summed()),
            ),
            OutputField("payer", "object", fields=parts, marking=masked),
            OutputField("vault", "object", fields=parts, marking=hidden),
        )
    )


_PARTS: dict[str, Any] = {"net": "9.99", "iban": 12345678, "token": "t", "note": "n"}
_PARTS_FORMATTED = {"net": "$9.99", "iban": "****5678", "note": "n"}
_PARTS_RAW = {"net": "9.99", "iban": "****5678", "note": "n"}

ROW: dict[str, Any] = {
    "id": 7,
    "ref": 8,
    "number": "INV-1",
    "net": "9.99",
    "fee": 1.5,
    "due_at": "2026-01-31T14:05:09",
    "state": "PAID",
    "iban": 12345678,
    "token": "t",
    "customer": _PARTS,
    "lines": [_PARTS],
    "total": _PARTS,
    "payer": _PARTS,
    "vault": _PARTS,
}
FORMATTED_ROW: dict[str, Any] = {
    "id": 7,
    "ref": 8,
    "number": "INV-1",
    "net": "$9.99",
    "fee": "$1.5",
    "due_at": "31 Jan 2026 14:05",
    "state": "ok",
    "iban": "****5678",
    "customer": _PARTS_FORMATTED,
    "lines": [_PARTS_FORMATTED],
    "total": "$9.99 net",
    "payer": "****'n'}",
}
RAW_ROW: dict[str, Any] = {
    **FORMATTED_ROW,
    "net": "9.99",
    "fee": 1.5,
    "due_at": "2026-01-31T14:05:09",
    "state": "PAID",
    "customer": _PARTS_RAW,
    "lines": [_PARTS_RAW],
    "total": _PARTS_RAW,
}
NULLS: dict[str, Any] = {**ROW, "fee": None, "due_at": None, "customer": None, "total": None}


def invoice_projection() -> AudienceProjection:
    return of(*invoice())


class RawInvoicePresenter(Presenter):
    """Declares ``invoice()`` and presents a mapping, without the keys ``leaving`` names."""

    def __init__(self, leaving: str | None = None) -> None:
        self.leaving = leaving

    def output(self) -> Output:
        return invoice()

    def present(self, value: Any) -> Any:
        return _without(deepcopy(value), self.leaving)


def _without(value: Any, name: str | None) -> Any:
    if isinstance(value, list):
        return [_without(item, name) for item in value]
    if isinstance(value, Mapping):
        return {key: _without(item, name) for key, item in value.items() if key != name}
    return value


_TYPES: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "object": dict,
    "array": list,
    "null": type(None),
}
_READ = {"type", "enum", "const", "anyOf", "oneOf", "properties", "required", "items"}
_UNREAD = {"title", "description", "examples", "format"}


def admits(schema: dict[str, Any], value: Any) -> bool:
    """Whether ``value`` meets ``schema``, refusing a keyword this does not read."""
    assert schema.keys() <= _READ | _UNREAD, schema.keys()
    stated = schema.get("type", [])
    types = stated if isinstance(stated, list) else [stated]
    if types and not any(_is(value, name) for name in types):
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if "const" in schema and value != schema["const"]:
        return False
    if "anyOf" in schema and not any(admits(member, value) for member in schema["anyOf"]):
        return False
    if "oneOf" in schema and sum(admits(member, value) for member in schema["oneOf"]) != 1:
        return False
    if isinstance(value, list):
        return all(admits(schema.get("items", {}), item) for item in value)
    if isinstance(value, dict):
        return all(name in value for name in schema.get("required", [])) and all(
            admits(schema.get("properties", {}).get(name, {}), item) for name, item in value.items()
        )
    return True


def _is(value: Any, name: str) -> bool:
    """JSON's types, where a boolean is no number."""
    if isinstance(value, bool):
        return name == "boolean"
    return isinstance(value, _TYPES[name])

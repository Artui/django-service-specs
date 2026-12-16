from __future__ import annotations

from typing import Any

from django_service_specs.affordances.affordances_key import AFFORDANCES_KEY
from django_service_specs.affordances.utils import affordance_schema, rendered_affordances
from django_service_specs.output.annotate_output_schema import annotate_output_schema
from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.schema.can_present_nothing import can_present_nothing
from django_service_specs.schema.output_schema import output_schema
from django_service_specs.schema.utils import allow_null
from django_service_specs.specs.kernel_spec import kernel_spec
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.specs.spec_source import SpecSource
from django_service_specs.types.selector_kind import SelectorKind


def spec_output_schema(
    spec: ServiceSpec | SelectorSpec | SpecSource,
    *,
    paginate: bool = False,
    projection: AudienceProjection | None = None,
    handle_description: str | None = None,
    include_total: bool = False,
    raw_values: bool = False,
) -> dict[str, Any] | None:
    """The JSON Schema of what [`present`][django_service_specs.dispatch.present.present] returns
    for ``spec``.

    ``None`` when ``spec.output()`` is ``None``: a spec with no presenter
    declares nothing about what it returns, and a shape invented for it would
    be a guess every client then trusts. So does a spec presenting a file
    through a
    [`FilePresenter`][django_service_specs.output.file_presenter.FilePresenter],
    which has no JSON shape to describe. A
    [`SpecSource`][django_service_specs.specs.spec_source.SpecSource] is
    described as the spec it compiles to.

    Otherwise the item's [`output_schema`][django_service_specs.schema.output_schema.output_schema],
    shaped by what dispatch returns for this kind of spec:

    - **A LIST selector spec**, or a service spec whose output selector is a
      LIST, presents every row: ``{"type": "array", "items": <item>}``.
    - **A RETRIEVE selector spec with ``allow_none``** presents ``None`` for a
      missing row, so the item's type gains ``"null"``. Without ``allow_none``
      a missing row is not-found, which a transport answers in its own terms
      and never presents, so the item stays as it is.
    - **A service spec whose output selector is a RETRIEVE** gains ``"null"``
      whatever its ``allow_none`` says: once the service has run, a re-read
      that finds nothing is ``None`` rather than not-found, because reporting
      not-found would tell the caller a committed write did not happen.
    - **A ``many`` service spec with no output selector**, or a
      ``returns_many`` one, which never has one, presents the rows its service
      returned as ``{"type": "array", "items": <item>}``, never paged, which
      gains ``"null"`` when the spec declares ``allow_none``.
    - **A service spec with no output selector** presents what the service
      returned, described by its presenter as the item, which gains
      ``"null"`` when the spec declares ``allow_none``. Undeclared, a ``None``
      is not stated and the item stays strict: whether a service may return
      one is not otherwise in its declaration.

    Where ``"null"`` is admitted is
    [`can_present_nothing`][django_service_specs.schema.can_present_nothing.can_present_nothing]'s
    answer, which a transport writing a schema of its own asks too.

    ``paginate`` describes a list served one page at a time, as
    [`paginate_output`][django_service_specs.dispatch.paginate_output.paginate_output]
    and [`OutputPage.envelope`][django_service_specs.types.output_page.OutputPage.envelope]
    shape it: ``{"items": [...], "page": n, "totalPages": n, "hasNext": b}``,
    every key required. It changes only a list's schema, since one row has no
    pages, so a transport may pass it for every spec it serves paged.
    ``include_total`` adds a fifth key, the integer ``total``, last in
    ``properties`` and ``required``, as an envelope written under the same flag
    carries it. Off by default, and nothing without ``paginate``.

    ``projection`` describes what
    [`present_for_audience`][django_service_specs.dispatch.present_for_audience.present_for_audience]
    hands back rather than what ``present`` does, through
    [`annotate_output_schema`][django_service_specs.output.annotate_output_schema.annotate_output_schema]:
    hidden fields left out, labelled choices keeping their values with each
    display as a ``title``, and a
    marking's wording as a field's ``"description"``. It lands on the
    **item**, wherever the item sits, because the array and the paging
    envelope are this function's own shapes and belong to no ``Output``. Omit
    it, as every caller naming no audience does, and the schema is the full
    declaration. ``handle_description`` is the wording for a handle whose
    marking declares none, and defaults to none: what a reader should do with
    an identifier depends on the reader, and the transport is what knows.

    ``raw_values`` is for a tool that offers the argument of that name: each
    field whose formatter declares ``raw_on_request`` is described as either
    what the formatter produces or the raw value, so the one schema holds for
    a call that asks and a call that does not, as
    [`annotate_output_schema`][django_service_specs.output.annotate_output_schema.annotate_output_schema]
    says. Off by default, and nothing without a ``projection``.

    **A spec declaring ``shapes`` promises no field of a row.** A shape
    reaches the presenter alone, and a ``fields`` selection there leaves keys
    out, which nothing in the presenter's declaration can say for every value
    a caller may send. So the item lists no ``required`` at any depth, wherever
    it sits, while the ``affordances`` object dispatch adds to each row and the
    paging envelope keep theirs. A ``oneOf`` a presenter writes inside an
    ``anyOf`` or ``allOf`` of its own is left whole, since its entries may
    differ by what they require alone, and two that match refuse the value. A
    spec declaring none is described with the ``required`` its presenter's
    ``always_present`` states.
    """
    compiled = kernel_spec(spec)
    output = compiled.output()
    if output is None:
        return None
    item: dict[str, Any] = output_schema(output)
    if projection is not None:
        item = (
            annotate_output_schema(
                item, projection, handle_description=handle_description, raw_values=raw_values
            )
            or item
        )
    if compiled.shapes:
        item = _unrequired(item)
    affordances = rendered_affordances(compiled)
    if affordances is not None:
        item = {
            **item,
            "properties": {
                **item.get("properties", {}),
                AFFORDANCES_KEY: affordance_schema(affordances),
            },
            "required": [*item.get("required", []), AFFORDANCES_KEY],
        }
    if isinstance(compiled, SelectorSpec):
        kind = compiled.kind
    elif compiled.output_selector_spec is not None:
        kind = compiled.output_selector_spec.kind
    else:
        lists = compiled.many or compiled.returns_many
        whole: dict[str, Any] = {"type": "array", "items": item} if lists else item
        return allow_null(whole) if can_present_nothing(compiled) else whole
    if kind is SelectorKind.LIST:
        array: dict[str, Any] = {"type": "array", "items": item}
        return _paged(array, include_total=include_total) if paginate else array
    return allow_null(item) if can_present_nothing(compiled) else item


def _unrequired(node: Any) -> Any:
    """``node`` with no ``required``, nor any in its properties, items, ``anyOf`` or ``allOf``."""
    if not isinstance(node, dict):
        return node
    cut = {key: value for key, value in node.items() if key != "required"}
    if "properties" in node:
        cut["properties"] = {name: _unrequired(value) for name, value in node["properties"].items()}
    if "items" in node:
        cut["items"] = _unrequired(node["items"])
    for union in ("anyOf", "allOf"):
        if union in node:
            cut[union] = [_unrequired(member) for member in node[union]]
    return cut


_TOTAL_SCHEMA: dict[str, Any] = {
    "type": "integer",
    "description": "How many items match, across every page.",
}


def _paged(array: dict[str, Any], *, include_total: bool) -> dict[str, Any]:
    """The paging envelope around ``array``, as ``OutputPage.envelope`` writes it."""
    properties: dict[str, Any] = {
        "items": array,
        "page": {"type": "integer"},
        "totalPages": {"type": "integer"},
        "hasNext": {"type": "boolean"},
    }
    required: list[str] = ["items", "page", "totalPages", "hasNext"]
    if include_total:
        properties["total"] = dict(_TOTAL_SCHEMA)
        required.append("total")
    return {"type": "object", "properties": properties, "required": required}

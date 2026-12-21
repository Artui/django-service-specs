from __future__ import annotations

import functools
import re
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured

from django_service_specs.authorization.unrestricted import Unrestricted
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind
from tests.specs.utils import Bare, Named, Titled

OPEN = (Unrestricted(),)


async def _guard() -> None:
    # Awaited, this would refuse.
    raise PermissionError("never reached")


async def _provide() -> dict[str, Any]:
    return {}


class _AsyncCall:
    """A callable object whose ``__call__`` is ``async def``, which ``callable()`` passes."""

    async def __call__(self) -> dict[str, Any]:
        return {}


def _service() -> None: ...


def _selector() -> list[Any]:
    return []


@pytest.mark.parametrize(
    ("field", "value", "named"),
    [
        ("preconditions", [_guard], r"ServiceSpec.preconditions\[0\] is _guard"),
        ("kwargs", _provide, r"ServiceSpec.kwargs is _provide"),
        ("input_data", _provide, r"ServiceSpec.input_data is _provide"),
        ("progress_reporter", _provide, r"ServiceSpec.progress_reporter is _provide"),
        ("kwargs", _AsyncCall(), r"ServiceSpec.kwargs is _AsyncCall"),
        ("kwargs", functools.partial(_provide), r"ServiceSpec.kwargs is partial"),
    ],
)
def test_a_service_spec_refuses_an_async_provider_or_precondition(
    field: str, value: Any, named: str
) -> None:
    with pytest.raises(ImproperlyConfigured, match=named + r", an async callable") as caught:
        ServiceSpec(service=_service, permissions=OPEN, **{field: value})
    assert "is called from sync code" in str(caught.value)


@pytest.mark.parametrize(
    ("field", "value", "named"),
    [
        ("preconditions", [_guard], r"SelectorSpec.preconditions\[0\] is _guard"),
        ("kwargs", _provide, r"SelectorSpec.kwargs is _provide"),
        ("progress_reporter", _provide, r"SelectorSpec.progress_reporter is _provide"),
    ],
)
def test_a_selector_spec_refuses_an_async_provider_or_precondition(
    field: str, value: Any, named: str
) -> None:
    with pytest.raises(ImproperlyConfigured, match=named + r", an async callable"):
        SelectorSpec(kind=SelectorKind.LIST, selector=_selector, permissions=OPEN, **{field: value})


async def _aservice() -> None: ...


async def _aselector() -> list[Any]:
    return []


def test_the_run_may_still_be_async() -> None:
    # The service and a selector spec's own selector are the one seat that may be ``async def``.
    assert ServiceSpec(service=_aservice, permissions=OPEN).service is _aservice
    spec = SelectorSpec(kind=SelectorKind.LIST, selector=_aselector, permissions=OPEN)
    assert spec.selector is _aselector


def test_a_sync_provider_and_precondition_are_accepted() -> None:
    spec = ServiceSpec(
        service=_service,
        permissions=OPEN,
        preconditions=[_service],
        kwargs=dict,
        validator=Bare(),
        input_data=dict,
        progress_reporter=_service,
    )
    assert spec.preconditions == (_service,)


def test_a_value_that_is_not_callable_is_refused_before_it_is_asked_whether_it_is_async() -> None:
    with pytest.raises(
        ImproperlyConfigured, match=re.escape("ServiceSpec.kwargs must be callable; got int.")
    ):
        ServiceSpec(service=_service, permissions=OPEN, kwargs=3)


async def _guard_lazily() -> Any:
    # An async generator function: ``iscoroutinefunction`` says no.
    yield


def test_an_async_generator_precondition_is_refused() -> None:
    with pytest.raises(
        ImproperlyConfigured,
        match=r"ServiceSpec.preconditions\[0\] is _guard_lazily, an async callable",
    ):
        ServiceSpec(service=_service, permissions=OPEN, preconditions=[_guard_lazily])


class _AsyncPresent(Named):
    async def present(self, value: Any) -> Any:  # A coroutine where the payload should be.
        return {"name": str(value)}


class _AsyncPresented(Named):
    async def presented(self, value: Any, context: Any) -> Any:  # What present() asks for.
        return {"name": str(value)}


class _AsyncPresentedRows(Named):
    async def presented_rows(self, values: Any, context: Any) -> Any:  # What a list asks for.
        return [{"name": str(value)} for value in values]


class TestAnAsyncPresenterIsRefused:
    """``present`` is called from sync code on both entry points and never awaited."""

    def test_on_a_service_spec(self) -> None:
        named = "ServiceSpec.presenter.present is _AsyncPresent.present, an async callable"
        with pytest.raises(ImproperlyConfigured, match=re.escape(named)):
            ServiceSpec(service=_service, presenter=_AsyncPresent())

    def test_on_a_selector_spec(self) -> None:
        named = "SelectorSpec.presenter.present is _AsyncPresent.present, an async callable"
        with pytest.raises(ImproperlyConfigured, match=re.escape(named)):
            SelectorSpec(kind=SelectorKind.LIST, selector=_selector, presenter=_AsyncPresent())

    def test_an_async_presented_is_refused_too(self) -> None:
        named = "ServiceSpec.presenter.presented is _AsyncPresented.presented, an async callable"
        with pytest.raises(ImproperlyConfigured, match=re.escape(named)):
            ServiceSpec(service=_service, presenter=_AsyncPresented())

    def test_an_async_presented_rows_is_refused_too(self) -> None:
        named = (
            "ServiceSpec.presenter.presented_rows is _AsyncPresentedRows.presented_rows, "
            "an async callable"
        )
        with pytest.raises(ImproperlyConfigured, match=re.escape(named)):
            ServiceSpec(service=_service, presenter=_AsyncPresentedRows())

    def test_a_sync_presenter_is_accepted(self) -> None:
        presenter = Named()
        assert ServiceSpec(service=_service, presenter=presenter).presenter is presenter


def _seat(where: str, name: str, *, reflected: bool = False) -> Any:
    """A spec declaring ``name`` in ``where``, built: a read or shape, on the spec or a target."""
    declared = Parameters.of(Parameter(name, "string", reflected=reflected))
    if where == "selector-read":
        return SelectorSpec(kind=SelectorKind.LIST, selector=_selector, reads=declared)
    if where == "selector-shape":
        return SelectorSpec(kind=SelectorKind.LIST, selector=_selector, shapes=declared)
    if where == "service-read":
        return ServiceSpec(service=_service, reads=declared)
    if where == "service-shape":
        return ServiceSpec(service=_service, shapes=declared)
    if where == "instance-read":
        target = SelectorSpec(kind=SelectorKind.RETRIEVE, selector=_selector, reads=declared)
        return ServiceSpec(service=_service, instance_selector_spec=target)
    target = SelectorSpec(kind=SelectorKind.LIST, selector=_selector, reads=declared)
    return ServiceSpec(service=_service, collection_selector_spec=target)


class _Field(Titled):
    """A Validator declaring the one field ``name``."""

    def __init__(self, name: str, *, reflected: bool = False) -> None:
        self.declared = Parameters.of(Parameter(name, "string", reflected=reflected))

    def parameters(self) -> Parameters:
        return self.declared


# Where the refusal says it is, label first.
_LABELS = {
    "service-read": "ServiceSpec.reads",
    "service-shape": "ServiceSpec.shapes",
    "instance-read": "ServiceSpec.instance_selector_spec.reads",
    "collection-read": "ServiceSpec.collection_selector_spec.reads",
}


class TestAParameterNamedForTheCallsOwnSeat:
    """``request`` and ``view`` are the call's on every mount."""

    @pytest.mark.parametrize("name", ["request", "view"])
    @pytest.mark.parametrize("where", list(_LABELS))
    def test_one_nobody_marked_is_refused_when_the_spec_is_built(
        self, where: str, name: str
    ) -> None:
        with pytest.raises(ImproperlyConfigured) as refused:
            _seat(where, name)
        message = str(refused.value)
        assert message.startswith(f"{_LABELS[where]} declares the parameter(s) ['{name}'], which")
        # Dispatch's own wording, so a consumer matching either refusal matches both.
        assert message.endswith("'request' and 'view' are the call's own, read off its context.")
        assert "registered pool seed" not in message
        assert "dispatch seeds itself" not in message

    @pytest.mark.parametrize("name", ["request", "view"])
    @pytest.mark.parametrize("where", ["selector-read", "selector-shape"])
    def test_a_selector_spec_s_own_builds(self, where: str, name: str) -> None:
        """Built as an output selector or for ``shape_queryset``, its parameters being no call's."""
        assert name in _seat(where, name).parameters().names()

    def test_a_reflected_shape_is_still_refused(self) -> None:
        """No call's seat fills a shape, so ``reflected`` frees a read and never a shape."""
        with pytest.raises(ImproperlyConfigured, match=r"\['request'\]") as refused:
            _seat("service-shape", "request", reflected=True)
        assert "reflected=True" not in str(refused.value)

    @pytest.mark.parametrize("where", ["service-read", "instance-read", "collection-read"])
    def test_a_reflected_read_is_the_call_s_and_builds(self, where: str) -> None:
        assert "request" in _seat(where, "request", reflected=True).parameters().names()

    def test_the_hint_to_mark_it_is_offered_for_a_read(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="reflected=True"):
            _seat("service-read", "view")

    def test_a_target_s_shape_named_request_keeps_the_nested_refusal(self) -> None:
        """A nested selector declaring shapes is refused in those words, whatever their names."""
        shapes = Parameters.of(Parameter("request", "string"))
        target = SelectorSpec(kind=SelectorKind.RETRIEVE, selector=_selector, shapes=shapes)
        with pytest.raises(ImproperlyConfigured) as refused:
            ServiceSpec(service=_service, instance_selector_spec=target)
        assert "declares shapes, which a nested selector's call never carries" in str(refused.value)
        assert "which dispatch hands" not in str(refused.value)

    @pytest.mark.parametrize("reflected", [False, True])
    @pytest.mark.parametrize("name", ["request", "view"])
    def test_a_validator_s_field_is_refused_when_the_parameters_are_assembled(
        self, name: str, reflected: bool
    ) -> None:
        """No seat fills a field, so ``reflected`` does not free one and is not advised."""
        spec = ServiceSpec(service=_service, validator=_Field(name, reflected=reflected))
        with pytest.raises(ImproperlyConfigured) as refused:
            spec.parameters()
        message = str(refused.value)
        assert message.startswith(f"ServiceSpec.validator declares the parameter(s) ['{name}']")
        assert message.endswith("'request' and 'view' are the call's own, read off its context.")
        assert "reflected=True" not in message

    @pytest.mark.parametrize("name", ["request", "view"])
    def test_a_many_spec_s_row_field_is_no_top_level_parameter(self, name: str) -> None:
        spec = ServiceSpec(service=_service, validator=_Field(name), many=True)
        assert spec.parameters().names() == {"items"}

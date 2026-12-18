from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import replace
from typing import Any, cast

import pytest
from asgiref.sync import sync_to_async
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, PermissionDenied
from django.http import Http404
from typing_extensions import TypedDict

from django_service_specs import (
    DEFAULT_POOL_SEEDS,
    ContextArguments,
    ContextRowNotFound,
    DispatchResult,
    InvalidArguments,
    NotPermitted,
    Parameter,
    Parameters,
    PermissionCheck,
    PrincipalUnavailable,
    SelectorKind,
    SelectorSpec,
    ServiceNotFound,
    ServiceSpec,
    adispatch,
    bind_arguments,
    check_call,
    check_seeds,
    dispatch,
    resolve_target,
    spec_caller_input_schema,
    spec_input_schema,
)
from tests.dispatch.utils import (
    CALLER,
    CONTEXT_ARGUMENTS,
    OPEN,
    AskedWith,
    Deactivated,
    DeclaredToACall,
    Viewing,
    a_row,
    a_view,
    building,
    raising,
    read_by_view,
)
from tests.specs.utils import Foreign

ID = Parameters.of(Parameter("id", "integer", required=True))


class Counting:
    """A ``build`` recording each ask, the thread it ran on and whether a loop ran there."""

    def __init__(self) -> None:
        self.asked: list[dict[str, Any]] = []
        self.on_a_loop: list[bool] = []

    def __call__(self, user: Any, arguments: Any, call_context: Any) -> dict[str, Any]:
        self.asked.append({"user": user, "arguments": arguments, "call_context": call_context})
        self.on_a_loop.append(asyncio._get_running_loop() is not None)
        return {"view": a_view(**arguments)}


class TestTheCallersValueReachesTheView:
    def test_a_provider_reading_the_view_gets_the_caller_s_value(self) -> None:
        spec = replace(
            read_by_view(),
            context_arguments=ContextArguments(
                parameters=Parameters.of(Parameter("id", "integer", required=True)),
                build=lambda user, arguments, call_context: {"view": a_view(**arguments)},
            ),
        )
        assert dispatch(spec, principal=CALLER, arguments={"id": 4}).value == {"row": 4}

    async def test_it_does_through_adispatch(self) -> None:
        spec = read_by_view(context_arguments=building())
        result = await adispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert result.value == {"row": 4}


def _answering(answer: Any) -> Callable[..., Any]:
    return lambda *, arguments: answer


class TestRefusals:
    @pytest.mark.parametrize("missing", ["group", "id"])
    def test_a_missing_one_is_reported_before_a_check_is_asked(self, missing: str) -> None:
        check, build = Viewing(), Counting()
        spec = read_by_view(permissions=(check,), context_arguments=building(build))
        sent = {name: value for name, value in CONTEXT_ARGUMENTS.items() if name != missing}
        with pytest.raises(InvalidArguments) as refused:
            dispatch(spec, principal=CALLER, arguments=sent)
        assert missing in str(refused.value.detail)
        assert check.asked == []
        assert build.asked == []

    @pytest.mark.parametrize("error", [NotPermitted("no"), PermissionDenied("no")])
    def test_a_denial_from_build_is_not_permitted(self, error: Exception) -> None:
        spec = read_by_view(context_arguments=building(raising(error)))
        with pytest.raises(NotPermitted):
            dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)

    @pytest.mark.parametrize("error", [Http404(), ObjectDoesNotExist()])
    async def test_a_missing_row_from_build_is_not_found(self, error: Exception) -> None:
        context = building(raising(error))
        service = ServiceSpec(service=a_row, permissions=OPEN, context_arguments=context)
        for spec in (read_by_view(context_arguments=context), service):
            assert dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS).kind == "not_found"
            answered = await adispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
            assert answered.kind == "not_found"
            with pytest.raises(ServiceNotFound):
                check_call(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        target = resolve_target(service, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert isinstance(target, DispatchResult)
        assert target.kind == "not_found"

    @pytest.mark.parametrize(
        ("answer", "why"),
        [
            (None, "returned NoneType; it returns a mapping"),
            ([("view", 1)], "returned list; it returns a mapping"),
            ({"transport": "x"}, r"returned the key\(s\) \['transport'\]"),
            ({"action": "x"}, r"returned the key\(s\) \['action'\]"),
        ],
        ids=["none", "pairs", "transport", "action"],
    )
    def test_a_bad_answer_from_build_is_misconfigured(self, answer: Any, why: str) -> None:
        spec = read_by_view(context_arguments=building(_answering(answer)))
        with pytest.raises(ImproperlyConfigured, match=why):
            dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)

    def test_an_awaitable_answer_is_refused_rather_than_awaited(self) -> None:
        async def later() -> dict[str, Any]: ...

        spec = read_by_view(context_arguments=building(lambda: later()))
        with pytest.raises(ImproperlyConfigured, match=r"answered with an awaitable \(coroutine\)"):
            dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)

    def test_a_denial_keeps_what_build_said_and_an_empty_one_the_default(self) -> None:
        for error, message in (
            (PermissionDenied("Not yours."), "Not yours."),
            (PermissionDenied(), None),
        ):
            spec = read_by_view(context_arguments=building(raising(error)))
            with pytest.raises(NotPermitted) as refused:
                dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
            assert refused.value.message == (message or NotPermitted().message)

    def test_a_deactivated_principal_never_reaches_build(self) -> None:
        build = Counting()
        spec = read_by_view(context_arguments=building(build))
        with pytest.raises(PrincipalUnavailable):
            dispatch(spec, principal=Deactivated(), arguments=CONTEXT_ARGUMENTS)
        assert build.asked == []


class TestTheCall:
    def test_checks_never_receive_one(self) -> None:
        check = Viewing()
        spec = read_by_view(permissions=(check,), context_arguments=building())
        dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert {question for question, _, _ in check.asked} >= {
            "has_permission",
            "has_object_permission",
        }
        assert all(view == CONTEXT_ARGUMENTS and sent == {} for _, view, sent in check.asked)

    @pytest.mark.django_db
    def test_a_provider_and_a_service_never_receive_one(self) -> None:
        handed: list[dict[str, Any]] = []

        def provide(**pool: Any) -> dict[str, Any]:
            handed.append(pool)
            return {}

        def run(**pool: Any) -> None:
            handed.append(pool)

        spec = ServiceSpec(
            service=run, kwargs=provide, permissions=OPEN, context_arguments=building()
        )
        dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert len(handed) == 2
        assert all({"group", "id"}.isdisjoint(pool) for pool in handed)

    async def test_build_is_asked_once_when_a_call_is_admitted_and_run(self) -> None:
        build, context = Counting(), {"transport": "t"}
        spec = read_by_view(context_arguments=building(build))
        call = {"principal": CALLER, "call_context": context}
        checked = check_call(spec, arguments=CONTEXT_ARGUMENTS, **call)
        arguments, grant = checked
        assert arguments == CONTEXT_ARGUMENTS
        carried = {"arguments": arguments, "grant": grant, "seeds": checked.seeds, **call}
        assert dispatch(spec, **carried).value == {"row": 4}
        assert (await adispatch(spec, **carried)).value == {"row": 4}
        assert len(build.asked) == 1
        assert context == {"transport": "t"}

    def test_a_carrier_for_other_context_arguments_is_refused(self) -> None:
        spec = read_by_view(context_arguments=building())
        checked = check_call(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        with pytest.raises(NotPermitted):
            dispatch(
                spec,
                principal=CALLER,
                arguments={"group": 7, "id": 5},
                grant=checked[1],
                seeds=checked.seeds,
                call_context=checked.seeds.call_context,
            )

    async def test_calls_sharing_a_context_never_see_each_other_s_scope(self) -> None:
        build, context = Counting(), {"transport": "t"}
        spec = read_by_view(context_arguments=building(build))
        for row in (4, 5):
            sent = {"principal": CALLER, "arguments": {"group": 7, "id": row}}
            assert dispatch(spec, call_context=context, **sent).value == {"row": row}
            answered = await adispatch(spec, call_context=context, **sent)
            assert answered.value == {"row": row}
        assert context == {"transport": "t"}
        assert all(dict(ask["call_context"]) == context for ask in build.asked)
        assert build.on_a_loop == [True, False, True, False]

    def test_a_list_s_scope_check_reads_the_view(self) -> None:
        check = Viewing()
        spec = read_by_view(
            kind=SelectorKind.LIST,
            selector=lambda *, row: [row],
            permissions=(check,),
            context_arguments=building(),
        )
        result = dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert result.value == [4]
        assert check.asked[-1] == ("has_scope_permission", CONTEXT_ARGUMENTS, {})

    def test_a_grant_without_the_carrier_asks_build_again(self) -> None:
        build = Counting()
        spec = read_by_view(context_arguments=building(build))
        arguments, grant = check_call(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert dispatch(spec, principal=CALLER, arguments=arguments, grant=grant).value == {
            "row": 4
        }
        assert len(build.asked) == 2

    def test_a_seed_s_resolver_reads_the_built_view(self) -> None:
        spec = read_by_view(kwargs=lambda *, group: {"row": group}, context_arguments=building())
        seeds = DEFAULT_POOL_SEEDS.extend(group=lambda *, view: view.kwargs["id"])
        spec = spec.derive(
            context_arguments=building(None, Parameter("id", "integer", required=True))
        )
        result = dispatch(spec, principal=CALLER, arguments={"id": 4}, pool_seeds=seeds)
        assert result.value == {"row": 4}

    def test_a_spec_source_is_dispatched_as_the_spec_it_compiles_to(self) -> None:
        source = Foreign(read_by_view(context_arguments=building()))
        checked = check_call(source, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        result = dispatch(
            source,
            principal=CALLER,
            arguments=checked[0],
            grant=checked[1],
            seeds=checked.seeds,
            call_context=checked.seeds.call_context,
        )
        assert result.value == {"row": 4}

    def test_a_stage_s_write_stays_in_the_call_s_own_context(self) -> None:
        seen: list[Any] = []

        def provide(*, call_context: Any) -> dict[str, Any]:
            call_context["kept"] = "by the provider"
            return {"row": 1}

        def read(*, row: int, call_context: Any) -> int:
            seen.append(call_context)
            return row

        context = {"transport": "t", "view": "the transport's"}
        spec = read_by_view(selector=read, kwargs=provide, context_arguments=building())
        dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS, call_context=context)
        assert seen[0] == {
            "transport": "t",
            "kept": "by the provider",
            "view": a_view(**CONTEXT_ARGUMENTS),
        }
        assert context == {"transport": "t", "view": "the transport's"}

    @pytest.mark.parametrize("awaited", [False, True])
    @pytest.mark.parametrize("write", [False, True])
    async def test_every_later_stage_shares_the_call_s_own_context(
        self, awaited: bool, write: bool
    ) -> None:
        seen: list[Any] = []

        def provide(*, call_context: Any) -> dict[str, Any]:
            seen.append(call_context)
            return {"row": 1}

        def read(*, call_context: Any) -> str:
            seen.append(call_context)
            return "row"

        async def aread(*, call_context: Any) -> str:
            return read(call_context=call_context)

        run, validator = aread if awaited else read, AskedWith(Parameter("title", "string"))
        shared: dict[str, Any] = {
            "kwargs": provide,
            "preconditions": [lambda *, call_context: seen.append(call_context)],
            "context_arguments": building(),
        }
        output = SelectorSpec(kind=SelectorKind.RETRIEVE, selector=read)
        spec = (
            ServiceSpec(
                service=run,
                permissions=OPEN,
                validator=validator,
                output_selector_spec=output,
                atomic=False,
                **shared,
            )
            if write
            else read_by_view(selector=run, **shared)
        )
        call = {"principal": CALLER, "arguments": CONTEXT_ARGUMENTS}
        context = {"transport": "t"}
        ran = [await adispatch(spec, call_context=context, **call)]
        if not awaited:
            ran.append(await sync_to_async(dispatch)(spec, call_context=context, **call))
        for result in ran:
            own = result.context.call_context
            assert own == {"transport": "t", "view": a_view(**CONTEXT_ARGUMENTS)}
            assert sum(handed is own for handed in seen) == (4 if write else 3)
        assert len(seen) == len(ran) * (4 if write else 3)
        assert len(validator.contexts) == (len(ran) if write else 0)
        for result, asked in zip(ran, validator.contexts, strict=False):
            assert asked.call_context is result.context.call_context

    def test_build_cannot_write_the_transport_s_context_or_the_arguments(self) -> None:
        refused: list[str] = []

        def build(*, arguments: Any, call_context: Any) -> dict[str, Any]:
            for handed in (arguments, call_context):
                with pytest.raises(TypeError, match="does not support item assignment"):
                    handed["id"] = 5
                refused.append(type(handed).__name__)
            return {"view": a_view(**arguments)}

        spec = read_by_view(context_arguments=building(build))
        dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS, call_context={})
        assert refused == ["mappingproxy", "mappingproxy"]

    def test_an_optional_one_left_out_is_absent_from_what_build_reads(self) -> None:
        build = Counting()
        spec = read_by_view(
            kwargs=lambda *, view: {"row": view.kwargs.get("id", "none sent")},
            context_arguments=building(build, Parameter("id", "integer")),
        )
        assert dispatch(spec, principal=CALLER, arguments={}).value == {"row": "none sent"}
        assert dict(build.asked[0]["arguments"]) == {}

    def test_without_the_field_the_context_is_the_transport_s_own_dict(self) -> None:
        seen: list[Any] = []

        def provide(*, call_context: Any) -> dict[str, Any]:
            seen.append(call_context)
            return {"row": 1}

        context = {"transport": "t"}
        dispatch(read_by_view(kwargs=provide), principal=CALLER, arguments={}, call_context=context)
        assert seen[0] is context
        assert context == {"transport": "t"}


class TestDeclaration:
    @pytest.mark.parametrize("name", ["user", "data", "request", "view", "action", "transport"])
    def test_a_name_the_call_holds_is_refused(self, name: str) -> None:
        with pytest.raises(ImproperlyConfigured, match=name):
            building(None, Parameter(name, "string", required=True))

    @pytest.mark.parametrize("seat", ["reads", "shapes"])
    def test_a_read_s_parameter_of_the_name_is_refused(self, seat: str) -> None:
        with pytest.raises(ImproperlyConfigured, match=r"SelectorSpec.*\['id'\].* rename one"):
            read_by_view(**{seat: ID}, kwargs=None, context_arguments=building())

    @pytest.mark.parametrize(
        "seat",
        [
            {"reads": ID},
            {"shapes": ID},
            {
                "instance_selector_spec": SelectorSpec(
                    kind=SelectorKind.RETRIEVE, selector=lambda *, id: id, reads=ID
                )
            },
            {"many": True, "many_argument": "id", "validator": AskedWith()},
        ],
        ids=["own read", "shape", "target read", "many list"],
    )
    def test_a_write_s_parameter_of_the_name_is_refused(self, seat: dict[str, Any]) -> None:
        ServiceSpec(service=print, permissions=OPEN, **seat)
        with pytest.raises(ImproperlyConfigured, match=r"declares \['id'\].* rename one"):
            ServiceSpec(service=print, permissions=OPEN, context_arguments=building(), **seat)

    def test_a_validator_field_of_the_name_is_refused_when_they_are_assembled(self) -> None:
        validator = AskedWith(Parameter("id", "integer"))
        spec = ServiceSpec(
            service=print, permissions=OPEN, validator=validator, context_arguments=building()
        )
        with pytest.raises(ImproperlyConfigured, match="id"):
            spec.parameters()
        with pytest.raises(ImproperlyConfigured, match="id"):
            dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)

    def test_a_registered_seed_s_name_is_refused_at_registration_and_dispatch(self) -> None:
        seeds = DEFAULT_POOL_SEEDS.extend(group=lambda: 1)
        build = Counting()
        spec = read_by_view(context_arguments=building(build))
        check_seeds(spec)
        with pytest.raises(ImproperlyConfigured, match=r"\['group'\].*registered pool seed"):
            check_seeds(spec, pool_seeds=seeds)
        for run in (dispatch, check_call):
            with pytest.raises(ImproperlyConfigured, match=r"\['group'\].*registered pool seed"):
                run(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS, pool_seeds=seeds)
        assert build.asked == []

    def test_a_typed_provider_never_relaxes_one(self) -> None:
        class Row(TypedDict):
            row: int
            id: int

        def provide(*, view: Any) -> Row:
            return {"row": view.kwargs["id"], "id": 99}

        spec = read_by_view(kwargs=provide, context_arguments=building())
        assert spec_caller_input_schema(spec)["required"] == ["group", "id"]
        assert dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS).value == {"row": 4}
        with pytest.raises(InvalidArguments):
            dispatch(spec, principal=CALLER, arguments={"group": 7})

    def test_without_the_field_the_schema_is_the_reads_alone(self) -> None:
        spec = read_by_view(
            kwargs=None, reads=Parameters.of(Parameter("row", "integer", required=True))
        )
        assert spec_caller_input_schema(spec) == {
            "type": "object",
            "properties": {"row": {"type": "integer"}},
            "required": ["row"],
            "additionalProperties": False,
        }
        assert spec.parameters() == spec.reads
        copy = spec.derive(context_arguments=building())
        assert [param.name for param in copy.parameters()] == ["group", "id", "row"]
        assert copy.derive(context_arguments=None) == spec

    def test_an_async_build_is_refused(self) -> None:
        async def build(*, arguments: Any) -> Any: ...

        with pytest.raises(ImproperlyConfigured, match="build"):
            building(build)

    def test_describing_a_spec_never_asks_build(self) -> None:
        spec = read_by_view(context_arguments=building(raising(AssertionError())))
        for schema in (spec_input_schema(spec), spec_caller_input_schema(spec)):
            assert set(schema["required"]) == {"group", "id"}
        check_seeds(spec, pool_seeds=DEFAULT_POOL_SEEDS)

    def test_a_list_beside_an_untyped_provider_still_requires_them(self) -> None:
        def provide(view: Any) -> dict[str, Any]: ...

        spec = read_by_view(kind=SelectorKind.LIST, kwargs=provide, context_arguments=building())
        assert set(spec_caller_input_schema(spec)["required"]) == {"group", "id"}

    def test_parameters_naming_nothing_are_refused(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="at least one argument"):
            ContextArguments(parameters=Parameters(), build=_answering({}))

    def test_parameters_of_another_type_are_refused(self) -> None:
        for given in (None, [Parameter("id", "integer")], {"id": "integer"}):
            with pytest.raises(ImproperlyConfigured, match="must be Parameters"):
                ContextArguments(parameters=cast(Any, given), build=_answering({}))

    def test_a_build_asking_for_another_keyword_is_refused(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="cannot be called"):
            building(lambda request: {})

    def test_a_value_of_another_type_is_refused(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="must be ContextArguments"):
            read_by_view(context_arguments={"view": None})

    def test_a_nested_selector_declaring_its_own_is_refused(self) -> None:
        nested = read_by_view(permissions=None, context_arguments=building())
        with pytest.raises(ImproperlyConfigured, match="declares context_arguments"):
            ServiceSpec(service=a_row, permissions=OPEN, instance_selector_spec=nested)


def update_of(*, instance: Any) -> Any:
    return instance


def a_service_with_a_target(**fields: Any) -> ServiceSpec:
    return ServiceSpec(
        service=update_of,
        permissions=OPEN,
        instance_selector_spec=read_by_view(permissions=None),
        atomic=False,
        **fields,
    )


class TestAGrantDoesNotBindTheScope:
    def test_a_target_checked_grant_with_a_target_and_no_seeds_is_refused(self) -> None:
        build = Counting()
        spec = a_service_with_a_target(context_arguments=building(build))
        found = resolve_target(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert not isinstance(found, DispatchResult)
        target, grant = found
        other = {"group": 8, "id": 4}
        with pytest.raises(TypeError, match=r"\.seeds"):
            dispatch(spec, principal=CALLER, arguments=other, target=target, grant=grant)
        assert len(build.asked) == 1

    async def test_adispatch_refuses_it_too(self) -> None:
        build = Counting()
        spec = a_service_with_a_target(context_arguments=building(build))
        found = resolve_target(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert not isinstance(found, DispatchResult)
        target, grant = found
        other = {"group": 8, "id": 4}
        with pytest.raises(TypeError, match=r"\.seeds"):
            await adispatch(spec, principal=CALLER, arguments=other, target=target, grant=grant)
        assert len(build.asked) == 1

    async def test_each_other_shape_of_the_call_is_allowed(self) -> None:
        spec = a_service_with_a_target(context_arguments=building())
        by_id = SelectorSpec(
            kind=SelectorKind.RETRIEVE,
            selector=a_row,
            reads=Parameters.of(Parameter("row", "integer")),
            permissions=None,
        )
        plain = ServiceSpec(
            service=update_of, permissions=OPEN, atomic=False, instance_selector_spec=by_id
        )
        found = resolve_target(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert not isinstance(found, DispatchResult)
        target, grant = found
        call = {"principal": CALLER, "arguments": CONTEXT_ARGUMENTS, "target": target}
        unchecked = replace(grant, target_checked=False)
        assert dispatch(spec, grant=unchecked, **call).value == {"row": 4}
        assert (await adispatch(spec, grant=unchecked, **call)).value == {"row": 4}
        carried = {"seeds": found.seeds, "call_context": found.seeds.call_context}
        assert dispatch(spec, grant=grant, **carried, **call).value == {"row": 4}
        assert dispatch(spec, **call).value == {"row": 4}
        looked_up = {"principal": CALLER, "arguments": CONTEXT_ARGUMENTS, "grant": grant}
        assert dispatch(spec, **looked_up).value == {"row": 4}
        mine = resolve_target(plain, principal=CALLER, arguments={"row": 4})
        assert not isinstance(mine, DispatchResult)
        sent = {"principal": CALLER, "arguments": {"row": 4}, "target": mine[0], "grant": mine[1]}
        assert dispatch(plain, **sent).value == {"row": 4}


class _RefusingNotFound(PermissionCheck):
    def has_permission(self, principal: Any, spec: Any) -> bool:
        raise ServiceNotFound("No group 7.")


class _NamingTenant(PermissionCheck):
    def has_permission(self, principal: Any, spec: Any, *, tenant: Any) -> bool:
        return True


def _missing_tenant(*, user: Any) -> Any:
    raise ServiceNotFound("No tenant.")


class _ValidatingNotFound(AskedWith):
    def validate(self, arguments: Any, context: Any) -> dict[str, Any]:
        raise ServiceNotFound("No title.")


class TestARowBuildFoundNone:
    @pytest.mark.parametrize("error", [Http404(), ObjectDoesNotExist()])
    def test_check_call_raises_the_public_subclass(self, error: Exception) -> None:
        context = building(raising(error))
        service = ServiceSpec(service=a_row, permissions=OPEN, context_arguments=context)
        for spec in (read_by_view(context_arguments=context), service):
            with pytest.raises(ContextRowNotFound) as refused:
                check_call(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
            assert refused.value.message == "Not found."
            assert refused.value.__cause__ is not None
            assert refused.value.__cause__.__cause__ is error

    @pytest.mark.parametrize("error", [Http404(), ObjectDoesNotExist()])
    def test_bind_arguments_raises_the_public_subclass(self, error: Exception) -> None:
        context = building(raising(error))
        spec = ServiceSpec(
            service=a_row, permissions=OPEN, validator=AskedWith(), context_arguments=context
        )
        with pytest.raises(ContextRowNotFound) as refused:
            bind_arguments(spec, {**CONTEXT_ARGUMENTS, "title": "a"}, principal=CALLER)
        assert refused.value.message == "Not found."
        assert refused.value.__cause__ is not None
        assert refused.value.__cause__.__cause__ is error

    def test_a_caller_catching_service_not_found_reads_the_same_answer(self) -> None:
        spec = read_by_view(context_arguments=building(raising(Http404())))
        with pytest.raises(ServiceNotFound) as refused:
            check_call(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        plain = ServiceNotFound()
        answered = (refused.value.message, str(refused.value), refused.value.args)
        assert answered == (plain.message, str(plain), plain.args)

    def test_a_check_raising_service_not_found_is_not_the_subclass(self) -> None:
        spec = read_by_view(permissions=(_RefusingNotFound(),), context_arguments=building())
        with pytest.raises(ServiceNotFound) as refused:
            check_call(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert type(refused.value) is ServiceNotFound
        assert refused.value.message == "No group 7."

    def test_a_seed_provider_raising_service_not_found_is_not_the_subclass(self) -> None:
        spec = read_by_view(permissions=(_NamingTenant(),), context_arguments=building())
        seeds = DEFAULT_POOL_SEEDS.extend(tenant=_missing_tenant)
        with pytest.raises(ServiceNotFound) as refused:
            check_call(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS, pool_seeds=seeds)
        assert type(refused.value) is ServiceNotFound
        assert refused.value.message == "No tenant."

    def test_a_build_raising_service_not_found_passes_as_it_is(self) -> None:
        spec = read_by_view(context_arguments=building(raising(ServiceNotFound("No scope."))))
        with pytest.raises(ServiceNotFound) as refused:
            check_call(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
        assert type(refused.value) is ServiceNotFound

    def test_a_validator_raising_service_not_found_is_not_the_subclass(self) -> None:
        spec = ServiceSpec(
            service=a_row,
            permissions=OPEN,
            validator=_ValidatingNotFound(),
            context_arguments=building(),
        )
        with pytest.raises(ServiceNotFound) as refused:
            bind_arguments(spec, {**CONTEXT_ARGUMENTS, "title": "a"}, principal=CALLER)
        assert type(refused.value) is ServiceNotFound
        assert refused.value.message == "No title."


class TestTheValidator:
    def test_bind_arguments_hands_it_the_built_context(self) -> None:
        validator = AskedWith()
        spec = ServiceSpec(
            service=a_row, permissions=OPEN, validator=validator, context_arguments=building()
        )
        sent = {**CONTEXT_ARGUMENTS, "title": "a"}
        assert bind_arguments(spec, sent, principal=CALLER) == {"title": "a"}
        assert validator.contexts[0].call_context["view"].kwargs == CONTEXT_ARGUMENTS

    def test_bind_arguments_answers_a_missing_row(self) -> None:
        context = building(raising(Http404()))
        spec = ServiceSpec(
            service=a_row, permissions=OPEN, validator=AskedWith(), context_arguments=context
        )
        with pytest.raises(ServiceNotFound):
            bind_arguments(spec, {**CONTEXT_ARGUMENTS, "title": "a"}, principal=CALLER)

    def test_a_declaration_that_follows_build_s_answer_is_refused(self) -> None:
        spec = ServiceSpec(
            service=a_row,
            permissions=OPEN,
            validator=DeclaredToACall(Parameter("extra", "string")),
            context_arguments=building(_answering({"marked": True})),
        )
        with pytest.raises(ImproperlyConfigured, match="changed which parameters"):
            dispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)


async def test_a_missing_row_beside_an_async_selector_is_not_found() -> None:
    async def read(*, row: int) -> None: ...

    spec = read_by_view(selector=read, context_arguments=building(raising(Http404())))
    assert (
        await adispatch(spec, principal=CALLER, arguments=CONTEXT_ARGUMENTS)
    ).kind == "not_found"

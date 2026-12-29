from __future__ import annotations

import copy
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db.models import QuerySet
from pydantic import BaseModel

from django_service_specs.adapters.pydantic.pydantic_validator import PydanticValidator
from django_service_specs.authorization.permission_check import PermissionCheck
from django_service_specs.dispatch.adispatch import adispatch
from django_service_specs.dispatch.apply_server_arguments import apply_server_arguments
from django_service_specs.dispatch.check_server_arguments import check_server_arguments
from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.schema.spec_caller_input_schema import spec_caller_input_schema
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.server_arguments import ServerArguments
from django_service_specs.types.unknown_arguments import UnknownArguments
from django_service_specs.validation.validation_context import ValidationContext
from django_service_specs.validation.validator import Validator
from tests.dispatch.utils import (
    A_CALL,
    CONTEXT_ARGUMENTS,
    OPEN,
    DeclaredToACall,
    Record,
    building,
    make_user,
    read_by_view,
)
from tests.dispatch_app.models import Note

pytestmark = pytest.mark.django_db

ABSENT = object()

READS = Parameters.of(
    Parameter("project_pk", "integer", required=True),
    Parameter("draw_request_pk", "integer"),
    # Declared apart from the selector's own ``"open"``, so a test can tell
    # which of the two answers a withheld name.
    Parameter("status", "string", default="any"),
)

# A per-caller scope: the project is the server's, and the sibling capture the
# model could otherwise reach for is withheld, so the selector sees only the project.
SCOPE = ServerArguments(values={"project_pk": 7}, withheld=frozenset({"draw_request_pk"}))


class Seen:
    """What the selector and the permission check were handed, call by call."""

    def __init__(self) -> None:
        self.selector: list[dict[str, Any]] = []
        self.permission: list[dict[str, Any]] = []


def scoped(seen: Seen) -> SelectorSpec:
    def notes_in(
        *, project_pk: Any = ABSENT, draw_request_pk: Any = ABSENT, status: str = "open"
    ) -> QuerySet[Note]:
        seen.selector.append(
            {"project_pk": project_pk, "draw_request_pk": draw_request_pk, "status": status}
        )
        return Note.objects.none()

    class Recording(PermissionCheck):
        def has_permission(self, principal: Any, spec: Any, *, arguments: Any) -> bool:
            seen.permission.append(dict(arguments))
            return True

    return SelectorSpec(
        kind=SelectorKind.LIST, selector=notes_in, reads=READS, permissions=(Recording(),)
    )


@pytest.fixture
def ada() -> Any:
    return make_user("ada")


def run(spec: SelectorSpec, ada: Any, arguments: dict[str, Any], server: ServerArguments) -> None:
    dispatch(
        spec,
        principal=ada,
        arguments=apply_server_arguments(spec, arguments, server),
        unknown_arguments=UnknownArguments.REJECT,
    )


# --- the value it returns ----------------------------------------------------------------


def test_a_bound_value_outranks_the_caller_s() -> None:
    # Fails if the overlay runs before the drop: the bound value is dropped with the caller's.
    applied = apply_server_arguments(
        scoped(Seen()),
        {"project_pk": 99, "status": "closed"},
        ServerArguments(values={"project_pk": 7}),
    )
    assert applied == {"project_pk": 7, "status": "closed"}


def test_a_withheld_name_is_dropped_whatever_the_caller_sent() -> None:
    applied = apply_server_arguments(
        scoped(Seen()), {"draw_request_pk": "null", "status": "closed"}, SCOPE
    )
    assert applied == {"project_pk": 7, "status": "closed"}


def test_a_key_the_binding_does_not_name_is_left_as_sent() -> None:
    applied = apply_server_arguments(scoped(Seen()), {"rogue": 1, "status": 3}, SCOPE)
    assert applied == {"rogue": 1, "status": 3, "project_pk": 7}


def test_a_binding_that_only_withholds_reads_no_declaration() -> None:
    # Nothing to check a value against, so the spec's parameters are not
    # assembled on the call; the drop alone is the whole of it.
    class Unread:
        def as_kernel_spec(self) -> SelectorSpec:
            raise AssertionError("a withholding binding read the spec")

    sent = {"draw_request_pk": "null", "status": "closed"}
    applied = apply_server_arguments(
        Unread(), sent, ServerArguments(withheld=frozenset({"draw_request_pk"}))
    )
    assert applied == {"status": "closed"}


def test_the_caller_s_arguments_are_not_changed() -> None:
    sent = MappingProxyType({"project_pk": 99, "draw_request_pk": 5})
    applied = apply_server_arguments(scoped(Seen()), sent, SCOPE)
    assert dict(sent) == {"project_pk": 99, "draw_request_pk": 5}
    assert applied == {"project_pk": 7}
    assert type(applied) is dict


def test_a_bound_value_is_handed_on_as_the_shape_check_reads_it() -> None:
    # Checked against its own declaration, as dispatch would check it.
    applied = apply_server_arguments(
        scoped(Seen()), {}, ServerArguments(values={"project_pk": 7.0})
    )
    assert applied == {"project_pk": 7}
    assert type(applied["project_pk"]) is int


# --- a bound value that fails its own declaration ------------------------------------------


def test_a_bound_value_that_fails_its_declaration_is_the_server_s_mistake() -> None:
    # Not InvalidArguments.
    server = ServerArguments(values={"project_pk": "seven", "status": "closed"})
    with pytest.raises(ImproperlyConfigured) as raised:
        apply_server_arguments(scoped(Seen()), {"project_pk": 7}, server)
    assert not isinstance(raised.value, InvalidArguments)
    assert isinstance(raised.value.__cause__, InvalidArguments)
    assert raised.value.__cause__.detail == {"project_pk": ["Expected an integer."]}
    assert "'project_pk'" in str(raised.value)
    assert "status" not in str(raised.value)
    assert "SelectorSpec for scoped.<locals>.notes_in" in str(raised.value)


def test_an_undeclared_bound_name_is_the_server_s_mistake_at_the_call_too() -> None:
    # ``check_server_arguments`` refuses it at construction.
    with pytest.raises(ImproperlyConfigured) as raised:
        apply_server_arguments(scoped(Seen()), {}, ServerArguments(values={"rogue": 1}))
    assert "'rogue'" in str(raised.value)


# --- composed with dispatch, rule by rule ----------------------------------------------------


def test_a_malformed_value_for_a_withheld_name_never_reaches_the_shape_check(ada: Any) -> None:
    # The drop runs first.
    seen = Seen()
    run(scoped(seen), ada, {"project_pk": "null", "draw_request_pk": "null"}, SCOPE)
    assert seen.selector == [{"project_pk": 7, "draw_request_pk": ABSENT, "status": "open"}]


def test_reject_still_refuses_a_key_nobody_declared(ada: Any) -> None:
    # A bound or withheld name stays declared, so REJECT never reaches it.
    seen = Seen()
    with pytest.raises(InvalidArguments) as refused:
        run(scoped(seen), ada, {"draw_request_pk": 5, "rogue": 1}, SCOPE)
    assert refused.value.detail == {"rogue": ["Unknown argument."]}
    assert seen.selector == []


def test_a_bound_value_satisfies_a_required_parameter(ada: Any) -> None:
    seen = Seen()
    run(scoped(seen), ada, {}, SCOPE)
    assert seen.selector == [{"project_pk": 7, "draw_request_pk": ABSENT, "status": "open"}]


def test_a_bound_value_replaces_a_read_s_default(ada: Any) -> None:
    seen = Seen()
    server = ServerArguments(values={"project_pk": 7, "status": "closed"})
    run(scoped(seen), ada, {"status": "open"}, server)
    assert seen.selector[0]["status"] == "closed"


def test_a_withheld_name_falls_back_to_its_default(ada: Any) -> None:
    # Dispatch reports a declared default and does not apply it.
    seen = Seen()
    server = ServerArguments(values={"project_pk": 7}, withheld=frozenset({"status"}))
    run(scoped(seen), ada, {"status": "closed"}, server)
    assert seen.selector[0]["status"] == "open"


def test_the_permission_check_sees_the_bound_value(ada: Any) -> None:
    # The values are in ``arguments`` before dispatch's first step.
    seen = Seen()
    run(scoped(seen), ada, {"project_pk": 99, "draw_request_pk": 5}, SCOPE)
    assert seen.permission == [{"project_pk": 7}]
    assert seen.selector[0]["project_pk"] == 7


@pytest.mark.filterwarnings("ignore::django_service_specs.UntypedProviderOverwriteWarning")
def test_a_kwargs_provider_sees_the_bound_value(ada: Any) -> None:
    # A provider declaring a read receives it from the same arguments the selector does.
    provided: list[Any] = []

    def scope(*, project_pk: int) -> dict[str, Any]:
        provided.append(project_pk)
        return {}

    def notes_in(*, project_pk: int) -> QuerySet[Note]:
        return Note.objects.none()

    spec = SelectorSpec(
        kind=SelectorKind.LIST,
        selector=notes_in,
        reads=READS,
        kwargs=scope,
        permissions=OPEN,
    )
    run(spec, ada, {"project_pk": 99}, SCOPE)
    assert provided == [7]


async def test_adispatch_answers_as_dispatch_does(ada: Any) -> None:
    # The helpers are synchronous and shared: one applied mapping, either entry point.
    sync_seen, async_seen = Seen(), Seen()
    sent = {"project_pk": "null", "draw_request_pk": "null", "status": "closed"}
    run(scoped(sync_seen), ada, sent, SCOPE)
    spec = scoped(async_seen)
    await adispatch(
        spec,
        principal=ada,
        arguments=apply_server_arguments(spec, sent, SCOPE),
        unknown_arguments=UnknownArguments.REJECT,
    )
    assert async_seen.selector == sync_seen.selector
    assert async_seen.permission == sync_seen.permission
    assert async_seen.selector == [{"project_pk": 7, "draw_request_pk": ABSENT, "status": "closed"}]


class TestAKeyDeclaredOnlyToACall:
    """A Validator declaring a bound key only to a call is checked on what it declares there."""

    def spec(self) -> ServiceSpec:
        extra = Parameter("project_pk", "integer", required=True)
        return ServiceSpec(service=Record(), permissions=OPEN, validator=DeclaredToACall(extra))

    def test_handed_the_call_s_context_the_key_is_bound(self) -> None:
        applied = apply_server_arguments(
            self.spec(), {"title": "t"}, ServerArguments({"project_pk": 7}), call_context=A_CALL
        )
        assert applied == {"title": "t", "project_pk": 7}

    def test_handed_none_the_key_is_refused_as_undeclared(self) -> None:
        # The declaration the Validator makes to no call has no such key, so a describe-time reader.
        with pytest.raises(ImproperlyConfigured, match="project_pk"):
            apply_server_arguments(self.spec(), {"title": "t"}, ServerArguments({"project_pk": 7}))


class TypedByTheCall(Validator):
    """Declares ``project_pk`` a string to no call, and an integer to a marked one."""

    def parameters(self, *, call_context: dict[str, Any] | None = None) -> Parameters:
        marked = call_context is not None and call_context.get("marked")
        return Parameters.of(Parameter("project_pk", "integer" if marked else "string"))

    def validate(self, arguments: Mapping[str, Any], context: ValidationContext) -> dict[str, Any]:
        return dict(arguments)


def test_a_bound_value_is_checked_against_the_call_s_own_declaration() -> None:
    # The case a transport can reach.
    spec = ServiceSpec(service=Record(), permissions=OPEN, validator=TypedByTheCall())
    server = ServerArguments({"project_pk": "x"})
    assert apply_server_arguments(spec, {}, server) == {"project_pk": "x"}
    with pytest.raises(ImproperlyConfigured, match="binds a value its parameter refuses"):
        apply_server_arguments(spec, {}, server, call_context=A_CALL)


def test_a_bound_context_argument_reaches_build_whatever_the_caller_sent(ada: Any) -> None:
    spec = read_by_view(context_arguments=building())
    bound = apply_server_arguments(spec, CONTEXT_ARGUMENTS, ServerArguments(values={"id": 9}))
    assert dispatch(spec, principal=ada, arguments=bound).value == {"row": 9}


SECRET = Parameter("secret", "string")
LINE = Parameters.of(Parameter("sku", "string", required=True), SECRET)
ORDER = Parameters.of(
    Parameter("address", "object", fields=Parameters.of(Parameter("city", "string"), SECRET)),
    Parameter("lines", "array", items=LINE),
)


class Ordered(Validator):
    """Declares the parameters it is given, and hands on what the shape check left."""

    def __init__(self, parameters: Parameters) -> None:
        self.declared = parameters

    def parameters(self) -> Parameters:
        return self.declared

    def validate(self, arguments: Mapping[str, Any], context: ValidationContext) -> dict[str, Any]:
        return dict(arguments)


def ordering(record: Record, parameters: Parameters = ORDER, **kwargs: Any) -> ServiceSpec:
    return ServiceSpec(
        service=record, permissions=OPEN, validator=Ordered(parameters), atomic=False, **kwargs
    )


class _Tree(BaseModel):
    child: _Tree | None = None
    secret: str = "none"


class TestAWithheldPath:
    """``address.secret`` withholds the field inside, through a list as through an object."""

    def test_the_nested_value_never_reaches_the_service(self, ada: Any) -> None:
        record = Record()
        spec = ordering(record)
        sent = {
            "address": {"city": "Riga", "secret": 1},
            "lines": [{"sku": "a", "secret": "x"}, {"sku": "b"}],
        }
        server = ServerArguments(withheld=frozenset({"address.secret", "lines.secret"}))
        dispatch(spec, principal=ada, arguments=apply_server_arguments(spec, sent, server))
        assert record.calls[0]["data"] == {
            "address": {"city": "Riga"},
            "lines": [{"sku": "a"}, {"sku": "b"}],
        }

    def test_a_many_spec_s_rows_lose_it_too(self, ada: Any) -> None:
        record = Record()
        spec = ordering(record, LINE, many=True, many_argument="lines")
        sent = {"lines": [{"sku": "a", "secret": 1}, {"sku": "b", "secret": "x"}]}
        server = ServerArguments(withheld=frozenset({"lines.secret"}))
        dispatch(spec, principal=ada, arguments=apply_server_arguments(spec, sent, server))
        assert record.calls[0]["data"] == [{"sku": "a"}, {"sku": "b"}]

    def test_a_path_ends_where_the_declaration_stops_describing_fields(self, ada: Any) -> None:
        # Pydantic validates past the depth it describes, so the last object it names goes whole.
        record = Record()
        spec = ServiceSpec(service=record, permissions=OPEN, validator=PydanticValidator(_Tree))
        named = ["secret", "child.secret", "child.child.secret", "child.child.child.secret"]
        beyond = "child.child.child.child"
        with pytest.raises(ImproperlyConfigured, match="does not declare"):
            check_server_arguments(spec, ServerArguments(withheld=frozenset({f"{beyond}.secret"})))

        def secrets(*names: str) -> list[str]:
            server = ServerArguments(withheld=frozenset(names))
            check_server_arguments(spec, server)
            sent: dict[str, Any] = {"secret": "sent"}
            for _ in range(5):
                sent = {"secret": "sent", "child": sent}
            dispatch(spec, principal=ada, arguments=apply_server_arguments(spec, sent, server))
            found, node = [], record.calls[-1]["data"]
            while node is not None:
                found.append(node.secret)
                node = node.child
            return found

        assert secrets(*named) == ["none"] * 4 + ["sent"] * 2
        assert secrets(*named, beyond) == ["none"] * 4

    def test_a_declared_name_that_holds_a_dot_takes_the_nested_field_too(self) -> None:
        nested = Parameter("a", "object", fields=Parameters.of(Parameter("b", "string")))
        spec = ordering(Record(), Parameters.of(Parameter("a.b", "string"), nested))
        sent = {"a.b": "x", "a": {"b": "y", "c": 1}}
        server = ServerArguments(withheld=frozenset({"a.b"}))
        assert apply_server_arguments(spec, sent, server) == {"a": {"c": 1}}
        offered = spec_caller_input_schema(spec, server_arguments=server)["properties"]
        assert set(offered) == {"a"}
        assert offered["a"]["properties"] == {}

    def test_the_caller_s_input_is_untouched_at_every_level(self) -> None:
        sent = {"address": {"secret": "x"}, "lines": [{"sku": "a", "secret": "x"}]}
        before = copy.deepcopy(sent)
        server = ServerArguments(withheld=frozenset({"address.secret", "lines.secret"}))
        applied = apply_server_arguments(ordering(Record()), sent, server)
        assert applied == {"address": {}, "lines": [{"sku": "a"}]}
        assert sent == before

    @pytest.mark.parametrize(
        "value", ["text", None, 3, {"city": "Riga"}, [], ["secret", None, [{"secret": "x"}]]]
    )
    def test_a_value_the_path_does_not_fit_goes_on_as_sent(self, value: Any) -> None:
        # The shape check refuses it, with the caller's own value to name.
        server = ServerArguments(withheld=frozenset({"address.secret"}))
        applied = apply_server_arguments(ordering(Record()), {"address": value}, server)
        assert applied == {"address": value}

    def test_an_absent_parent_stays_absent(self) -> None:
        server = ServerArguments(withheld=frozenset({"address.secret"}))
        assert apply_server_arguments(ordering(Record()), {}, server) == {}

    def test_a_path_goes_as_deep_as_it_is_written_and_no_deeper(self) -> None:
        sent = {"a": {"secret": 1, "rows": ({"b": {"secret": 2, "kept": 3}},)}, "secret": 4}
        server = ServerArguments(withheld=frozenset({"a.rows.b.secret"}))
        assert apply_server_arguments(ordering(Record()), sent, server) == {
            "a": {"secret": 1, "rows": [{"b": {"kept": 3}}]},
            "secret": 4,
        }

    def test_it_holds_for_a_field_declared_only_to_a_call(self) -> None:
        # Nothing is read off the spec, so no declaration can leave a value in.
        nested = Parameter("address", "object", fields=Parameters.of(SECRET))
        spec = ServiceSpec(
            service=Record(), permissions=OPEN, validator=DeclaredToACall(nested), atomic=False
        )
        server = ServerArguments(withheld=frozenset({"address.secret"}))
        sent = {"title": "t", "address": {"secret": "x"}}
        applied = apply_server_arguments(spec, sent, server, call_context=A_CALL)
        assert applied == {"title": "t", "address": {}}

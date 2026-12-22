from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from typing import Any, NamedTuple

from django.core.exceptions import ImproperlyConfigured
from typing_extensions import Self

from django_service_specs.authorization.permission_check import PermissionCheck
from django_service_specs.output.output import Output
from django_service_specs.output.presenter import Presenter
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.pool.provider_keys import provider_keys
from django_service_specs.specs.check_permissions import check_permissions
from django_service_specs.specs.context_arguments import ContextArguments
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.utils import (
    check_allow_impersonation,
    check_call_seeds,
    check_changes,
    check_context_arguments,
    check_metadata,
    check_preconditions,
    check_presenter,
    check_providers,
    check_reserved,
    context_parameters,
    deriving,
    describe,
    warn_untyped_provider,
)
from django_service_specs.types.affordance import Affordance
from django_service_specs.types.affordance_declarer import AffordanceDeclarer
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.utils import callable_name, check_callable, is_row_condition
from django_service_specs.validation.validator import Validator
from django_service_specs.validation.validator_parameters import validator_parameters

# The default ``many_argument``, djangorestframework-services' own, so a spec
# moving between the two packages keeps the argument a caller sends.
_DEFAULT_MANY_ARGUMENT = "items"
# ASCII by the class rather than ``str.isidentifier``, which admits any
# Unicode letter a header, a form field or a shell may not carry.
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# The Validator methods dispatch calls: ``validated``, which calls ``validate``.
_VALIDATOR_METHODS = ("validate", "validated", "validated_many")


@dataclass(frozen=True, kw_only=True)
class ServiceSpec(AffordanceDeclarer):
    """A write: what it takes, who may run it, what it acts on, what it returns.

    Dispatch runs it in a fixed order, once a deactivated principal has been
    refused: the shape check and the closed argument set, class-level
    authorization, target resolution, object-level authorization, validation
    with the target in the Validator's context, the ``affordances``, the
    ``preconditions``, the service, then the output selector.

    Attributes:
        service: The operation. Called with the keywords it declares: the
            principal (``user``), the validated values (``data``, and each one
            spread by name), the resolved target (``instance`` or
            ``collection``), and any registered pool seed. It may be
            ``async def``; the kernel bridges it into ``atomic`` either way.
        permissions: The checks a principal must pass. ``None`` means none were
            declared, which registration and dispatch both refuse; an open
            operation says ``[Unrestricted()]``. An empty sequence is refused
            when the spec is built, since no checks would pass everyone. This
            spec's checks are the only ones run: a selector spec nested in
            it, as its instance, collection or output selector, may declare
            none, and is refused when it does.
        reads: The arguments the service, its providers and its preconditions
            read with no Validator in front of them - the ``project_pk`` a
            create's ``kwargs`` provider scopes by - as a selector spec's
            ``reads`` are. Part of ``parameters()``, after the target selector's
            and before the Validator's, so the schema, the closed argument set
            and the shape check cover them; never handed to the Validator. A
            name the target selector also reads is refused at construction,
            and one the Validator declares when ``parameters()`` is assembled.
        shapes: The arguments that shape what the presenter renders rather
            than what the service does - which fields, a query over the
            result - as a Parameters group of their own, as a selector spec's
            ``shapes`` are. Part of ``parameters()``, after the ``reads`` and
            before the Validator's (on a ``many`` spec, before the list), so
            the schema, the closed argument set and the shape check cover them
            as any argument; never handed to the Validator, a provider, a
            selector or the service. What the caller sent for them reaches the
            presenter alone, on
            [`PresentationContext.shapes`][django_service_specs.output.presentation_context.PresentationContext],
            whether the presenter is this spec's or its output selector's. A
            name a read, the target selector or the ``many`` list also
            declares is refused at construction, and one the Validator
            declares when ``parameters()`` is assembled, as is one dispatch
            seeds; so is a key a provider is annotated to fill, since no
            provider's values reach them. A nested selector declaring its own
            is refused: this spec's call is the one its presenter renders.
        partial: Whether a call may leave out any of the Validator's
            parameters, as an HTTP ``PATCH`` does: the shape check does not
            refuse an absent one, at any depth, and the Validator is told
            through ``ValidationContext.partial``. The spec's ``reads`` and its
            target selector's stay required as declared, so a partial update
            still names its row, unless a ``kwargs`` provider fills them. On a
            ``many`` spec it holds inside every row, and the list itself stays
            required. Declared with a ``validator`` whose ``supports_partial``
            is true, such as a ``FormValidator``: with no Validator it would
            relax nothing, and over a Validator that builds every field, as
            ``DataclassValidator`` and ``PydanticValidator`` do, every call
            would be refused, so both are refused when the spec is built.
        many: Whether the call carries a list of rows, each validated by the
            ``validator``, under the one argument ``many_argument`` names, for
            one run of the service over all of them. The service receives the
            validated rows as ``data``, a list, and the validated values as
            ``many_argument``, a list of their mappings; neither is spread by
            field. Every row is checked and validated before the service runs,
            and every failing row is refused in one ``InvalidArguments``,
            addressed by its ``int`` index under ``many_argument``. Declared
            with a ``validator``, since the rows are the arguments it validates,
            and with no ``instance_selector_spec``, since a list of rows edits
            no single row. A ``collection_selector_spec`` names the set the rows
            edit: the service receives it as ``collection``, and
            ``validated_many()`` as the context's ``target``.
        many_argument: The argument a ``many`` spec's list travels under, an
            ASCII identifier. ``"items"`` by default. Beside it a ``many``
            spec takes its ``reads`` and nothing else, so an argument asked
            once for the whole call - a confirmation - is a read. Naming
            anything but the default on a spec that is not ``many`` is
            refused, since nothing would read it.
        many_min_length: The fewest rows a ``many`` call may carry, as the
            list's own ``min_length``. ``None`` by default, so an empty list
            runs the service on no rows; ``1`` is how a spec refuses an empty
            one. A list short of it is refused at ``many_argument``, as a
            whole, before any row is checked.
        many_max_length: The most rows a ``many`` call may carry, as the
            list's own ``max_length``. Where it is ``None``, as by default, the
            ``SERVICE_SPECS_MAX_ARRAY_LENGTH`` setting bounds the list, 1000
            unless the project sets another, since every row is one Validator
            run inside one transaction. A list past it is refused at
            ``many_argument``, as a whole, before any row is checked. Each of
            the two is refused on a spec that is not ``many``, and a pair no
            list could meet when the spec is built.
        validator: Validates the arguments its own ``parameters()`` declare. A
            [`Validator`][django_service_specs.validation.validator.Validator]
            instance; ``None`` for an operation that takes no arguments beyond
            its target.
        instance_selector_spec: A ``RETRIEVE`` resolving the one row the service
            acts on, from the arguments its ``reads`` declare. A missing row is
            not-found and the service never runs.
        collection_selector_spec: A ``LIST`` resolving the rows a bulk operation
            acts on. At most one of the two target selectors.
        output_selector_spec: Re-reads what the service produced, with its
            return value in the pool as both ``result`` and ``instance`` - the
            way to return a row with fresh annotations, or a list after a bulk
            write. ``instance`` there is the return, never the resolved target.
        presenter: Renders the dispatch value. When ``None``, the output
            selector's presenter is used; declaring both is refused.
        allow_none: Declares that a service with no output selector may
            present nothing: its return may be ``None``, and
            [`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
            then admits ``"null"``. Declaration-only, as on a selector spec's
            schema: dispatch presents a ``None`` the service returned whatever
            this says, because whether a service may return one is not
            otherwise in its declaration. Left ``False``, the item stays the
            strict object its presenter declares. Beside an output selector it
            changes nothing: a ``RETRIEVE`` re-read admits ``"null"`` already,
            and a ``LIST`` one presents its rows rather than the service's
            return.
        returns_many: Declares that the service's own return is a list of
            rows, each presented by the ``presenter``, for a service that takes
            one set of arguments and hands back rows. The output half of
            ``many``, and it leaves the input alone: the call's arguments are
            declared as they would be without it. Dispatch presents a return
            that is not ``None`` as a list, row by row (a return that is not
            rows, such as a mapping, ``str``, ``bytes`` or a non-iterable, is
            ``ImproperlyConfigured`` after the service has run), and
            [`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
            describes an array of the item, never paged. A ``None`` return
            stays one value, presented as ``None``, as a ``many`` service's
            is, so ``allow_none`` still decides whether the schema admits
            ``"null"``. Refused beside ``many``, which presents its return as
            a list already, and beside an ``output_selector_spec``, whose kind
            decides what is presented.
        affordances: What must be true for this operation to be possible right
            now, as a sequence of ``Affordance`` declarations, kept as a tuple
            in declaration order. ``enforce_affordances`` answers them at the
            call: the first one not met refuses it with an
            ``ActionUnavailable`` carrying its ``code``, and the service does
            not run. Every condition on the row is answered by **one** query,
            however many are declared. A condition on the row needs a single
            resolved row, so it is refused beside a
            ``collection_selector_spec``. It is a check at the moment of the
            call, not a lock: the service still re-validates whatever it relies
            on. ``None`` declares nothing and costs nothing - no query, no call.
            Codes must be unique within a spec, because the code is how a
            reader tells the conditions apart.
        atomic: Run the service inside ``transaction.atomic()``.
        idempotent: Whether repeating the call with the same arguments leaves
            the same state as making it once. Declaration-only: nothing in this
            package reads it, because idempotency is a property of the service
            the author writes, not something a dispatcher can arrange. It is
            here so the fact is stated once, on the spec, and every transport
            reads the same answer - a retry policy, a queue's redelivery
            handling, an agent tool annotation. ``None`` means **undeclared**
            and is the default: a transport that turns the signal into a
            published annotation must be able to tell "nothing was said" from a
            declared ``False``, or every spec ever written starts claiming it is
            not idempotent. ``atomic`` is a different question: it says a single
            call is all-or-nothing, not that a second call is a no-op.
        preconditions: Raise-to-abort rules, a sequence of callables each called
            with the keywords it declares from the service's pool, after the
            ``affordances`` and before the service, outside its transaction. The
            return value is ignored, unless it is still to be awaited - a
            coroutine from a decorated ``async def`` - which refuses the call
            with ``ImproperlyConfigured``. Kept as a tuple in declaration order.
        kwargs: A provider of extra pool entries: called with the keywords it
            declares from the call's pool, it returns a mapping merged into the
            pool the service is called from after the caller's arguments, so a
            key it answers is the author's value whatever the caller sent. A
            value of ``UNSET`` declines its key. Annotate its return as a
            ``TypedDict`` and ``provider_keys`` reads which keys it fills
            before it runs: a read it fills is not demanded of the caller,
            and is the server's even when the provider does not answer it,
            since the caller's value for it is dropped once checked; and a
            filled key that a target selector's read or a Validator field
            declares is refused, since its values never reach either. Left
            unannotated, it makes the spec's construction warn with
            [`UntypedProviderWarning`][django_service_specs.specs.untyped_provider_warning.UntypedProviderWarning]
            of a required read with no default that it does not take by name,
            and with
            [`UntypedProviderOverwriteWarning`][django_service_specs.specs.untyped_provider_overwrite_warning.UntypedProviderOverwriteWarning]
            of an optional or defaulted read that it does not take by name.
        input_data: A provider of server-owned input: called with the keywords
            it declares from the call's pool, the resolved target among them,
            it returns a mapping merged onto the caller's arguments before the
            Validator sees them, after the caller's, so its keys are the
            author's values. A value of ``UNSET`` declines its key. Annotated to
            return a ``TypedDict``, a field it fills is the server's: the
            caller's value for it is dropped once checked, in each row of a
            ``many`` call too. A Validator field it fills is not demanded
            of the caller, and a filled key a read declares is refused, since
            its values reach only the Validator. Declared with a ``validator``,
            since the Validator is what consumes it and the service is handed
            none of it directly; a spec with no Validator is refused when it
            is built, and ``kwargs`` is the provider for a value the service
            reads.
        progress_reporter: A provider of a
            [`ProgressReporter`][django_service_specs.types.progress_reporter.ProgressReporter]
            sink the service reports to beside the transport's - a task record,
            an audit trail - called with the keywords it declares from the base
            pool. Resolved on first use, so a call refused before its run never
            calls it, and a provider returning ``None`` declines.
        metadata: A project's own per-operation facts, stored as given. One
            key is the kernel's: ``"json_schema"``, a mapping keyed by
            ``"input"`` and ``"output"`` whose fragments a transport merges over
            the schema it advertises (see
            [`with_schema_fragment`][django_service_specs.schema.with_schema_fragment.with_schema_fragment]).
        context_arguments: Arguments that build this call's context, for a spec
            whose provider or check reads its scope off a view: a
            [`ContextArguments`][django_service_specs.specs.context_arguments.ContextArguments].
            Part of ``parameters()``, ahead of every other, and never handed to
            a check, a provider or the service. ``None``, the default, leaves the
            call's context the transport's own dict. Declared
            here alone: a nested selector declaring its own is refused.
        allow_impersonation: Whether the spec may be run by someone logged in as
            another, an
            [`Impersonating`][django_service_specs.types.impersonating.Impersonating].
            ``True``, the default, leaves it to the project's policy; ``False``
            refuses the call as ``NotPermitted`` once the policy has allowed it,
            for what only the person themselves may do: a password, a payment, a
            consent. Declared here alone: ``False`` on a nested selector is
            refused.
    """

    service: Callable[..., Any]
    permissions: Sequence[PermissionCheck] | None = None
    reads: Parameters = field(default_factory=Parameters)
    shapes: Parameters = field(default_factory=Parameters)
    partial: bool = False
    many: bool = False
    many_argument: str = _DEFAULT_MANY_ARGUMENT
    many_min_length: int | None = None
    many_max_length: int | None = None
    validator: Validator | None = None
    instance_selector_spec: SelectorSpec | None = None
    collection_selector_spec: SelectorSpec | None = None
    output_selector_spec: SelectorSpec | None = None
    presenter: Presenter | None = None
    allow_none: bool = False
    returns_many: bool = False
    affordances: Sequence[Affordance] | None = None
    atomic: bool = True
    idempotent: bool | None = None
    preconditions: Sequence[Callable[..., None]] | None = None
    kwargs: Callable[..., Mapping[str, Any]] | None = None
    input_data: Callable[..., Mapping[str, Any]] | None = None
    progress_reporter: Callable[..., Any] | None = None
    metadata: Mapping[str, Any] | None = None
    context_arguments: ContextArguments | None = None
    allow_impersonation: bool = True

    def __post_init__(self) -> None:
        # Never awaited, so an ``async def`` one would hand dispatch a coroutine.
        label = "ServiceSpec"
        check_callable(self.service, label=f"{label}.service")
        object.__setattr__(self, "permissions", check_permissions(self.permissions, label=label))
        if self.validator is not None and not isinstance(self.validator, Validator):
            raise ImproperlyConfigured(
                f"{label}.validator is {describe(self.validator)}, which is not a Validator "
                "instance. Wrap the declaration in an adapter, such as DataclassValidator(...)."
            )
        if self.validator is not None:
            for method in _VALIDATOR_METHODS:
                check_callable(
                    getattr(self.validator, method), label=f"{label}.validator.{method}", sync=True
                )
        _check_partial(self)
        _check_selector(self.instance_selector_spec, SelectorKind.RETRIEVE, "instance")
        _check_selector(self.collection_selector_spec, SelectorKind.LIST, "collection")
        if self.instance_selector_spec is not None and self.collection_selector_spec is not None:
            raise ImproperlyConfigured(
                f"{label} declares both an instance and a collection selector; an "
                "operation acts on one row or on a collection of them, not both."
            )
        if self.output_selector_spec is not None and not isinstance(
            self.output_selector_spec, SelectorSpec
        ):
            raise ImproperlyConfigured(f"{label}.output_selector_spec must be a SelectorSpec.")
        check_presenter(self.presenter, label=label)
        if (
            self.presenter is not None
            and self.output_selector_spec is not None
            and self.output_selector_spec.presenter is not None
        ):
            raise ImproperlyConfigured(
                f"{label} declares a presenter and so does its output selector. One "
                "value is presented once; keep the one that describes what is returned."
            )
        _check_many(self)
        _check_returns_many(self)
        object.__setattr__(self, "affordances", _check_affordances(self))
        _check_reads(self)
        _check_shapes(self)
        _check_nested(self)
        check_providers(self, ("kwargs", "input_data", "progress_reporter"), label=label)
        if self.input_data is not None and self.validator is None:
            raise ImproperlyConfigured(
                f"{label}.input_data merges over the Validator's arguments, and this {label} "
                "has no validator, so it would reach nothing: the service is handed none of "
                "it. Declare a validator, or use kwargs for a value the service reads."
            )
        _check_reach(self, _read_seats(self))
        object.__setattr__(
            self, "preconditions", check_preconditions(self.preconditions, label=label)
        )
        check_metadata(self.metadata, label=label)
        check_allow_impersonation(self.allow_impersonation, label=label)
        beside = _beside_the_target(self) + self.shapes
        if self.many:
            beside += Parameters.of(_the_list(self))
        check_context_arguments(self.context_arguments, beside, label=label)
        warn_untyped_provider(
            self.service,
            self.kwargs,
            self.reads,
            label=f"{label}.kwargs",
            also_takes=self.input_data,
        )

    def derive(self, **changes: object) -> Self:
        """A new spec of this class with the named fields replaced, and every other one this spec's.

        Built through the constructor, so every check a fresh declaration
        passes runs again on the result, the combinations included: a change
        that is valid alone and refused beside the fields it keeps is refused
        here. The spec it is called on is never changed, and the fields not
        named are the same objects, not copies.

        A field is replaced, never extended: ``reads=`` is the new spec's whole
        ``reads``. Name the base's value to keep it and add to it,
        ``reads=base.reads + Parameters.of(...)``.

        It never raises an
        [`UntypedProviderWarning`][django_service_specs.specs.untyped_provider_warning.UntypedProviderWarning]
        or an
        [`UntypedProviderOverwriteWarning`][django_service_specs.specs.untyped_provider_overwrite_warning.UntypedProviderOverwriteWarning]:
        the spec it derives from was warned of where its author declared it,
        and a transport deriving its own variant would otherwise repeat that
        warning at a line in the standard library.

        The result is another spec, by identity: a
        [`Grant`][django_service_specs.dispatch.grant.Grant] minted for this
        one does not cover it.

        Raises:
            TypeError: a name in ``changes`` is not one of the spec's own
                fields, such as a method's name or a private field's.
            ImproperlyConfigured: the result is refused as a fresh declaration
                with the same fields would be.
        """
        check_changes(fields(self), changes, label=type(self).__name__)
        with deriving():
            return replace(self, **changes)

    def target_selector_spec(self) -> SelectorSpec | None:
        """The selector resolving what the service acts on, if it declares one."""
        return self.instance_selector_spec or self.collection_selector_spec

    def link_reads(self) -> tuple[str, ...]:
        """The reads a link to this spec from a row may bind.

        Its ``context_arguments``, the target selector's ``reads`` and this
        spec's own, less each read its ``kwargs`` is annotated to fill. Which
        of them a caller must send is the shape check's to say
        ([`provider_reached`][django_service_specs.dispatch.provider_reached.provider_reached]).
        Validator fields never bind: they may need the app registry.
        """
        names = [param.name for param in context_parameters(self)]
        target = self.target_selector_spec()
        for seat, provider in (
            ((target.reads, target.kwargs) if target is not None else ((), None)),
            (self.reads, self.kwargs),
        ):
            keys = provider_keys(provider)
            names.extend(read.name for read in seat if keys is None or read.name not in keys.filled)
        return tuple(names)

    def as_kernel_spec(self) -> Self:
        """This spec, as its own compiled form.

        What makes a spec a
        [`SpecSource`][django_service_specs.specs.spec_source.SpecSource] like
        any declaration of another library's, and how
        [`kernel_spec`][django_service_specs.specs.kernel_spec.kernel_spec]
        tells the two apart: a spec compiles to itself, and is never cached.
        """
        return self

    def parameters(self, *, call_context: dict[str, Any] | None = None) -> Parameters:
        """Everything this spec takes: its ``context_arguments``, its target selector's reads, its
        own, its shapes, then its Validator's.

        On a ``many`` spec the Validator's parameters are each row's, so the
        top level is the spec's ``reads``, its ``shapes`` and then the list itself: a
        required array under ``many_argument`` whose rows are the Validator's
        parameters. A row's field is no top-level argument, so it may share a
        read's name.

        Assembled on every call rather than at construction, because a
        Validator reading a model-backed declaration may need the app registry,
        and specs are commonly built at import time. A name two sources declare
        is refused here, as are one dispatch seeds itself and a top-level
        Validator field named ``request`` or ``view``, the call's own; the three
        that need no Validator, the target's reads, the spec's and its shapes,
        were refused at construction already. So a mount asking for these where
        it registers the spec, as ``check_seeds`` and ``check_sources`` do,
        refuses there what a call would.

        ``call_context`` is the call's dict when a call asks, and ``None``
        when a reader outside one does, unless a transport describing the spec
        hands a stamped dict with no call under way; it is handed on to a
        Validator whose ``parameters`` declares the keyword (see
        ``Validator.parameters``).
        """
        own = (
            validator_parameters(self.validator, call_context=call_context)
            if self.validator is not None
            else Parameters()
        )
        _check_reach(self, _read_seats(self))
        if self.many:
            own = Parameters.of(_the_list(self, items=own))
        else:
            check_call_seeds(own, label="ServiceSpec.validator", reflected_seated=False)
        assembled = _beside_the_target(self) + self.shapes + own
        if self.context_arguments is not None:
            assembled = self.context_arguments.parameters + assembled
        return check_reserved(assembled, label="ServiceSpec.validator")

    def presenter_for_output(self) -> Presenter | None:
        """The presenter the dispatch value renders with: this spec's or its output selector's."""
        if self.presenter is not None:
            return self.presenter
        out = self.output_selector_spec
        return out.presenter if out is not None else None

    def output(self) -> Output | None:
        """What this spec returns, as its presenter declares it, or ``None``."""
        presenter = self.presenter_for_output()
        return presenter.output() if presenter is not None else None


def _beside_the_target(spec: ServiceSpec) -> Parameters:
    """The target selector's reads, then the spec's own: the half known at construction."""
    target = spec.target_selector_spec()
    return (target.parameters() if target is not None else Parameters()) + spec.reads


def _the_list(spec: ServiceSpec, *, items: Parameters | None = None) -> Parameter:
    """A ``many`` spec's list: required, bounded as declared, each element a row of ``items``."""
    return Parameter(
        spec.many_argument,
        "array",
        required=True,
        items=items,
        min_length=spec.many_min_length,
        max_length=spec.many_max_length,
    )


def _check_many(spec: ServiceSpec) -> None:
    """Refuse a ``many_argument`` no caller could send, and a ``many`` spec nothing could run."""
    name: Any = spec.many_argument
    if not isinstance(name, str) or _IDENTIFIER.fullmatch(name) is None:
        raise ImproperlyConfigured(
            f"ServiceSpec.many_argument must be an ASCII identifier; got {name!r}. It is the "
            "name a caller sends a many spec's list of rows under."
        )
    if not spec.many:
        if name != _DEFAULT_MANY_ARGUMENT:
            raise ImproperlyConfigured(
                f"ServiceSpec declares many_argument={name!r} without many=True. It names "
                "the argument a list of rows travels under, and this spec takes no list; "
                "set many=True or remove it."
            )
        for field_name in ("many_min_length", "many_max_length"):
            length = getattr(spec, field_name)
            if length is not None:
                raise ImproperlyConfigured(
                    f"ServiceSpec declares {field_name}={length!r} without many=True. It bounds "
                    "the list of rows a many call carries, and this spec takes no list; set "
                    "many=True or remove it."
                )
        return
    if spec.validator is None:
        raise ImproperlyConfigured(
            "ServiceSpec declares many=True with no validator. Each row is validated by "
            "the spec's Validator, which also declares what a row is; declare one."
        )
    if spec.instance_selector_spec is not None:
        raise ImproperlyConfigured(
            "ServiceSpec declares an instance_selector_spec with many=True. A list of rows "
            "edits no single row, so dispatch would never run the lookup; declare the set the "
            "rows edit as a collection_selector_spec, or drop many=True."
        )
    try:
        the_list = _the_list(spec)
    except ImproperlyConfigured as refused:
        raise ImproperlyConfigured(
            "ServiceSpec.many_min_length and many_max_length bound the list under "
            f"ServiceSpec.many_argument, which takes no such bound: {refused}"
        ) from refused
    check_reserved(spec.reads + Parameters.of(the_list), label="ServiceSpec.many_argument")


def _check_returns_many(spec: ServiceSpec) -> None:
    """Refuse ``returns_many`` beside a declaration that already decides what is presented."""
    if spec.returns_many and spec.output_selector_spec is not None:
        instead = (
            "remove returns_many; without the output selector, many presents the service's "
            "own return as a list already."
            if spec.many
            else "remove returns_many, or remove the output selector to present the "
            "service's own return as a list."
        )
        raise ImproperlyConfigured(
            "ServiceSpec declares returns_many=True beside an output_selector_spec. The "
            "output selector's kind decides what is presented, and a LIST re-read presents "
            f"rows already; {instead}"
        )
    if spec.returns_many and spec.many:
        raise ImproperlyConfigured(
            "ServiceSpec declares returns_many=True with many=True. A many spec with no "
            "output selector already presents what its service returns as a list; remove "
            "returns_many."
        )


def _check_partial(spec: ServiceSpec) -> None:
    """Refuse ``partial`` with no Validator, or one that builds every field."""
    if not spec.partial:
        return
    validator = spec.validator
    service = callable_name(spec.service)
    if validator is None:
        raise ImproperlyConfigured(
            f"ServiceSpec for {service} declares partial=True with no validator. partial "
            "lets a call leave out the Validator's parameters, and with no Validator there "
            "are none, so it would change nothing: declare a validator, or drop partial."
        )
    if not validator.supports_partial:
        raise ImproperlyConfigured(
            f"ServiceSpec for {service} declares partial=True with a "
            f"{type(validator).__qualname__}, which cannot validate a partial call: it "
            "builds every field, and a partial call may leave any out. A partial call needs "
            "a Validator that can bind only what was sent, such as FormValidator, or a "
            "custom one; drop partial, or change the validator."
        )


def _check_reads(spec: ServiceSpec) -> None:
    """Refuse ``reads`` that are not Parameters, name a seed, or repeat the target's."""
    if not isinstance(spec.reads, Parameters):
        raise ImproperlyConfigured("ServiceSpec.reads must be Parameters.")
    check_reserved(spec.reads, label="ServiceSpec.reads")
    check_call_seeds(spec.reads, label="ServiceSpec.reads", reflected_seated=True)
    target = spec.target_selector_spec()
    if target is not None:
        check_call_seeds(target.reads, label=f"{_target_label(spec)}.reads", reflected_seated=True)
    _beside_the_target(spec)


def _check_shapes(spec: ServiceSpec) -> None:
    """Refuse ``shapes`` that are not Parameters, name a seed, or repeat a read or the list."""
    if not isinstance(spec.shapes, Parameters):
        raise ImproperlyConfigured("ServiceSpec.shapes must be Parameters.")
    check_reserved(spec.shapes, label="ServiceSpec.shapes")
    check_call_seeds(spec.shapes, label="ServiceSpec.shapes", reflected_seated=False)
    beside = _beside_the_target(spec) + spec.shapes
    if spec.many:
        beside + Parameters.of(_the_list(spec))


class _Seat(NamedTuple):
    """Where parameters are declared, what declares them, the one provider whose values reach
    them, if any, and the providers whose key may share a name there and is no fill."""

    where: str
    declared: Parameters
    reaching: str | None
    callers_list: bool = False
    shared: frozenset[str] = frozenset()


def _read_seats(spec: ServiceSpec) -> list[_Seat]:
    """The seats known at construction: reads, the target selector's, and shapes."""
    seats: list[_Seat] = [
        _Seat("ServiceSpec.reads", spec.reads, "ServiceSpec.kwargs", shared=_namesakes(spec)),
        _Seat("ServiceSpec.shapes", spec.shapes, None),
    ]
    if spec.many:
        seats.append(
            _Seat(
                "ServiceSpec.many_argument",
                Parameters.of(_the_list(spec)),
                None,
                callers_list=True,
            )
        )
    target = spec.target_selector_spec()
    if target is not None:
        label = _target_label(spec)
        seats.append(_Seat(f"{label}.reads", target.reads, f"{label}.kwargs"))
    return seats


def _namesakes(spec: ServiceSpec) -> frozenset[str]:
    """The target selector's ``kwargs``, if any, whose key on a read here is a namesake."""
    target = spec.target_selector_spec()
    return frozenset() if target is None else frozenset({f"{_target_label(spec)}.kwargs"})


def _target_label(spec: ServiceSpec) -> str:
    role = "instance" if spec.instance_selector_spec is not None else "collection"
    return f"ServiceSpec.{role}_selector_spec"


def _check_reach(spec: ServiceSpec, seats: list[_Seat]) -> None:
    """Refuse a typed provider annotated to fill a parameter it never reaches and may not share."""
    target = spec.target_selector_spec()
    providers: list[tuple[str, Callable[..., Any] | None]] = [
        ("ServiceSpec.kwargs", spec.kwargs),
        ("ServiceSpec.input_data", spec.input_data),
    ]
    if target is not None:
        providers.append((f"{_target_label(spec)}.kwargs", target.kwargs))
    for name, provider in providers:
        keys = provider_keys(provider)
        if keys is None:
            continue
        for where, declared, reaching, callers_list, shared in seats:
            held = keys.filled | keys.declinable if callers_list else keys.filled
            stray = sorted(held & declared.names())
            if stray and name != reaching and name not in shared:
                if reaching is not None:
                    remedy = f"Only {reaching} fills {where}; fill the key there, or rename it."
                elif callers_list:
                    remedy = (
                        f"No provider fills {where}, which is the caller's list; rename the "
                        "key or the many_argument."
                    )
                else:
                    remedy = (
                        f"No provider fills {where}, whose values reach only the presenter; "
                        "rename the key."
                    )
                raise ImproperlyConfigured(
                    f"{name} is annotated to fill {stray}, which {where} declares, and its "
                    f"values never reach {where}, so dispatch would still demand {stray} of "
                    f"the caller. {remedy}"
                )


def _check_nested(spec: ServiceSpec) -> None:
    """Refuse a nested selector declaring what dispatch never runs for it."""
    for role in ("instance", "collection", "output"):
        nested: SelectorSpec | None = getattr(spec, f"{role}_selector_spec")
        if nested is None:
            continue
        label = f"ServiceSpec.{role}_selector_spec"
        if nested.permissions is not None:
            raise ImproperlyConfigured(
                f"{label} declares permissions, which a nested selector never asks: the spec "
                "being dispatched is what authorizes. Declare them on this ServiceSpec, and drop "
                "them from the nested selector, or nest spec.derive(permissions=None) to reuse "
                "a selector spec that is also registered or dispatched on its own."
            )
        if nested.preconditions is not None:
            raise ImproperlyConfigured(
                f"{label} declares preconditions, which are never run on a nested selector. "
                "Declare them on this ServiceSpec, whose pool carries the resolved target."
            )
        if nested.shapes:
            raise ImproperlyConfigured(
                f"{label} declares shapes, which a nested selector's call never carries: this "
                "ServiceSpec's call is the one presented. Declare them on this ServiceSpec, "
                "whose presenter is handed them, its output selector's included, and nest "
                "spec.derive(shapes=Parameters()) to reuse a selector spec declaring its own."
            )
        if nested.context_arguments is not None:
            raise ImproperlyConfigured(
                f"{label} declares context_arguments, which a nested selector's call never "
                "carries: this ServiceSpec's call is the one whose context they build. Declare "
                "them on this ServiceSpec, and nest spec.derive(context_arguments=None)."
            )
        if not nested.allow_impersonation:
            raise ImproperlyConfigured(
                f"{label} declares allow_impersonation=False, which a nested selector's call never "
                "reads: this ServiceSpec's call is the one refused. Declare it on this "
                "ServiceSpec, and nest spec.derive(allow_impersonation=True)."
            )
        if nested.progress_reporter is not None:
            raise ImproperlyConfigured(
                f"{label} declares a progress_reporter, which is never run on a nested "
                "selector. Declare it on this ServiceSpec, whose service is the run."
            )
        if role == "output" and nested.kwargs is not None:
            raise ImproperlyConfigured(
                f"{label} declares kwargs, which an output selector never runs: it re-reads "
                "the service's result. Read what it needs from ``result`` or a pool seed."
            )


def _check_selector(spec: SelectorSpec | None, kind: SelectorKind, role: str) -> None:
    if spec is None:
        return
    if not isinstance(spec, SelectorSpec):
        raise ImproperlyConfigured(f"ServiceSpec.{role}_selector_spec must be a SelectorSpec.")
    if spec.kind is not kind:
        raise ImproperlyConfigured(
            f"ServiceSpec.{role}_selector_spec is a {spec.kind.name}; it must be a {kind.name}."
        )


def _check_affordances(spec: ServiceSpec) -> tuple[Affordance, ...] | None:
    """Refuse an ``affordances`` declaration that could never be honoured, and normalize it."""
    affordances: Any = spec.affordances
    if affordances is None:
        return None
    if not isinstance(affordances, Sequence):
        raise ImproperlyConfigured(
            "ServiceSpec.affordances takes a sequence of Affordance declarations; got "
            f"{type(affordances).__name__}. Wrap a single one in a list: affordances=[...]."
        )
    declared = tuple(affordances)
    codes: set[str] = set()
    for index, affordance in enumerate(declared):
        if not isinstance(affordance, Affordance):
            raise ImproperlyConfigured(
                f"ServiceSpec.affordances[{index}] must be an Affordance; got "
                f"{type(affordance).__name__}."
            )
        if affordance.code in codes:
            raise ImproperlyConfigured(
                f"ServiceSpec.affordances declares the code {affordance.code!r} twice. A "
                "code is how a client tells one refusal from another, so each must be "
                "unique within a spec."
            )
        codes.add(affordance.code)
        if is_row_condition(affordance.when) and (
            spec.collection_selector_spec is not None or spec.many
        ):
            what = (
                "a list of rows (many=True)"
                if spec.many
                else "a collection (a collection_selector_spec)"
            )
            raise ImproperlyConfigured(
                f"ServiceSpec.affordances[{index}] ({affordance.code!r}) is a condition on "
                f"the row, and this spec operates on {what} with no single row to evaluate "
                "it against. Declare it on the per-row operation, or express a rule about "
                "the rows in the service."
            )
    return declared

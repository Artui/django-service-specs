from __future__ import annotations

import functools
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db.models import QuerySet

from django_service_specs import (
    DEFAULT_POOL_SEEDS,
    DEFAULT_PRINCIPAL_RESOLVERS,
    TRANSPORT_KEY,
    ActingFor,
    AnyOf,
    DataclassPresenter,
    DataclassValidator,
    DispatchResult,
    FormValidator,
    Grant,
    Impersonating,
    InvalidArguments,
    NoneOf,
    NotPermitted,
    Parameter,
    Parameters,
    PermissionCheck,
    PoolSeeds,
    PrincipalUnavailable,
    ProgressReporter,
    SelectorKind,
    SelectorSpec,
    ServerArguments,
    ServiceSpec,
    apply_server_arguments,
    authorize,
    authorize_without_arguments,
    bind_arguments,
    build_call_context,
    call_transport,
    check_call,
    check_seeds,
    check_server_arguments,
    checks_read_arguments,
    dispatch,
    form_keywords,
    present,
    resolve_acting_for,
    resolve_impersonating,
    resolve_seeds,
    resolve_target,
    seeded_pool,
    unreceived_fields,
)
from docs.examples.declaring import IsSignedIn, NoteRow, list_notes_spec
from docs.examples.declaring_writes import add_notes_spec
from docs.examples.quickstart import Rename, rename_note_spec
from tests.dispatch_app.models import Note


# --8<-- [start:list]
def list_notes(user: Any) -> list[dict[str, Any]]:
    result = dispatch(list_notes_spec, principal=user, arguments={"ordering": "-title"})
    return present(list_notes_spec, result)


# --8<-- [end:list]


# --8<-- [start:retrieve]
note_spec = SelectorSpec(
    kind=SelectorKind.RETRIEVE,
    selector=lambda *, user, pk: Note.objects.filter(owner=user, pk=pk),
    permissions=[IsSignedIn()],
    reads=Parameters.of(Parameter("pk", "integer", required=True)),
    presenter=DataclassPresenter(NoteRow),
)


def show_note(user: Any, pk: int) -> tuple[int, Any]:
    result = dispatch(note_spec, principal=user, arguments={"pk": pk})
    if result.kind == "not_found":
        return 404, {"detail": "Not found."}
    return 200, present(note_spec, result)


# --8<-- [end:retrieve]


# --8<-- [start:grant]
def rename_from_a_view(user: Any, arguments: dict[str, Any]) -> DispatchResult:
    grant = Grant(spec=rename_note_spec, principal=user)
    return dispatch(rename_note_spec, principal=user, arguments=arguments, grant=grant)


# --8<-- [end:grant]


# --8<-- [start:arguments_channel]
class NotLocked(PermissionCheck):
    message = "That note is locked."

    def __init__(self, *locked: int) -> None:
        self.locked = frozenset(locked)

    def has_permission(
        self, principal: Any, spec: Any, *, arguments: Mapping[str, Any] | None = None
    ) -> bool:
        if arguments is None:
            return False
        return arguments.get("pk") not in self.locked


lockable_note_spec = SelectorSpec(
    kind=SelectorKind.RETRIEVE,
    selector=lambda *, user, pk: Note.objects.filter(owner=user, pk=pk),
    permissions=[IsSignedIn(), NotLocked(7)],
    reads=Parameters.of(Parameter("pk", "integer", required=True)),
)


# --8<-- [end:arguments_channel]


# --8<-- [start:wrapped_rule]
class Locks:
    def __init__(self, *locked: int) -> None:
        self.locked = frozenset(locked)

    def allow(
        self, principal: Any, spec: Any, *, arguments: Mapping[str, Any] | None = None
    ) -> bool:
        return arguments is not None and arguments.get("pk") not in self.locked


locks = Locks(7)


class PassesLocks(PermissionCheck):
    @functools.wraps(locks.allow)
    def has_permission(self, *asked: Any, **handed: Any) -> bool:
        return locks.allow(*asked, **handed)


shared_lock_note_spec = lockable_note_spec.derive(permissions=[IsSignedIn(), PassesLocks()])


# --8<-- [end:wrapped_rule]


# --8<-- [start:wrapped_rule_own_value]
class UnlessLocked(PermissionCheck):
    def __init__(self, pk: int) -> None:
        self.pk = pk

    @functools.wraps(locks.allow)
    def has_permission(
        self, *asked: Any, arguments: Mapping[str, Any] | None = None, **handed: Any
    ) -> bool:
        return locks.allow(*asked, arguments={"pk": self.pk}, **handed)


# --8<-- [end:wrapped_rule_own_value]


# --8<-- [start:combinators]
class OwnsTheNote(PermissionCheck):
    def has_permission(self, principal: Any, spec: Any) -> bool:
        return principal.is_authenticated

    def has_object_permission(self, principal: Any, spec: Any, target: Any) -> bool:
        return target.owner_id == principal.pk


class IsStaff(PermissionCheck):
    def has_permission(self, principal: Any, spec: Any) -> bool:
        return principal.is_staff


class IsSuspended(PermissionCheck):
    def __init__(self, *usernames: str) -> None:
        self.usernames = frozenset(usernames)

    def has_permission(self, principal: Any, spec: Any) -> bool:
        return principal.username in self.usernames


open_note_spec = SelectorSpec(
    kind=SelectorKind.RETRIEVE,
    selector=lambda *, pk: Note.objects.filter(pk=pk),
    permissions=[
        # Its owner, or anyone on staff. At the row question a check counts
        # only where it passes the class-level one too: IsStaff allows every
        # row, but only for staff, so a signed-in stranger is refused the row.
        AnyOf(OwnsTheNote(), IsStaff(), message="Only its owner or staff may open a note."),
        NoneOf(IsSuspended("mallory"), message="Suspended accounts may open nothing."),
    ],
    reads=Parameters.of(Parameter("pk", "integer", required=True)),
)


# --8<-- [end:combinators]


# --8<-- [start:overlays]
def stamp(*, title: str, source: str, channel: str) -> str:
    return f"{title} via {source} on {channel}"


stamp_spec = ServiceSpec(
    service=stamp,
    permissions=[IsSignedIn()],
    validator=DataclassValidator(Rename),
    kwargs=lambda: {"channel": "api"},  # the spec's own provider
)


def stamp_from_a_view(user: Any, arguments: dict[str, Any]) -> DispatchResult:
    # What the view's per-request hook resolved, beneath the spec's provider.
    return dispatch(
        stamp_spec,
        principal=user,
        arguments=arguments,
        extra_kwargs={"source": "web", "channel": "web"},
    )


# --8<-- [end:overlays]


# --8<-- [start:bind]
def bind_rename(user: Any, note: Note, arguments: dict[str, Any]) -> dict[str, Any]:
    return bind_arguments(rename_note_spec, arguments, principal=user, target=note)


# --8<-- [end:bind]


# --8<-- [start:check_call]
def enqueue_rename(user: Any, arguments: dict[str, Any], queue: list[Any]) -> None:
    check_call(rename_note_spec, principal=user, arguments=arguments)
    queue.append((user.pk, arguments))


# --8<-- [end:check_call]


# --8<-- [start:after_authorize]
def spend_a_call_on_the_admitted(
    user: Any, arguments: dict[str, Any], charge: Callable[[], None]
) -> dict[str, Any]:
    try:
        checked, _ = check_call(add_notes_spec, principal=user, arguments=arguments)
    except InvalidArguments as refused:
        if refused.after_authorize:
            charge()
        return refused.detail
    charge()
    return checked


# --8<-- [end:after_authorize]


# --8<-- [start:rows_pending]
def import_notes(user: Any, read_rows: Callable[[], list[dict[str, Any]]]) -> list[Any]:
    call: dict[str, Any] = {"principal": user, "call_context": {}}
    checked = check_call(add_notes_spec, arguments={}, rows_pending=True, **call)
    arguments, grant = checked
    result = dispatch(
        add_notes_spec,
        arguments={**arguments, "items": read_rows()},
        grant=grant,
        seeds=checked.seeds,
        **call,
    )
    return result.value


# --8<-- [end:rows_pending]


# --8<-- [start:checks_read_arguments]
class OwnsTheNamedNote(PermissionCheck):
    def has_permission(self, principal: Any, spec: Any, *, arguments: Any) -> bool:
        # Decided by what the call names, so it is asked with the call's arguments.
        return Note.objects.filter(owner=principal, pk=arguments["pk"]).exists()


owned_note_spec = SelectorSpec(
    kind=SelectorKind.RETRIEVE,
    selector=lambda *, user, pk: Note.objects.filter(owner=user, pk=pk),
    permissions=[OwnsTheNamedNote()],
    reads=Parameters.of(Parameter("pk", "integer", required=True)),
)


def listed_before_any_call(specs: list[SelectorSpec]) -> list[SelectorSpec]:
    return [spec for spec in specs if not checks_read_arguments(spec)]


# --8<-- [end:checks_read_arguments]


# --8<-- [start:authorize_without_arguments]
class UnderQuota(PermissionCheck):
    def has_permission(self, principal: Any, spec: Any) -> bool:
        return principal.is_authenticated

    def has_scope_permission(self, principal: Any, spec: Any, scope: Any) -> bool:
        # A create's scope is nothing (None): may one more note be made?
        return Note.objects.filter(owner=principal).count() < 3


def add_untitled_note(*, user: Any) -> Note:
    return Note.objects.create(owner=user, title="Untitled")


add_note_spec = ServiceSpec(service=add_untitled_note, permissions=[UnderQuota()])


def offered_to(principal: Any, specs: list[Any]) -> list[Any]:
    offered = []
    for spec in specs:
        if not checks_read_arguments(spec):
            try:
                authorize_without_arguments(spec, principal, pool_seeds=DEFAULT_POOL_SEEDS)
            except (NotPermitted, PrincipalUnavailable):
                continue
        offered.append(spec)
    return offered


# --8<-- [end:authorize_without_arguments]


# --8<-- [start:check_seeds]
class ToolRegistry:
    """A transport's registry: a declaration its mount cannot hold is refused at registration."""

    def __init__(self, pool_seeds: PoolSeeds = DEFAULT_POOL_SEEDS) -> None:
        self.pool_seeds = pool_seeds
        self.tools: dict[str, ServiceSpec | SelectorSpec] = {}

    def register(self, name: str, spec: ServiceSpec | SelectorSpec) -> None:
        # The mount's own seeds: a keyword one mount fills, another leaves unfilled.
        check_seeds(spec, pool_seeds=self.pool_seeds)
        self.tools[name] = spec


def tenant_name(*, tenant: str) -> str:
    return tenant


tenant_name_spec = ServiceSpec(service=tenant_name, permissions=[IsSignedIn()])


def notes_by_pk(*, user: Any, pks: list[int]) -> QuerySet[Note]:
    return Note.objects.filter(owner=user, pk__in=pks)


# Refused: an array with no items takes any element, so a query string's
# ``?pks=1,3`` would hand ``notes_by_pk`` the strings "1" and "3".
any_pks_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=notes_by_pk,
    permissions=[IsSignedIn()],
    reads=Parameters.of(Parameter("pks", "array", required=True)),
)
# Registered: the declared element is what the shape check holds each one to.
integer_pks_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=notes_by_pk,
    permissions=[IsSignedIn()],
    reads=Parameters.of(Parameter("pks", "array", required=True, items="integer")),
)
# --8<-- [end:check_seeds]


# --8<-- [start:unreceived_fields]
class AdvertisingToolRegistry(ToolRegistry):
    """A registry whose tools advertise every field, so a field nobody reads is refused too."""

    def register(self, name: str, spec: ServiceSpec | SelectorSpec) -> None:
        unreceived = unreceived_fields(spec, pool_seeds=self.pool_seeds)
        if unreceived:
            raise ImproperlyConfigured(
                f"{name} would advertise {sorted(unreceived)}, which its service never reads."
            )
        super().register(name, spec)


@dataclass
class Retitle:
    title: str
    note: str = ""


def retitle(*, title: str) -> str:
    return title


retitle_spec = ServiceSpec(
    service=retitle, permissions=[IsSignedIn()], validator=DataclassValidator(Retitle)
)
# --8<-- [end:unreceived_fields]


# --8<-- [start:server_arguments]
def notes_by(*, author_pk: int, search: str = "", ordering: str = "title") -> QuerySet[Note]:
    return Note.objects.filter(owner_id=author_pk, title__icontains=search).order_by(ordering)


notes_by_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=notes_by,
    permissions=[IsSignedIn()],
    reads=Parameters.of(
        Parameter("author_pk", "integer", required=True),
        Parameter("search", "string"),
        Parameter("ordering", "string", choices=["title", "-title"], default="title"),
    ),
)


def notes_tool(user: Any) -> Callable[[Mapping[str, Any]], DispatchResult]:
    # The signed-in user's own notes, in the server's order: neither name is the caller's.
    server = ServerArguments(values={"author_pk": user.pk}, withheld=frozenset({"ordering"}))
    check_server_arguments(notes_by_spec, server)

    def call(arguments: Mapping[str, Any]) -> DispatchResult:
        context: dict[str, Any] = {}  # this call's, handed to the binding and to dispatch alike
        applied = apply_server_arguments(notes_by_spec, arguments, server, call_context=context)
        return dispatch(notes_by_spec, principal=user, arguments=applied, call_context=context)

    return call


def offered(schema: Mapping[str, Any], server: ServerArguments) -> list[str]:
    # What a transport's own schema builder lists, less the server's names.
    return sorted(set(schema["properties"]) - server.names())


# --8<-- [end:server_arguments]


# --8<-- [start:withheld_path]
@dataclass
class Address:
    city: str
    verified: bool = False


@dataclass
class Move:
    address: Address


def move(*, data: Move) -> Move:
    return data


move_spec = ServiceSpec(
    service=move, permissions=[IsSignedIn()], validator=DataclassValidator(Move)
)
unverified = ServerArguments(withheld=frozenset({"address.verified"}))
check_server_arguments(move_spec, unverified)  # once, where the transport is built


def move_as_a_caller(user: Any, arguments: Mapping[str, Any]) -> DispatchResult:
    applied = apply_server_arguments(move_spec, arguments, unverified)
    return dispatch(move_spec, principal=user, arguments=applied)


# --8<-- [end:withheld_path]


# --8<-- [start:admit_check]
class InClub(PermissionCheck):
    """Admits a member of the club the route names, read from a seed."""

    message = "Members of this club only."

    def has_permission(self, principal: Any, spec: Any, *, club: str) -> bool:
        return principal.groups.filter(name=club).exists()


# --8<-- [end:admit_check]


# --8<-- [start:club_form]
class ClubNoteForm(forms.Form):
    title = forms.CharField()

    def __init__(self, *args: Any, club: str, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["title"].help_text = f"Posted to {club}."


def post_to_club(*, user: Any, title: str, club: str) -> Note:
    return Note.objects.create(owner=user, title=f"{club}: {title}")


club_note_spec = ServiceSpec(
    service=post_to_club,
    permissions=[InClub()],
    validator=FormValidator(ClubNoteForm, form_kwargs=lambda *, club: {"club": club}),
)


# --8<-- [end:club_form]


# --8<-- [start:admit]
def club_seeds(club: str) -> PoolSeeds:
    return DEFAULT_POOL_SEEDS.extend(club=lambda: club)


def club_note_page(user: Any, club: str, title: str | None = None) -> Any:
    pool_seeds = club_seeds(club)
    context: dict[str, Any] = {}
    seeds = resolve_seeds(
        club_note_spec, principal=user, pool_seeds=pool_seeds, call_context=context
    )
    # Before the form: a principal the class-level check refuses never sees it.
    grant = authorize(
        club_note_spec, user, seeds=seeds, pool_seeds=pool_seeds, call_context=context
    )
    if title is None:
        extra = form_keywords(club_note_spec, user, pool_seeds=pool_seeds, call_context=context)
        return ClubNoteForm(**extra)
    try:
        return dispatch(
            club_note_spec,
            principal=user,
            arguments={"title": title},
            pool_seeds=pool_seeds,
            grant=grant,
            seeds=seeds,
            call_context=context,
        )
    except InvalidArguments:
        extra = form_keywords(club_note_spec, user, pool_seeds=pool_seeds, call_context=context)
        return ClubNoteForm(data={"title": title}, **extra)


# --8<-- [end:admit]


# --8<-- [start:seeded_bind]
def check_club_note(user: Any, club: str, title: str) -> dict[str, Any]:
    pool_seeds = club_seeds(club)
    authorize(club_note_spec, user, pool_seeds=pool_seeds)
    return bind_arguments(club_note_spec, {"title": title}, principal=user, pool_seeds=pool_seeds)


# --8<-- [end:seeded_bind]


# --8<-- [start:resolve_target]
def rename_page(user: Any, pk: int, title: str | None = None) -> Any:
    context: dict[str, Any] = {}
    found = resolve_target(
        rename_note_spec, principal=user, arguments={"pk": pk}, call_context=context
    )
    if isinstance(found, DispatchResult):
        return None
    note, grant = found
    if title is None:
        return note
    result = dispatch(
        rename_note_spec,
        principal=user,
        arguments={"pk": pk, "title": title},
        target=note,
        grant=grant,
        seeds=found.seeds,
        call_context=context,
    )
    return present(rename_note_spec, result)


# --8<-- [end:resolve_target]


# --8<-- [start:checked_seeds]
def post_to_a_club_checked_first(user: Any, club: Callable[[], str], title: str) -> DispatchResult:
    pool_seeds = DEFAULT_POOL_SEEDS.extend(club=club)
    context: dict[str, Any] = {}
    checked = check_call(
        club_note_spec,
        principal=user,
        arguments={"title": title},
        pool_seeds=pool_seeds,
        call_context=context,
    )
    _, grant = checked
    return dispatch(
        club_note_spec,
        principal=user,
        arguments={"title": title},
        grant=grant,
        seeds=checked.seeds,
        pool_seeds=pool_seeds,
        call_context=context,
    )


# --8<-- [end:checked_seeds]


# --8<-- [start:seeds]
seeds = DEFAULT_POOL_SEEDS.extend(signature=lambda *, user: user.get_username())


def sign_note(*, user: Any, title: str, signature: str) -> Note:
    return Note.objects.create(owner=user, title=f"{title}, by {signature}")


sign_note_spec = ServiceSpec(
    service=sign_note,
    permissions=[IsSignedIn()],
    validator=DataclassValidator(Rename),
)


def create_signed_note(user: Any, title: str) -> DispatchResult:
    return dispatch(sign_note_spec, principal=user, arguments={"title": title}, pool_seeds=seeds)


# --8<-- [end:seeds]


# --8<-- [start:reflected_seed]
def notes_signed_by(*, user: Any, signature: str) -> QuerySet[Note]:
    return Note.objects.filter(owner=user, title__endswith=f", by {signature}")


# The read is marked reflected, so the registered ``signature`` seed fills it
# on every call: it is no argument of the call, and a caller naming it is
# refused as an unknown argument.
signed_notes_spec = SelectorSpec(
    kind=SelectorKind.LIST,
    selector=notes_signed_by,
    permissions=[IsSignedIn()],
    reads=Parameters.of(Parameter("signature", "string", required=True, reflected=True)),
)


def my_signed_notes(user: Any) -> DispatchResult:
    return dispatch(signed_notes_spec, principal=user, arguments={}, pool_seeds=seeds)


# --8<-- [end:reflected_seed]


# --8<-- [start:seed_named_field]
@dataclass
class Countersign:
    title: str
    signature: str  # the caller's own: validated into ``data``, never the pool


def countersign(*, user: Any, data: Countersign, signature: str) -> Note:
    # ``signature`` is the seed's, whatever the caller sent under that name.
    return Note.objects.create(
        owner=user, title=f"{data.title}, by {data.signature} for {signature}"
    )


countersign_spec = ServiceSpec(
    service=countersign,
    permissions=[IsSignedIn()],
    validator=DataclassValidator(Countersign),
)


def create_countersigned_note(user: Any, title: str, signature: str) -> DispatchResult:
    return dispatch(
        countersign_spec,
        principal=user,
        arguments={"title": title, "signature": signature},
        pool_seeds=seeds,
    )


# --8<-- [end:seed_named_field]


# --8<-- [start:seeded_pool]
# A seed registered under ``request``: what a service reads from the request, not
# the request itself.
request_seeds = DEFAULT_POOL_SEEDS.extend(request=lambda *, request: request.META["REMOTE_ADDR"])


def pool_for(user: Any, request: Any) -> dict[str, Any]:
    return seeded_pool(user=user, seeds=request_seeds, call_context={"request": request})


# --8<-- [end:seeded_pool]


# --8<-- [start:progress]
def retitle_all(*, user: Any, title: str, progress: ProgressReporter) -> int:
    notes = list(Note.objects.filter(owner=user).order_by("pk"))
    for done, note in enumerate(notes, start=1):
        note.title = title
        note.save(update_fields=["title"])
        progress(done, total=len(notes), message="retitling notes")
    return len(notes)


retitle_all_spec = ServiceSpec(
    service=retitle_all,
    permissions=[IsSignedIn()],
    validator=DataclassValidator(Rename),
)


def retitle_all_reporting(user: Any, title: str, report: ProgressReporter) -> int:
    # The transport's own reporter; with none, the service gets null_progress.
    result = dispatch(retitle_all_spec, principal=user, arguments={"title": title}, progress=report)
    return result.value


# --8<-- [end:progress]


# --8<-- [start:call_context]
class FromBackOffice(PermissionCheck):
    message = "Only the back office may archive a note."

    def has_permission(self, principal: Any, spec: Any, *, call_context: dict[str, Any]) -> bool:
        return call_context.get("client") == "back-office"


def archive_note(*, user: Any, pk: int, call_context: dict[str, Any]) -> Note:
    note = Note.objects.get(owner=user, pk=pk)
    note.archived = True
    note.save(update_fields=["archived"])
    # Left for whatever stage of the request comes next.
    call_context.setdefault("archived", []).append(note.pk)
    return note


archive_note_spec = ServiceSpec(
    service=archive_note,
    permissions=[IsSignedIn(), FromBackOffice()],
    reads=Parameters.of(Parameter("pk", "integer", required=True)),
)


def archive_from_back_office(user: Any, pk: int) -> dict[str, Any]:
    # One dict per request, created by the transport and filled as it likes.
    context: dict[str, Any] = {"client": "back-office"}
    dispatch(archive_note_spec, principal=user, arguments={"pk": pk}, call_context=context)
    return context


# --8<-- [end:call_context]


# --8<-- [start:call_transport]
def note_heading(*, user: Any, pk: int, call_context: dict[str, Any]) -> str:
    note = Note.objects.get(owner=user, pk=pk)
    if call_transport(call_context) == "agent":
        return note.title
    return f"Note: {note.title}"


note_heading_spec = ServiceSpec(
    service=note_heading,
    permissions=[IsSignedIn()],
    reads=Parameters.of(Parameter("pk", "integer", required=True)),
)


def heading_for_an_agent(user: Any, pk: int) -> tuple[str, dict[str, Any]]:
    context: dict[str, Any] = {"client": "back-office"}
    context[TRANSPORT_KEY] = "agent"
    result = dispatch(note_heading_spec, principal=user, arguments={"pk": pk}, call_context=context)
    return result.value, context


# --8<-- [end:call_transport]


# --8<-- [start:build_call_context]
def heading_for_a_tool_call(
    user: Any, pk: int, run_context: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    context = build_call_context("agent", base=run_context, action="note_heading")
    result = dispatch(note_heading_spec, principal=user, arguments={"pk": pk}, call_context=context)
    return result.value, context


# --8<-- [end:build_call_context]


# --8<-- [start:chain_owner]
def notes_of(*, user: Any) -> QuerySet[Note]:
    owner = user.chain[-1] if isinstance(user, ActingFor) else user
    return Note.objects.filter(owner=owner)


# --8<-- [end:chain_owner]


# --8<-- [start:chain_off_http]
def client_by_name(name: str) -> Any:
    return get_user_model().objects.get(username=name)


resolvers = DEFAULT_PRINCIPAL_RESOLVERS.extend(client=client_by_name)


def run_queued(spec: Any, pairs: list[Any], arguments: dict[str, Any]) -> DispatchResult:
    chain = resolve_acting_for(pairs, principal_resolvers=resolvers)
    return dispatch(spec, principal=chain, arguments=arguments)


# --8<-- [end:chain_off_http]


# --8<-- [start:may_impersonate]
def may_impersonate(actor: Any, subject: Any) -> bool:
    return (
        actor.has_perm("support.impersonate")
        and actor != subject
        and not subject.is_superuser
        and not subject.is_staff
    )


# --8<-- [end:may_impersonate]


# --8<-- [start:impersonate]
def titles_as(actor: Any, subject: Any) -> list[str]:
    principal = Impersonating(actor=actor, subject=subject)
    result = dispatch(list_notes_spec, principal=principal, arguments={})
    return [note.title for note in result.value]


# --8<-- [end:impersonate]


# --8<-- [start:not_impersonated]
def erase_account(*, user: Any) -> None:
    user.delete()


erase_account_spec = ServiceSpec(
    service=erase_account, permissions=[IsSignedIn()], allow_impersonation=False
)
# --8<-- [end:not_impersonated]


# --8<-- [start:record_the_actor]
audit = logging.getLogger("support.audit")


def retitle(*, user: Any, impersonator: Any, instance: Note, title: str) -> Note:
    instance.title = title
    instance.save(update_fields=["title"])
    audit.info(
        "Note %s retitled as %s by %s",
        instance.pk,
        user.get_username(),
        (impersonator or user).get_username(),
    )
    return instance


# --8<-- [end:record_the_actor]


# --8<-- [start:impersonation_off_http]
def pairs_of(call: Impersonating) -> dict[str, tuple[str, Any]]:
    return {"actor": ("user", call.actor.pk), "subject": ("user", call.subject.pk)}


def run_queued_as(spec: Any, pairs: dict[str, Any], arguments: dict[str, Any]) -> DispatchResult:
    return dispatch(spec, principal=resolve_impersonating(pairs), arguments=arguments)


# --8<-- [end:impersonation_off_http]

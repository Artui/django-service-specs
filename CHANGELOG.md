# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.53.0] — 2026-12-28

### Added

- **`ServerArguments.withheld` takes the path of a field inside a parameter**, such as
  `address.secret`. A path crosses a list with no marker: `lines.secret` withholds the field in
  every element of a nested list, and in every row of a `many` spec. `apply_server_arguments`
  drops what the caller sent for it, and `spec_caller_input_schema` leaves it out at its own
  level, along with a `default` or an `examples` entry around it that holds it.
  `check_server_arguments`, which refused every such path before, now refuses one that names
  nothing, one under a name the binding already takes, one a seed or a provider answers, one to
  a required field with no default, and one to a field that one of the `choices` around it
  holds. A path reaches only as deep as the declaration describes, which for a pydantic model
  that contains itself is four levels; the docs say how to close the rest. `values` still takes
  top-level names alone.
- **`ServerArguments.names()` lists a withheld path as written.** A transport that subtracts it
  from a schema of its own has to take the nested field out itself; one that uses
  `spec_caller_input_schema` owes nothing.

## [0.52.0] — 2026-12-23

### Removed

- **Python 3.10.** `requires-python` is `>=3.11`; Python 3.10 reached its end of life in
  October 2026. 0.51.0 is the last release that supports it, and pip keeps an install on 3.10
  there. No supported Django version is dropped.

## [0.51.0] — 2026-12-22

### Changed

- **`check_seeds` says to drop a read's default.** A read declaring a default is optional even
  with `required=True`, so its refusal over a keyword with no default now reads "Declare the read
  required and drop any default it declares, or give the keyword a default." The old advice left
  such a read refused. Which specs are refused does not change; a test comparing the whole message
  needs the new words.

## [0.50.0] — 2026-12-22

### Added

- **`Impersonating(actor, subject)`, a principal logged in as another.** Handed as `principal` to
  `dispatch`, `adispatch` or any function a transport runs ahead of them, it runs the call as the
  subject: the permission checks are asked about them, `user` is them, and a spec written for one
  user runs unchanged. An `ActingFor` is the opposite, where every link must be allowed and `user`
  is the chain; neither can hold the other. A `Grant` or a seeds carrier covers the
  `Impersonating` it was minted for, never the subject alone, and pickling one is refused.
- **`SERVICE_SPECS_IMPERSONATION_POLICY`**, the dotted path to a sync function handed
  `(actor, subject)`, which says who may. Unset, or answering false, the call is `NotPermitted`. It
  is asked on every call, one with a grant included, once both people are found active. The kernel
  compares nobody's rank: refuse a superuser and other staff in the policy.
- **`allow_impersonation=False` on `ServiceSpec` and `SelectorSpec`** refuses an impersonated call
  whatever the policy says. The default is `True`. On a nested selector it is refused at
  construction, since only the outer spec's is read.
- **`impersonator`, the actor, by name**: a check, condition, provider, selector, service or seed
  resolver declaring it is handed the person really making the call, and `None` on any other call.
  A callable taking `**kwargs` is not handed it. `ambient` on the Validator's and the presenter's
  contexts holds it too.
- **`resolve_impersonating({"actor": pair, "subject": pair})`** makes one from the `(kind, id)`
  pairs a queue carried, resolving both people again. It refuses a chain's list of pairs, and
  `resolve_acting_for` refuses this mapping, so neither is read back as the other.

### Changed

- **Breaking: `impersonator` is a reserved name.** A parameter, a filter, a `ContextArguments`
  parameter, a registered seed or an `extra_kwargs` key of that name is refused with the errors a
  parameter named `user` meets. Rename it. A callable that declares `impersonator` with a default
  is now handed the actor or `None`, never its default.
- **`base_pool` and `seeded_pool` return an `impersonator` entry**, `None` unless `user=` is an
  `Impersonating`. A test comparing the whole pool needs it; `base_pool(impersonator=...)` is a
  `TypeError`.

## [0.49.0] — 2026-12-21

### Added

- **`ActingFor(chain)`, a principal acting for another.** A frozen chain of two or more principals
  of any type, the actor first and whom the call is for last, handed to `dispatch` or `adispatch`
  as `principal`: support staff acting for a customer, an API client on a user's behalf, an agent
  for a person. It is delegation, where the call may do only what every link may, and not logging
  in as someone, where the principal is that user alone. An HTTP mount that dispatches
  `request.user` makes no chain; the caller of `dispatch` does. The deactivation rule is applied
  to every link, and the class-level and target-level checks are asked of each link in turn; the
  first refusal refuses the call. The functions a transport runs ahead of dispatch ask their
  checks of each link too, and refuse a deactivated link wherever they refuse a deactivated
  principal. `is_deactivated` is true of a chain with a deactivated link. A permission check is
  handed one link, never the chain, so a check that reads `principal` needs no change. One that
  reads `request.user`, or any other identity the transport put in `call_context`, judges the same
  person for every link; it has to read `principal`. One naming `call_context` is handed a copy
  for each link, made from what the call's context holds already, so what it keeps about one never
  answers for another but an answer kept there earlier answers for every link.
- **`user` is the whole `ActingFor` for everything but a permission check**: services,
  selectors, providers, preconditions, affordance conditions and seed resolvers, and `principal`
  on the Validator's and the presenter's contexts. The host picks the link it means. Code that
  reads `user` and expects one principal fails on it rather than answering with rows only one
  link may see; a selector filtering on `request.user` does not read `user`, and returns the
  rows of whoever the transport authenticated.
- **A `Grant` minted for one link does not cover the chain**, and one minted for the
  `ActingFor` does. A transport mints that one only after checking every link.
- **`PermissionCheckDenied.principal`**, whom the check refused: the call's principal, or the one
  link of a chain.
- **`resolve_acting_for(identifiers, *, principal_resolvers=DEFAULT_PRINCIPAL_RESOLVERS)`**
  makes a chain from the `(kind, id)` pairs a queue carried, resolving every link again. A link
  that is gone or deactivated raises `PrincipalUnavailable`, which is terminal; an entry that is
  not a list or tuple of two is a `ValueError` naming its index, before any link is looked up.
  Pickling an `ActingFor` is refused, as it is for a `Grant`.
- **`PrincipalResolvers`**, the immutable registry of resolvers by kind. `"user"` is built in
  and resolves through `resolve_principal`; a host adds its own kinds with `extend(client=...)`,
  and `resolve(kind, identifier)` looks up one principal, reading a `TypeError` from the lookup
  as `PrincipalUnavailable` with the cause chained.
- **`check_call(..., rows_pending=True)` checks a `many` call before its rows are known.** The
  list is left out of the check, so a spec with `many_min_length` is not refused for having no
  rows yet. The grant and the seeds are the spec's own, so `dispatch` takes both once the rows
  are there, and `build` and the class-level check are asked once for the two. `dispatch` still
  enforces the minimum and checks each row. Before this, a transport had to check a copy of the
  spec without the minimum, whose seeds `dispatch` refuses for the real one. It is a `TypeError`
  for a spec that is not `many`.

### Changed

- **A top-level Validator field named `request` or `view` is refused**, as a read or a shape of
  either name already is (P2 of *Where an argument comes from*): a reserved name is never a
  caller's. It used to be taken from the caller into `data`, while the service's own `request`
  was the call's. `ServiceSpec.parameters()` raises `ImproperlyConfigured`, so `check_seeds`,
  `check_sources` and the input schemas refuse the spec where a mount registers it, and a call
  refuses it otherwise. To migrate, rename the field on the form, dataclass or serializer the
  Validator reads, and in what callers send. A Validator that wants the call's own request reads
  it from its context's `call_context`. A field named `request` or `view` that a typed
  `input_data` provider fills is refused as well: rename it, and the provider's key with it.
  Unchanged: a `reflected` read of either name is filled with the call's value, a field of a
  `many` spec's row may have either name, and a field named like any other seed the mount
  registers is the caller's.

### Fixed

- **`resolve_target` on a `many` spec demands a required target read named like a row's field
  before it asks the permission check**, as `dispatch` does. With an untyped `input_data`
  provider, the read was taken for the row's field and only missed after the check had run.

## [0.48.0] — 2026-12-18

### Added

- **Where an argument comes from: one rule set, P1 to P6, held as kernel functions every mount
  calls.** A new page, *Where an argument comes from*, states the rules for a name that arrives
  from more than one place (a route capture, the query, the body, the server).
- **`merge_sources(spec, *, route, sent, server_owned=(), flat=False, call_context=None)`**, per
  call: the caller's arguments, with a route's captures merged into what the caller sent. The
  server's names are dropped from both, silently (P3). A capture no parameter declares is no argument
  (P5). A capture that is an argument and the caller's value of the same name must agree once
  each is read as the parameter's type, else `ConflictingArguments` (P4); a capture named like a
  Validator field stays a namesake, exempt, and the field stays the body's. With `flat=True`, for
  a query string or a form, what was sent is coerced with the captures in one call, so every
  malformed value comes back in one refusal. It calls `route_captures`, which keeps its
  0.47.0 signature and answers.
- **`ConflictingArguments`, an `InvalidArguments`** naming each parameter whose capture and sent
  value differ, every message coded `"conflict"`. It is in `REFUSALS`, so `unanswered_refusals`
  names it; a map that answers `InvalidArguments` by subclass answers it too.
- **`check_sources(spec, *, captures=(), mapped=None, server_owned=(), reserved=(),
  call_context=None)`**, at registration, in the `check_seeds` style. It refuses, in one
  `ImproperlyConfigured`, a capture that is an argument and a server-owned name, a context
  argument named like a server-owned name, a parameter or Validator field named like one of
  the mount's own options, and `route_captures`' own refusals (P1 to P3).
- **`SOURCE_CASES`, a tuple of `SourceCase` rows**: the calls every HTTP mount answers alike,
  for a mount to run against its own endpoint. The kernel's tests run them through
  `merge_sources`.

### Changed

- **A `ContextArguments` parameter named `transport` is refused**, as one named `action` is
  (P2): the call's context holds it. A declaration that used the name fails at import with
  `ImproperlyConfigured`; rename the parameter.

### Documentation

- *Declaring an operation*, "A spec that reads its scope off a view", no longer advises keeping
  the `context_arguments` spec off HTTP: one spec serves every mount, a route capturing the
  scope fills the argument. *Serving over HTTP* says an undeclared capture is no argument on
  every edge. The new page says an MCP elicitation answer is a re-asked value, not a second
  source.

## [0.47.0] — 2026-12-18

### Added

- **`ContextRowNotFound`, a `ServiceNotFound` for a scope that does not exist.** When
  `ContextArguments.build` finds no row, `check_call` and `bind_arguments` now raise this
  subclass where they raised a plain `ServiceNotFound`. Code that catches `ServiceNotFound` sees
  the same class family, message and cause. A transport that matches `ContextRowNotFound` first
  can tell the call named a missing scope from a check, a seed provider, a validator or `build`
  itself raising `ServiceNotFound`, which stay the plain class, and need not ask `build` again
  at the run. `dispatch` and `adispatch` still report the case as `kind="not_found"`. The class
  is in `REFUSALS`, so `unanswered_refusals` names it; a map that answers `ServiceNotFound` by
  subclass answers it too.

### Fixed

- **A condition taking `**kwargs` is skipped at listing on a spec with `context_arguments`.**
  `unmet_operation_affordance` skipped a condition naming a seed beyond `user` or `progress`
  there, but asked one taking `**kwargs` with no context, which could fail a transport's whole
  tool listing or hide a tool the caller can use. Such a condition now counts as naming every
  seed `reserved` holds, so it is skipped where a seed beyond `user` and `progress` is
  registered, and still asked where none is. The call still enforces it. A spec without
  `context_arguments` is unchanged. A condition should name the values it reads: one taking
  only `**kwargs` is not handed `view` or `request`.

## [0.46.0] — 2026-12-16

### Changed

- **A named tuple row is sent as an object, not an array.** `project_payload` returned a named
  tuple as a list of its values. One with a field the projection knows (marked, nested, or with
  labelled choices) now comes back keyed by its field names, as the output schema describes it.
  A named tuple with no such field, such as a `Page(rows, total)`, is still a list, and an
  empty projection still returns the payload untouched. A page such as
  `Page(items, total)` cannot be told from a row with a nested `items`, so inside a named tuple
  a field the nested output does not mark is also dropped where the outer output hides that
  name, and formatted where the outer output formats it, unless the formatter declares
  `raw_on_request=True`. 0.45.0 does this too. A real row's nested field of the same name is
  therefore dropped though the schema lists it, or sent formatted though the schema gives its
  plain type, which a client that validates may reject. To avoid that, mark the field in the
  nested output, or return the row as a dict. A formatter reached this way is not covered: the
  rows' own on the shared field, or the nested output's on a field of its own, is handed its
  value with the hidden fields in it, as it already was for a dict, so one that writes out its
  whole input now sends them.
- **`spoken_choices` on a projected named tuple reads an object.** Rows held in a field the
  projection does not know, or a page taken for a row, kept their place in a list in 0.45.0 and
  were spoken; in the object they now come back in, they keep their stored values.

### Fixed

- **A hidden field of a named tuple row no longer reaches the answer.** The list of values
  included the hidden ones, at the top level, in a list and in a nested output.
- **A tuple of rows gets its display names.** `spoken_choices` looked for rows inside a list
  alone, so a tuple of them, or a named tuple row, kept its stored values.
- **A formatted field whose schema holds only keywords outside JSON Schema no longer
  refuses the null the tool sends.** A property schema of
  `{"x-a": 1}`, or a `json_schema_extra` that adds one to an `any` field, was annotated
  `{"type": "string"}` once formatted, so a client validating the answer against the output
  schema rejected a correct `null`; `{}` and `{"description": "d"}` already gave
  `["string", "null"]`. A keyword JSON Schema does not define says nothing about the value,
  so it no longer stops a null. Every keyword the drafts define that says something about
  a value (`$ref`, `allOf`, `not`, `format`, `type` and the rest, with the older spellings)
  still does, and `{"x-a": 1, "type": "string"}` still refuses the null.
- **The output schema of a spec declaring `shapes` lists no `required` inside an `anyOf` or an
  `allOf`.** `spec_output_schema` says such an item lists none at any depth, but one stated by a
  formatter stayed in the formatted side under `raw_values=True`, and so did one a presenter
  wrote in an `anyOf` or `allOf` of its own. A `oneOf` inside one of those is left whole, since
  what its entries require may be all that tells them apart.

### Documentation

- **Before making a wrapped rule's values keyword-only, name them in any wrapper that supplies
  its own.** 0.45.0 advised the keyword-only form without this order. A wrapper passing
  `{"view": own, **kwargs}` to a rule that takes `view` by position is not handed the call's
  `view`; once the rule takes it keyword-only it is, the call's value replaces its own, and a
  caller it refused can be admitted. The dispatching page gives the order and an example, and
  says that naming the value in a wrapper that only passes it on does not replace the
  keyword-only form. No check is asked any differently than in 0.45.0.

## [0.45.0] — 2026-12-16

### Added

- **A call can ask for values without their formatting, where the formatter allows it.** An
  amount sent as `$9.99` reads well and cannot be added. `ValueFormatter(raw_on_request=True)`,
  which `ValueFormatter.timestamp()`, `ValueFormatter.duration()` and
  `FieldMarking.timestamp()` take by keyword, opts one formatter in; none opts in by
  default, since a formatter can also mask. `AudienceProjection.raw()` is the projection
  without the opted-in formatters, at every depth, and `offers_raw_values()` says whether
  there is one. A transport offers the argument named by `RAW_VALUES_ARGUMENT`
  (`raw_values`) under the schema `raw_values_schema(projection)` gives, which names the
  fields and their units, and reads it with `split_raw_values(arguments, projection)`,
  which refuses anything but a boolean or `null`. `annotate_output_schema` and
  `spec_output_schema` take `raw_values=True` to describe both payloads in one schema.
  Opting in means the formatter's input may be shown as it is: on an object, the nested
  output's projection then applies, or the whole object is sent. Left out, the new
  keywords change no schema and no payload.

### Fixed

- **A hidden field in a tuple of rows no longer reaches the answer.** `project_payload`
  looked for rows inside a list alone, so a presenter returning a tuple of them had its
  `HIDDEN` fields sent and its formatters skipped. A tuple is now projected as a list is,
  and comes back as a list.

### Documentation

- **A permission check that wraps a rule from elsewhere should take its values
  keyword-only.** Where a check's method wraps another object's bound method or a plain
  function with `functools.wraps`, a value such as `view`, `arguments` or a seed that the
  rule takes by position may not be handed to it: with a default, the rule runs without it
  and nothing says so. The dispatching page shows the safe form. No check is asked any
  differently than in 0.44.0.

## [0.44.0] — 2026-12-15

### Added

- **`ContextArguments`, and `context_arguments` on `ServiceSpec` and
  `SelectorSpec`**: arguments that build a call's context, for a spec whose
  provider or check reads its scope off a view. Dispatch takes them off the
  call, asks `build`, and adds its answer to that call's own context before any
  check is asked. `check_call`'s and `resolve_target`'s `.seeds` carry the
  answer, so a call admitted and then run asks it once. For a new spec, `reads`
  stays the first choice. On such a spec `unmet_operation_affordance` skips a
  condition naming anything but `user` or `progress`, and `resolve_seeds`, and
  `authorize` and its siblings handed no carrier, raise `TypeError` rather than
  ask a check with no context. A grant covers the spec and the principal, not the
  scope, so `dispatch` and `adispatch` refuse a `target_checked` grant handed with
  `target` and no `seeds` on such a spec as a `TypeError`: hand on the prelude's
  `.seeds`. `bind_arguments` without `pool_seeds` refuses a deactivated principal
  before it asks `build`. A spec without the field is dispatched as before.

### Fixed

- **A check wrapped by a decorator that names its positional parameters
  differently is no longer read as opting into them.** With `functools.wraps`, a
  wrapper's receiver and positional names that differ from the wrapped method's
  counted as keywords the check wanted, so a check reading nothing was handed
  names it never declared, and on a spec with `context_arguments` `authorize` raised
  `TypeError` for it. Positional parameters, the receiver included, are never an
  opt-in, whatever each layer calls them.

### Documentation

- The README says which transport to start with, and lists django-spec-tasks among them.
- **Dispatching has a recipe for stopping a call**: a copy of a spec that adds a
  precondition and the read it asks for, such as a confirmation, without touching
  the shared spec. It states where preconditions run, and four limits: the read
  must be declared, an argument is not proof, it does not show that a person
  approved, and a transport that queues the call runs the step in its worker.

## [0.43.1] — 2026-12-14

### Changed
- **A FilterSet's `filters_for_call` may read entries a project adds to the call
  context.** The docs allowed the transport stamp alone. Read an entry with `.get` and let a
  missing one mean the narrow set: registration and the default listing describe a tool to no
  caller, so such a listing can offer fewer filters than a call carrying the entry admits.
  `call_context["request"]` is still never read. Docs only; no behaviour changes.

## [0.43.0] — 2026-12-10

### Changed
- **`output_field_roles(spec)` names the `affordances` object a handle.** A spec that
  presents affordances adds an `affordances` object to every row, and the roles left it
  out, so a display laying rows out by role drew it as a content field. It now answers
  `"affordances": {"role": "handle"}` whenever the spec presents affordances (a selector's
  own, or a service spec's output selector's), so a display hides it with the other
  handles; a spec presenting none has no such entry.

## [0.42.0] — 2026-12-10

### Added
- **`output_field_roles(spec)` says what each field of a presented row is for.** It returns
  `{field: {"role": ..., "kind": ...}}` for one row's top level, read from the same
  audience projection the payload goes through: `label` and `handle` from the field's
  `FieldAudience`, and a `kind` for the value a field holds. Hidden fields and plain
  content are left out, and a transport that registered the spec with overrides passes
  its projection as `projection=`. Exported from `django_service_specs`.
- **`ValueFormatter` takes an optional `kind`**, a free string naming what the produced
  value is for a display: `ValueFormatter.timestamp()` sets `"moment"`,
  `ValueFormatter.duration()` `"duration"`, and a host's own formatter may name its own
  (`kind="amount"`). An unformatted field's kind comes from its `format` (`date-time`
  and `date` are a moment, `duration` a duration). `kind` is the last field, so
  positional construction is unchanged; it is part of a formatter's equality. The
  projected schemas are unchanged: no schema carries `kind`.

### Fixed
- **A `duration` string in ISO weeks (`P1W`) passes the shape check, as 7 days each.**
  The `duration` format advertises ISO 8601, but Django's `parse_duration` reads no weeks
  before 6.1, so a `timedelta` parameter, a `forms.DurationField` parameter's shape check,
  or a `DataclassValidator` refused `P1W` with "Enter a valid duration.", and
  `ValueFormatter.duration()` passed it through unrendered. Weeks are now read the way
  years already were (365 days each), on every supported Django: `P2W` is 14 days,
  `P1.5W` (or `P1,5W`) 10 and a half, and they compose with a sign, years, days and a time
  (`-P1Y2W3DT4H`). A form's `DurationField`, whose parser is Django's own, reads weeks
  from Django 6.1 and refuses them before it, and refuses years on every version.

## [0.41.0] — 2026-12-09

### Added
- **`UntypedProviderOverwriteWarning` warns when an untyped `kwargs` provider may replace
  a value the caller is still invited to send.** A provider whose return is not a
  `TypedDict` may fill any read of its seat, and its answer outranks the caller's
  arguments: beside an optional read or a `filter_set` filter, a caller that sends
  `owner=2` while the provider answers `{"owner": 1}` is served as if it sent `1`, with no
  refusal, and the read stays in every caller's schema. Building a `ServiceSpec` or
  `SelectorSpec` with such a provider beside a read that is optional or has a default,
  filters included, and that the provider does not take by name, now warns, naming the
  spec, the provider and those reads. A `UserWarning` beside `UntypedProviderWarning`, not
  a subclass of it, exported from the root and `django_service_specs.specs`, so a host
  silences each on its own; a filter on `UntypedProviderWarning` does not silence it. A
  typed provider is not warned of (its keys leave the caller's schema), and dispatch is
  unchanged. `derive()` never warns again.
- **A `timedelta` is a `string` in the `duration` format on both the dataclass and the
  pydantic adapters.** Either presenter and either validator used to refuse the annotation
  as having no JSON type. A `DataclassPresenter` writes pydantic's compact ISO 8601
  (`PT1H30M`, `-PT1H`, `PT0.5S`), the same string pydantic writes for durations under a
  year. Past a year it writes days (`P400D`) where pydantic writes years, because Django's
  `parse_duration` reads days and refuses years. A `DataclassValidator` decodes with
  `parse_duration`, reading pydantic's years too (`P1Y35D`, a year counting 365 days, as
  pydantic wrote it), and refuses anything else, a span past `timedelta`'s range included,
  with `"Enter a valid duration."`.
- **`format="duration"` is accepted on a declared `Parameter` and `OutputField`**, and the
  shape check reads it as a `DataclassValidator` does, refusing a string it cannot read with
  `"Enter a valid duration."`, code `invalid`.
- **`ValueFormatter.duration()`** renders a duration for a reader, `1h 30m`, beside
  `timestamp()`. It reads a `timedelta` or a duration string, passes anything else and
  `None` through unchanged, and states a `string` whose example is its own rendering of 90
  minutes, with no `format`. Money has no constructor: currency, symbol and places are a
  host's to say, so a host declares its own `ValueFormatter`.
- **A `FilterSet` declares its filters per call.** A classmethod
  `filters_for_call(cls, *, call_context)` answers the names of the `base_filters` a call
  may send, and `SelectorSpec.parameters(call_context=...)` answers the author's own reads
  and then only those filters, so the schema a transport offers under its stamp, the
  closed argument set dispatch admits and the data handed to django-filter are one set.
  It is asked only with a call's dict and only where it names `call_context`; a
  `FilterSet` without it declares every filter, as before, and `reads` stays the
  declaration made to no call. A declaration reads the transport stamp through
  `call_transport`, never `call_context["request"]`, since a listing on either agent route has no request. A name
  no base filter holds is `ImproperlyConfigured`.
- **`filter_set_parameters` takes `call_context=`**, keyword-only and `None` by default,
  which answers as before; handed a dict it describes the filters declared to that call.
- **A `FilterSet` is handed `call_context` and the pool values its `__init__` names**, a
  registered seed such as `tenant` included, by name as any pool-resolved callable is. A
  `**kwargs` constructor is handed no seed and no `call_context`, as before; `data`,
  `queryset`, `prefix` and `shapes` are never filled from the pool.

### Changed
- **More spec builds warn.** A suite that turns warnings into errors, or a host that
  silenced `UntypedProviderWarning` only, now sees `UntypedProviderOverwriteWarning` where
  an untyped `kwargs` provider sits beside an optional read or a filter. Annotate the
  provider's return as a `TypedDict`, take the read by name, or add
  `warnings.filterwarnings("ignore", category=UntypedProviderOverwriteWarning)`.
- **A django-filter `DurationFilter` advertises `format: duration`**, as a form's
  `DurationField` does: its field reads ISO 8601 through Django's `parse_duration`, which
  also reads Django's own spelling, so nothing it took before is refused. Like a form's
  `DurationField`, it still refuses pydantic's year spelling (`P1Y35D`), which the shape
  check and the validators now read.
- **Every `forms.DurationField` parameter now advertises `format: duration`**, on every
  transport, where it was a bare `string`. A client that held such a schema sees the
  narrower one; the arguments the field accepts are unchanged.

### Fixed
- **A filter the bound `FilterSet` dropped is refused, not ignored.** django-filter's
  request-scoped idiom pops a filter from `self.filters` in `__init__`; a caller sending
  that filter had it pass the closed argument set and narrow nothing. It is now refused as
  an unknown argument (`InvalidArguments`, code `unknown`), as is a filter the call's
  declaration leaves out, on dispatch and on `shape_queryset` alike; an author's own read
  alike to a filter `filters_for_call` leaves out, a relabelling included, leaves that
  call's parameters with it, so the schema under the call no longer offers what dispatch
  refuses. A dropped filter a `kwargs` provider or `extra_kwargs` filled is the server's,
  not the caller's: the call raises `ImproperlyConfigured` naming the `FilterSet` and the
  filter, rather than refuse the caller or, where the bound instance pops it, ignore the
  server's scope as 0.40.0 did.
- **`check_seeds` reads a selector's `filter_set` constructor.** A `FilterSet` whose
  `__init__` requires by keyword a seed the mount does not register, such as `tenant`, used
  to pass the check and fail every call with a `TypeError`. It is now refused where a
  transport registers the spec, naming the seat and the `FilterSet`, as in
  `SelectorSpec.filter_set (ByTenant) requires the keyword(s) ['tenant']`, against what
  dispatch hands it: its selector's pool less `prefix` and `shapes`, beside `data` and
  `queryset`. A keyword with a default, or a registered seed, is not refused; an optional
  read it requires is refused as on any other seat.

## [0.40.0] — 2026-12-01

### Added
- **`with_schema_fragment(schema, spec, phase)` merges a spec's declared
  `metadata["json_schema"]` fragment over a schema a transport advertises.** A spec
  declares it as a mapping keyed by `"input"` and `"output"`, each a mapping of JSON Schema
  keys, as django-spec-agents reads it today. The merge is shallow, one top-level key at a
  time, the fragment winning; a `None` schema stays `None`, and merging twice changes
  nothing. It is opt-in: `spec_input_schema`, `spec_caller_input_schema` and
  `spec_output_schema` are unchanged and never merge it, so a transport's options, required
  arguments and result handling still read the declaration alone, and each transport
  applies the fragment where it advertises once it raises its floor.
- **`spec_schema_fragment(spec, phase)`** reads and checks the fragment, a copy the caller
  may change. A `json_schema` that is not a mapping, a key other than `"input"` or
  `"output"`, or a phase that is not a mapping is `ImproperlyConfigured`, with
  django-spec-agents' messages, whenever either phase is read.
- **`PAGING_ARGUMENTS` and `PORTABLE_NAME` name what a spec needs to run on every transport.**
  `PAGING_ARGUMENTS` is `frozenset({"page", "limit"})`, the argument names a list read cannot
  declare on the MCP and agent transports; `PORTABLE_NAME` is the pattern
  `^[a-zA-Z0-9_-]{1,64}$` an agent tool name must match. Both are importable from
  `django_service_specs`. Nothing is enforced here: `SpecRegistry.register` still accepts any
  name, and the rule stays at the transports that need it.
- **A page on portable specs.** It lists the seats a spec declares to run unchanged on every transport, with a runnable example, and the limits no transport removes, each naming the transports it applies to.

## [0.39.0] — 2026-12-01

### Added
- **`PermissionCheckDenied.stage` names the question a check refused at**, a
  `DenialStage`: `"caller"` from `authorize` (`has_permission`), `"target"` from
  `authorize_target` (`has_object_permission`), `"scope"` from `authorize_scope`
  (`has_scope_permission`). Only a caller's denial cannot reveal that a row exists, so a
  transport can return it to the caller and treat the other two as final. It is a keyword
  defaulting to `None`, so a denial built by hand without it still constructs; the kernel
  always sets it. A check that raises `NotPermitted` itself still carries no stage.
- **`spec_description(spec)` reads a spec's docstring.** It compiles `spec` with
  `kernel_spec` and returns `inspect.getdoc` of its selector or service, stripped, or
  `None` when there is no docstring or only whitespace. A `functools.partial` is read
  through the function it wraps.
- **`UntypedProviderWarning` warns when an untyped `kwargs` provider makes a read
  optional.** A provider whose return is not a `TypedDict` (no annotation, a plain `dict`,
  `dict[str, Any]`, a lambda) may fill any read of its seat, so dispatch does not demand
  those reads and an MCP or agent caller's schema leaves them out of `required`: a
  `(view, request) -> dict[str, Any]` provider on a target selector dropped `pk`, and
  the caller that omitted it was refused. Building a `ServiceSpec` or `SelectorSpec`
  with such a provider beside a read that is required with no default, and that the
  provider (or, on a service spec's own reads, its `input_data`) does not take by name,
  now warns, naming the spec, the provider and those reads, and saying to annotate the
  return as a `TypedDict`. A `UserWarning`, exported from the root and
  `django_service_specs.specs`; the semantics are unchanged. `derive()` never warns
  again: the spec it derives from was warned of where it was declared.
- **`spoken_choices(payload, projection)` replaces each choice's stored value with its
  display, for a person to read.** The walk `project_payload` used to do, at every nested
  depth and member by member in an array; a `HANDLE` and a formatted field keep what they
  hold. A value matches a label as the output schema matches it, so `True` is not spoken
  as the label of `1`. A human-facing transport calls it after `project_payload`; an
  agent's payload never goes through it.

### Changed
- **The agent projection keeps a choice's stored value; the display moves to the schema.**
  `project_payload` no longer replaces a choice's value with its display, and
  `annotate_output_schema` no longer restates the schema in displays: each labelled value
  stays a `oneOf` `{"const": value, "title": display}`, as `output_schema` writes it, and an
  `enum` given labels becomes that `oneOf`. So a model that reads a choice from one tool can
  send it to another whose input declares the same choices; before, the display it read
  was refused there as not one of the available choices. Applies to every choice, marked
  or not. django-spec-mcp and django-spec-agents output now carries stored values where it
  carried displays, with the display in the output schema's `title`. A transport whose
  reader is a person calls the new `spoken_choices(payload, projection)` after
  `project_payload` to show displays: django-spec-html's pages did get displays from
  `project_payload`, and show stored values until it does. REST, which never projected, is
  unchanged.
- **Docs: the README names the transports that exist, and a new page compares them.** The
  README said no agent transport read a spec without DRF and pointed at packages that have
  since been retired. It now names django-spec-rest, django-spec-html, django-spec-cli,
  django-spec-mcp and django-spec-agents, and "The transports compared" lists, one row per
  behaviour, where they answer the same spec differently.

## [0.38.0] — 2026-11-24

### Added
- **`constraints_not_held(spec, form)` says which of a form's constraints a spec does not
  hold.** A transport that renders a form while another Validator runs the spec enforces
  only what the spec holds, so a `max_length` only the form states never ran and the value
  reached the column. It compares one `Parameter` of each, the form's read through
  `FormValidator`, and returns one message per constraint, naming the field, the form's
  value and the spec's: a string's `maxLength` the spec lacks or states above the form's,
  a `minLength` it lacks or states below, and choices that are not all among the form's.
  A spec tighter than the form holds it. Numeric bounds are never compared, since
  `FormValidator` declares none. It raises nothing; the caller does.
- **`string_lengths(min_length=, max_length=)` states a string's lengths as
  `json_schema_extra`** (`minLength`, `maxLength`), the one spelling every Validator uses,
  since `Parameter.min_length` and `max_length` count an array's elements. `FormValidator`
  builds a `CharField`'s lengths through it, its output unchanged.
- **`PydanticValidator` declares a plain `str`'s length.** `Field(max_length=, min_length=)`,
  `MaxLen`, `MinLen`, `Len` and `StringConstraints` become the parameter's
  `json_schema_extra` `maxLength` and `minLength`, so a schema advertises them; they were
  dropped before. pydantic still enforces them.
- **`DataclassValidator` takes a string's length** as `Annotated[str, MaxLen(n)]`,
  `MinLen(n)` or `Len(min, max)` from `annotated_types`, the words pydantic reads. It is
  declared as `json_schema_extra` and enforced with Django's length validators, in their
  words and codes. On a list's elements, `list[Annotated[str, MaxLen(n)]]`, it is enforced
  under each index and not declared, as with pydantic. A negative or non-integer length, a
  minimum past the maximum, a group such as `StringConstraints` stating more than a length,
  and a `str` default outside its own lengths are refused with `ImproperlyConfigured`,
  naming the field. Both adapters read the lengths through one reader.
- **`annotated-types>=0.6` is a new dependency**, the floor pydantic 2.11 declares, so a
  dataclass states a length in the words pydantic reads.

### Changed
- **A `MinLen`, `MaxLen` or `Len` that `DataclassValidator` cannot apply is refused**
  rather than ignored: on anything but a plain `str` (an `int`, a list, a `Literal`, an
  `Enum`), building the validator's parameters raises `ImproperlyConfigured` naming the
  field. Under `PydanticValidator` a list's `MaxLen` stays the list's own length.

### Fixed
- **`FormValidator` declares a model field's choices on Django 5.** A `ModelForm` field over
  a column with choices and no default holds them inside Django's `BlankChoiceIterator`,
  and was declared with no choices, so nothing held a spec to them; it now declares them as
  Django 4.2 did. Callable choices are still not declared.

## [0.37.0] — 2026-11-24

### Added
- **A paged envelope can report `total`, the row count across every page.**
  `paginate_output(..., include_total=False)` and
  `spec_output_schema(..., include_total=False)` take the new keyword, off by default.
  On, the page's envelope writes `total` after `hasNext`, and the paged schema adds the
  integer `total` last to `properties` and `required`; unpaged, the schema keyword changes
  nothing. `paginate_output` sets `OutputPage.include_total`, a keyword-only field (also
  off), so a subclass of `OutputPage` declaring a field without a default still defines,
  and `dataclasses.replace` carries it. Off, every envelope and schema is unchanged. The
  count is the one already taken before the slice, so asking for it costs no query.

## [0.36.0] — 2026-11-23

### Added
- **`route_captures(spec, captured)`: which of a route's captures are arguments.** A URL
  capture holds a converter's `to_python()` value, while a Validator field reads what the
  caller sent, so the two cannot share one. The helper takes the captured names
  (`view.kwargs` will do) and answers two sets: the arguments, every capture naming a read,
  a target selector's read or a shape; and the namesakes, every capture named like a
  Validator field, which is no argument and leaves the field the caller's, as a provider's
  key named like a field already does. A capture naming neither is the edge's to drop or
  refuse. A capture naming a `many` spec's list is refused, and so is an edge's `mapped`
  rename of a capture onto a Validator field, naming both. Names only, no resolver or
  converter: the rule an HTTP edge splits its captures by.
- **Field schema rules, for a seat and for the project.** `JsonSchemaRegistry` maps a field
  class to the JSON Schema fragment it is declared as, matched through the class's MRO so the
  most specific class wins, and imports neither Django's forms nor DRF.
  `SERVICE_SPECS_FIELD_SCHEMA_REGISTRY` names the project's registry by dotted path, read at
  the call, so `override_settings` reaches a spec built before it.
  `registered_fragment(field_type, registry, *, project_registry=True)` answers a class by
  the most specific class in its MRO with a rule in either registry, a seat's own rule
  answering a class both name, so a project's rule for its own field class wins over a seat's
  rule for a base; `project_registry=False` opts a seat out, and an empty seat registry adds
  nothing and still reads the project's.
  `fragment_keywords` turns a fragment into a `Parameter`'s or an `OutputField`'s keywords,
  keeping what the declaration can state.
- **`FormValidator` reads the rules before its table**, with `json_schema_registry=` and
  `project_registry=`: a `forms.IntegerField` subclass that keeps a string can be declared a
  `string`, so the shape check passes the string to the field. A field class the table has no
  row for is declared by a rule. A table-declared field's parameter is built once at
  construction; the rules and its `help` are read on every `parameters()` call.

### Fixed
- **A lazy row, such as `request.user`, is written and answers row conditions.**
  `update_from_input` and `aupdate_from_input` on a `SimpleLazyObject` over a saved row
  raised `AttributeError: type object 'SimpleLazyObject' has no attribute '_meta'`, and so
  did a row-condition affordance on a dispatch whose target selector returned the lazy
  principal (`'_base_manager'`), and a selector's row-condition answer on a lazy row. The
  row's model is now read through `instance.__class__`, which the proxy forwards, so a
  "my profile" selector that returns `user` works under session auth. A selector's lazy row
  had its flag answered by a lookup keyed on the proxy's type, so fixing only the query
  would have set every flag to `None`; both are read the same way. `ChangeResult.instance`
  is the instance as passed: a lazy instance comes back as the same proxy.

## [0.35.0] — 2026-11-23

### Changed
- **A provider's key may share a name with a parameter of another seat: a namesake, not a
  fill.** A service spec's typed `kwargs` key named like a Validator field, and a target
  selector's typed `kwargs` key named like a Validator field or a spec's read, were refused
  by `parameters()`, `check_seeds` and every transport build, though dispatch runs them.
  They are accepted, by the rule a field named like a registered seed already follows: the
  parameter stays the caller's, asked for, checked and validated into `data`, and the
  provider's value goes to its own callable under that name. For the spec's `kwargs` that is
  the service's keyword, which outranks the spread field, so a body's `team_id=5` beside a
  provider's `999` hands the service `team_id=999` and `data["team_id"] == 5`; beside an
  `input_data` filling it with `1`, `data` holds `1`. A target selector's provider reaches
  only that selector. The same holds for a `many` spec's row field. `docs/dispatching.md`
  states the service's pool in order.
- **`server_owned_keys` leaves a namesake out**, so a transport subtracting it still asks
  for a parameter `parameters()` marks required. A key `input_data` fills is still in it. A
  provider naming a read of a seat it does not reach (`input_data` on a read, the spec's
  `kwargs` on the target's read), a shape, or a `many` spec's list is refused as before.
- **`check_server_arguments` accepts binding a namesake**, whose bound value reaches the
  Validator and `data` as a caller's would; withholding a required one is refused by the
  rule for a parameter no call could do without. **`unreceived_fields` answers a field the
  spec's `kwargs` is annotated to fill** for a service taking it by name only, since that
  keyword is the provider's, as it answers a seed-named field.

## [0.34.4] — 2026-11-23

### Fixed
- **A `strict` pydantic model behind `PydanticValidator` takes the JSON its declared schema
  describes.** Decoded arguments were validated in pydantic's Python mode, where strict
  refuses a list for a `tuple[X, ...]`, an ISO string for a `date` or `datetime`, a value
  for an `Enum` and a string or number for a `Decimal`, so every JSON call matching the
  schema was refused. A model that declares strict anywhere, in its config, on a field
  (`strict=True`, `Strict()`, `StrictInt`) or in a nested model, now validates decoded JSON
  in pydantic's JSON mode, which takes each of these and still refuses what strict JSON
  refuses, `3` for a `str` among them (the shape check still reads an integer's `"3"` as
  3 first); a validator there reads `info.mode` as `"json"`. Arguments JSON cannot write
  back unchanged, a Python caller's `date` or `Decimal`, a tuple, a string with a lone
  surrogate or an integer past a float's range, are validated in Python mode as before. A
  model that declares nothing strict is validated as it was.

## [0.34.3] — 2026-11-23

### Fixed
- **A pydantic field `tuple[X, ...]` is an array, as `list[X]` is**, as 0.34.2 made it for
  dataclasses. `PydanticPresenter` and `PydanticValidator` both refused it with "has no
  JSON type this adapter can declare", though pydantic's own schema calls it an array. It
  now declares the same output, Parameters and schema as `list[X]` (a `()` default is
  declared as `[]`, at any depth), presents as a JSON array, and validates into a tuple;
  when presenting, a `strict` model is handed a tuple for it. A fixed-length `tuple[A, B]`
  is still refused.

## [0.34.2] — 2026-11-21

### Fixed
- **A dataclass field `tuple[X, ...]` is an array, as `list[X]` is.** `DataclassPresenter`
  refused it with "has no JSON type this adapter can declare", so a spec whose output
  held a tuple of rows (`RunStop.waiting`) could not be built. It now presents as a JSON
  array and declares the same output and schema as `list[X]`, an empty tuple as `[]`;
  `DataclassValidator` declares it an array too and decodes the list into a tuple. A
  fixed-length `tuple[A, B]` is still refused.

## [0.34.1] — 2026-11-17

### Added
- **Each `row_links` entry carries `required`**, the tuple of the link's required read
  names, the reads the row must fill and each in `arguments`. A transport reversing a URL
  for a link reverses with those alone: `arguments` also binds an optional read the row
  carries, a rename's current `title` say, which is the caller's input and no part of the
  route, so `reverse(name, kwargs=arguments)` raised `NoReverseMatch`. `arguments` is
  unchanged.
- **`AFFORDANCES_KEY` is exported from the package root**, the key a presented item
  carries its affordance answers under (`"affordances"`), so a transport reading them
  names the kernel's constant instead of restating it.

## [0.34.0] — 2026-11-17

### Added
- **Spec links: what a row leads to, and how to call it.** `SpecLink(spec,
  arguments={read: field})` is a `SelectorSpec.affordances` value naming which row field
  fills which read of the operation; a bare `ServiceSpec` is `SpecLink(spec)` and gives
  the same answers, annotations and schema. A read binds to the field `arguments` names,
  else to the output field of its name, else, when one required read is left and the
  output marks one field `HANDLE`, to that field (`id` to `pk`). The reads are the target
  selector's and the spec's own `reads`, less those a `kwargs` provider fills; a target read
  is required when the shape check demands it of a caller (`provider_reached`), so a link
  and a call agree about the row; the spec's own reads are the caller's input, never
  required of the row. A Validator's field and a `HIDDEN` field never bind.
  `ServiceSpec.link_reads()` answers the reads a link may bind. Construction refuses a
  `SpecLink` naming a read the target does not take.
- **`check_links(registry)`** checks a built registry against itself, returning a Django
  check `Error` for each link leaving a required read unbound, matching two `HANDLE`
  fields, or naming a field the output does not declare or marks `HIDDEN`
  (`django_service_specs.E001`), and for each target held under two names
  (`django_service_specs.E002`). It reads the rows' output, which a presenter may only
  answer once the apps are loaded, so it never runs when a spec is built and the kernel
  registers no check: `checks.register(functools.partial(check_links, registry))` makes
  it a system check over the registry a project chooses. `link_bindings(spec)` answers
  the bindings, `{name: {read: field}}`, once per spec. A link no check saw is refused at
  its first use with the same message, and the refusal is kept for the spec. The three
  live in `django_service_specs.links` and at the package's top level.
- **`row_links(spec, item, registry=None)`**: each presented affordance of a row as
  `{available, code?, reason?, spec, arguments, name?}`, its availability agreeing with
  `row_affordance_answers`, its arguments the item's values for the bound fields, read
  off a presented item before audience projection or off a raw row, by the output
  field's name. An item that does not carry a required read's field is refused with
  `ImproperlyConfigured`. `name` is the target's name in the registry passed, and left
  out when the registry holds none.
- **`SpecRegistry.name_of(spec)`**: the name a spec is registered under, matched by
  identity, a registered `SpecSource` through the spec it compiles to; `None` when absent,
  `ValueError` under two names. `replace` records the specs an entry displaced on
  `RegisteredSpec.displaced`, and `name_of` matches them too.

## [0.33.0] — 2026-11-13

### Added
- **A `many` spec may name the set its rows edit** with a `collection_selector_spec`.
  Dispatch resolves it and asks the scope check of it before any row is validated, as
  for any spec acting on a collection; the service receives it as `collection`, and
  `validated_many()` as the context's `target`, so a Validator can bind each row to a
  member of the set. `target=` on `dispatch` and `adispatch` stands in for its lookup,
  and `resolve_target` resolves it ahead of the call, its reads taken from the top
  level beside the list. An `instance_selector_spec` on a `many` spec is still refused,
  and so is a condition on the row among its `affordances`. A `many` spec without a
  collection behaves as before: `target=` is refused, and `resolve_target` raises
  `ImproperlyConfigured`.
- **A spec whose result is a file.** `FileResult(content, filename, content_type=None,
  size=None)` is the file: `bytes`, a binary file object or an iterable of `bytes`, under
  a name refused when it is built if it is empty, `.` or `..`, or holds a path separator,
  a NUL or any other control character. `size` is read from `bytes` or a Django `File`
  when not given. `read(max_bytes=None)` returns the bytes and closes the content; past
  the ceiling it closes it and raises `FileTooLarge`, which names the ceiling. A file
  object is never asked for more than the ceiling plus one byte in all, however short
  its reads run; an iterable's chunks are taken whole, so reading stops at the first
  chunk past the ceiling. `FilePresenter(content_type, *, filename=None,
  render=None)` declares the file in the presenter seat: a `FileResult` passes through
  with its type filled, and any other value is rendered and wrapped under `filename`, a
  string or a callable of the value. Its `output()` is `None`, so `spec_output_schema`
  describes no JSON for a file spec. `file_output(spec)` answers the `FilePresenter` a
  spec presents through, for a transport to read at registration, and refuses a file
  under a `LIST` selector or re-read, a `many` or `returns_many` service, or presented
  affordances. `present`, `present_for_audience` and `project_payload` hand a
  `FileResult` on untouched. The docs gain a page, presenting a file.
- **`FormValidator(..., formset_class=...)` validates a `many` call as one formset.**
  Every row is bound into one formset of that class, whose `form` must be the
  validator's form; each form and the formset's `clean()` run, a row's errors come back
  under the caller's index and `non_form_errors()` under `non_field_errors`, and the
  bound formset is in the pool as `formset`. Every row sent is validated, even one equal
  to the fields' initials. `form_kwargs` is called once for the call and may not return
  `prefix` or `empty_permitted`. Such a validator's `supports_partial` is `False`. An
  inline formset and one with `can_order` are refused at construction, and a call on a
  spec that is not `many` with `ImproperlyConfigured`, since its parameters would offer
  a key and `DELETE` no single-row call honours. Without `formset_class`, each row is
  validated by a form of its own, as before.
- **A model formset edits the call's collection target.** With a `BaseModelFormSet`,
  `parameters()` declares the model's key (optional) and, under `can_delete`, a
  `DELETE` boolean. The formset is bound to a fresh copy of the collection a collection
  selector resolves, rows sending a key first as its existing rows, each form bound to
  its row so its uniqueness checks exclude it; a call with no collection target is
  refused with `ImproperlyConfigured`. A key outside the collection is refused as
  `invalid_choice` under the row's key, where Django's own formset would take any row of
  the model as a new one, and two rows naming one key are refused under
  `non_field_errors`. A row marked `DELETE` skips its form's checks and reaches the
  service with its key, the marker and only the fields that cleaned.

### Changed
- **`Presenter.output()` may answer `None`**, for a presenter whose result has no JSON
  shape. Every reader already took `spec.output()` as possibly `None`.

## [0.32.0] — 2026-11-13

### Added
- **An `Affordance`'s `reason` may be a lazy string.** `reason=gettext_lazy(...)` is
  accepted at declaration and never evaluated there, so a translated project declares
  its sentences at import time. The kernel resolves it in the language active where it
  hands an answer out: the answers for each row (`row_affordance_answers` and the
  presented `affordances` object), the message of the `ActionUnavailable` that
  `enforce_affordances` and `aenforce_affordances` raise, and the affordance
  `unmet_operation_affordance` and `aunmet_operation_affordance` return, a copy whose
  `reason` is the `str`. Every reason a caller receives is text, so no transport
  changes. A lazy reason that resolves empty is refused there with
  `ImproperlyConfigured`; `code` stays a plain, non-empty `str`.
- **`SelectorSpec.row_object`**, for rows that wrap their model instance: a tree node,
  a dataclass row, a table cell builder. An attribute name or a sync callable taking
  the row and returning the instance; anything else is refused at declaration. Set,
  it applies to every row: the affordance answers are set on the instance it finds,
  one query per model for the whole list, and the row comes back unchanged, so a
  frozen wrapper works. `present` and `row_affordance_answers(spec, row)` read through
  it. An instance that is not saved, or anything but a model instance or `None`, is
  refused naming `row_object`; `None` is a row with no object, unavailable for every
  name with a condition. A `QuerySet` result beside it is refused.
- **A plain form that declares `instance` is handed the call's target.** When a plain
  `Form`'s `__init__` names a parameter `instance` (a bare `**kwargs` does not count),
  `FormValidator` builds it with `instance=` the target itself, not a copy, and `None`
  when there is none. A plain form that declares none is built as before. `form_kwargs`
  still may not return `instance` for any form, and its refusal now says so truly for
  a plain form too: only the bind may set `data`, `files` and `instance`.

### Changed
- **A `FormValidator` binds its form to a `QueryDict` of posted spellings.** The
  form's `data` is now an immutable `QueryDict` holding each argument as the strings a
  browser would post for it, rather than a dict of the typed arguments, so a form or
  widget written for HTML that reads `self.data.getlist(...)` or calls `.isdigit()` on
  an id validates instead of raising `AttributeError`. A list is one string per
  element, a boolean `"True"` or `"False"`, a date, time or datetime its ISO
  spelling, a duration Django's own, `null` an absent key, and any other value its
  `str()`; files stay in `files`. A localized number field is posted its number as
  its widget renders it in the active locale. The shape check stays typed and the
  cleaned values are unchanged; spec-rest's form-body route and spec-html's pages
  reach the same bind.

## [0.31.0] — 2026-11-09

### Added
- **`seeded_pool(*, user, seeds=DEFAULT_POOL_SEEDS, call_context, progress=None)`**, a
  pool built under a call's context. A resolver declaring `request` or `view` reads the
  context's, a seed registered under either name is the value, and `call_context` is
  not in the pool that comes back. A transport with a call context builds its pool here
  rather than spreading its own `request` beside a registered seed, which `base_pool`
  still refuses. Dispatch builds its own pools on it.

### Changed
- **A choice filter's values carry their labels into the schema.**
  `filter_set_parameters`, and so a `SelectorSpec`'s `filter_set`, now hands each
  label on as the Parameter's `choice_labels`, keyed on the value as it is offered:
  an integer set's stay integers, and any other set's are its strings. A named group
  flattens with its labels, and a mapping's labels are read off its items. A label is
  kept only if it is text, a `str` or a lazy translation: any other leaves its value
  unlabelled, rather than title it with an object's `repr`. A lazy translation stays
  lazy until a schema renders it, and hashing a spec, or copying one with a read of
  its own over a filter's, renders none (a Parameter's labels take no part in its
  hash, as its `default` does not, and still in its equality). A bare value is left
  unlabelled. So **a labelled
  filter's schema moves from `enum` to an `anyOf` of `const` and `title`**, an array's
  `items` too; labels that only repeat their values stay an `enum`. An `OrderingFilter`
  moves with no label written, since django-filter labels its choices itself; the
  descending label is fixed in the language active when the filter is declared,
  because django-filter builds it there, so under another language a schema can
  read `Montag` beside `Monday (descending)`. What a filter accepts does not change.
- **`django-spec-rest` before 0.12.0 writes these labelled filters as `const`** into a
  document that OpenAPI 3.0, drf-spectacular's default, refuses. 0.12.0 lowers them and
  floors on this release, so a project serving a 3.0 document moves to both together.
- **A read redeclaring a filter's is compared without its labels.** `SelectorSpec`
  refuses a read that declares a filter's name differently, and a difference in
  labels alone no longer counts: the read stands as the author wrote it, with its own
  labels or none, so a spec redeclaring a labelled filter's read with no labels is
  not refused now that the filter carries them. A read differing in anything else is
  refused as before.

### Fixed
- **A filter's named group held in a mapping offers its choices.** Choices spelled
  `{"Open": {"draft": "Draft"}}`, `{"Open": [("draft", "Draft")]}` or
  `[("Open", {"draft": "Draft"})]`, each of which Django 5.0 and later reads as a group,
  offered the group's name as a value and refused `draft`, which the filter accepts
  from there. They now offer `draft` from Django 5.0. Django 4.2 reads only a list or
  a tuple as a group, so there a group of pairs flattens as it did, the first two
  spellings are ones its form refuses outright, and the third offers `Open`, the
  value its form accepts, unlabelled.
- **A `<uuid:pk>` route capture is accepted by a `string` parameter.** Django's path
  converter hands the view a `uuid.UUID`, so a route declaring its capture as a
  string, with or without `format="uuid"`, answered `Expected a string.` on every
  call. `coerce_flat`, which every route capture passes through, now spells a
  `uuid.UUID` back for a `string` parameter and for each element of a `string` array.
  An `any`, and an array declaring no `items`, keep what the route decoded; any other
  value for a `string`, an integer included, is still refused by the shape check, and
  `check_arguments` alone still refuses a `uuid.UUID`.

## [0.30.0] — 2026-11-09

### Added
- **`spec_caller_input_schema` takes `call_context=`, so the schema a transport offers
  can be read under its own stamp.** A Validator may declare a field to one transport
  by reading the stamp in its context, and dispatch honours it, but the schema was
  asked with no context, so such a field was never offered, and where it was required
  every call was refused. Handed a dict, the schema hands that object to every ask of
  the Validator: what it lists, what the server fills, what a provider may fill, and
  a `many` spec's rows. `spec_input_schema` and `provider_reached` take the keyword
  too. With no `call_context` each answers as before, but for a `ServiceSpec` subclass
  overriding `parameters(self)` with no keyword: `spec_input_schema` now asks
  `spec.parameters(call_context=None)`, so that override, which already raised
  `TypeError` under dispatch, raises when a schema is read as well. `check_seeds`
  does not take the keyword, since none of its five refusals reads a Validator's field; but
  assembling `spec.parameters()` still refuses a seat dispatch seeds itself, a name
  two sources declare and a field a typed `kwargs` fills, so a field declared only to
  one transport with such a shape passes `check_seeds` and raises at the first ask
  under that stamp, a schema's as well as dispatch's.

### Fixed
- **`authorize_without_arguments` hands both questions one `call_context` when given
  none.** Its docstring said both questions get the one dict, but with
  `call_context=None` each `authorize` function built its own empty one, so what a
  class-level check wrote to it the scope check never read. `None` now becomes one new
  dict before either question is asked. A dict the caller hands is still the dict both
  are handed, an empty one included.

## [0.29.0] — 2026-11-08

### Added
- **`build_call_context(transport, *, base=None, request=None, view=None, format=None,
  action=None)`**, from the package root and `django_service_specs.types`, for a
  transport to build a call's context in one call. It returns a new plain dict with
  every entry of `base`, the four standard entries `request`, `view`, `format` and
  `action`, each `None` where nothing gave one, and `transport` stamped last under
  `TRANSPORT_KEY`, over any `transport` the `base` carried. An argument wins over the
  entry of its name in `base`, and an argument left at `None` leaves that entry. `base`
  is copied shallowly and never changed. A `None` entry binds as a missing one, so a
  callable declaring `request` is handed `None` either way. Dispatch still neither
  writes nor reads the transport key.
- **`authorize_without_arguments(spec, principal, *, grant=None, call_context=None,
  pool_seeds=None)`**, from the package root and `django_service_specs.dispatch`, asks
  a spec's permission checks what a call with no arguments is asked, for a transport
  answering before it has a call's arguments or without them: a filtered listing, an
  OPTIONS answer, a call whose arguments failed their shape. It asks `authorize`, then,
  for a service spec with no target selector, `authorize_scope` of `None`, each with
  `arguments=None`, and returns the grant `authorize` returned. It catches nothing: a
  refusal, a configuration error and a check that cannot answer without its arguments
  each reach the caller as raised, for the transport to decide what each means. A
  grant's `target_checked` does not answer the scope question here, since no target is
  handed in. A deactivated principal raises `PrincipalUnavailable` when `pool_seeds` is
  handed, as `authorize` does. `checks_read_arguments` now reads the same rule for
  which questions are asked, so the two cannot disagree; its answers are unchanged.

### Removed
- **`Transport`, the enum of the family's transport names, is gone** from the package
  root and from `django_service_specs.types`. It was published in 0.28.0 and no
  transport had adopted it: the kernel is the base layer and should not list the
  packages built on it, and a new transport should not need a kernel release to be
  named. Each transport package owns the string it stamps and states it in its own
  documentation once it stamps. `TRANSPORT_KEY` and `call_transport` are unchanged;
  compare the stamp with a plain string, for example `call_transport(ctx) == "rest"`.
  A migration is to replace `Transport.REST` with `"rest"`, and `Transport.REST.value`
  with the same.

## [0.28.0] — 2026-11-08

### Added
- **`TRANSPORT_KEY`, `Transport` and `call_transport`**, the kernel's names for
  the call context's transport key. `TRANSPORT_KEY` is `"transport"`; `Transport`
  is a `str` enum of the family's known values, `REST`, `HTML`, `MCP`, `AGENT` and
  `CLI`, one per package; `call_transport(call_context)` returns what was stamped, a
  known value or a third-party transport's own string, or `None` when the key is
  missing or there is no dict. The contract is in the dispatching guide: the
  transport that builds a context stamps its own name last, as the plain string, a
  missing key means an in-process caller, and the known values are not a closed set.
  The kernel still neither writes nor reads the key. Each transport adopts it in its
  own release; until then only django-spec-agents stamps.

### Changed
- **`"http"` is no longer a documented value of `call_context["transport"]`.** It
  was ambiguous, since django-spec-rest, django-spec-html and django-spec-mcp all
  arrive over HTTP, and no package stamps it. Each package stamps its own name as it
  adopts the key. The dispatching guide and the `ValidationContext` and `PresentationContext`
  docstrings say so.

### Removed
- **`RegisteredSpec.agent_contract`** (breaking, in a 0.x minor). The read-only
  property asked the registered object for a contract built by
  djangorestframework-services; no live package of the family reads it, and an
  off-HTTP declaration now lives on the spec itself, never on the registry entry.
  Nothing replaces it here: a registration still takes only a name, a spec and tags,
  and the docs page and example that showed the property are gone with it. One
  archived package does read it: the final djangorestframework-pydantic-ai 0.36.x,
  whose `SpecToolset` raises `AttributeError` when handed a non-empty `SpecRegistry`
  on this release. A project still on it pins `django-service-specs<0.28`, or moves to
  django-spec-agents.

## [0.27.0] — 2026-11-05

### Added
- **`is_supplied` and `supplied_fields`**, readers of a partial input.
  `is_supplied(value)` returns whether a value is anything but `UNSET`, `None`
  included, as a `TypeIs`, so a type checker narrows `str | None | UnsetType` to
  `str | None` where it holds; `value is not UNSET` narrows nothing, because
  `UNSET` is a value. `supplied_fields(data)` returns the fields of a dataclass
  instance (its `__init__` fields, as the mutation helpers read it) or of a
  mapping whose value is not `UNSET`, in order, `None` kept. It is shallow: a
  nested input, a list of rows or a model instance is returned as the caller's
  own object. Anything else raises `TypeError`. The mutation helpers already
  drop `UNSET`, so neither is needed to call them.

### Changed
- **`UnsetType` is final.** `UNSET` is its only value, and a type checker now
  knows it, so where `is_supplied` returns False a `str | None | UnsetType`
  narrows to `UnsetType` itself. A subclass of `UnsetType` is now a type error;
  none was ever meant, since `UnsetType()` returns the one `UNSET`.

### Fixed
- **A `many` or `returns_many` service returning one value, not rows, is refused
  where it returns.** With no output selector the service's own return is what
  is presented as a list, so a `dict`, a model row, a `str` or `bytes`, or
  anything else that does not iterate used to come back as a `kind="list"`
  result, which `present` then failed on with an unrelated error (the item
  presenter's `AttributeError`, or iteration by key or character). Dispatch now
  raises `ImproperlyConfigured` naming the service and what it returned, and the
  fix: return the rows, or for `returns_many` drop it to present one value. It
  is the author's error, not a refusal, because the service has already run and
  its write stands. A `None` return still presents `None`, and a spec with an
  output selector is unaffected, since the return is then only what the selector
  re-reads.

## [0.26.1] — 2026-11-04

### Changed
- **Documentation and tests only; no behaviour changes.** The Dispatching page's
  server-arguments example now hands `apply_server_arguments` the `call_context=`
  the call is dispatched with, the one dict both receive, as step 2 says a
  transport should; a test holds that the two are handed one object.

## [0.26.0] — 2026-11-04

### Added
- **`apply_server_arguments`, `check_requested_input` and `server_owned_keys` take
  `call_context=`**, the dict the call is dispatched with, and read the spec as it
  declares itself to that call. A Validator declaring
  `parameters(self, *, call_context=None)` that declares a bound key, an asked key
  or a field named like a registered seed only to a call is now checked against
  that declaration: the bound value binds, the question can be asked, and the
  field stays the caller's. A bound value is checked against the call's own
  declaration, so a value the declaration made to no call accepts and the
  call's refuses is refused. Each defaults to `None`, which reads the declaration
  made to no call, as before. A transport calling them per request should hand
  them the call's dict.

### Changed
- **The readers that check or describe a spec say they are describe-time**:
  `check_server_arguments`, `check_seeds`, `seed_named_parameters`,
  `unreceived_fields`, `provider_reached`, `spec_input_schema` and
  `spec_caller_input_schema` read the declaration a spec makes to no call,
  wherever they are called, and take no `call_context`. A transport may still
  call one during a call, as when it checks a binding again against the seeds
  that call adds; it reads the same declaration there. So `check_server_arguments`
  refuses a name a Validator declares only to a call; declare the field to no
  call too. No behaviour changes.

## [0.25.1] — 2026-11-03

### Changed
- **Documentation and tests only; no behaviour changes.** The docs gain a runnable
  example of a dataclass input carrying `dict[str, X]` and one of the 0.25.0 rule
  that a read a provider requires itself is asked of the caller, who is refused
  with `InvalidArguments` when they leave it out, both linked from Declaring and
  Dispatching. Step 1 of `dispatch`'s docstring names that exception, as the other
  docstrings did in 0.25.0. The dataclass adapter's refusal test now holds
  `tuple[str, int]` and `Mapping[str, int]`, so the `dict` condition of its
  str-keyed-map branch is pinned by a test of its own.

## [0.25.0] — 2026-11-03

### Added
- **`DataclassValidator` and `DataclassPresenter` read `dict[str, X]`**, for any `X`
  the dataclass adapter reads, as an object with no declared fields, which is how
  `PydanticValidator` declares one: the same model and dataclass now declare the
  same parameter. Each value is decoded as `X`, and a value refused is refused
  under its own key (`{"scores": {"rigour": ["Expected an integer."]}}`); a map
  that is not a JSON object, a non-string key included, is refused as `"Expected
  an object."`. The presenter encodes each value as it encodes a field. A
  dataclass with such a field was refused at registration before.

### Changed
- **Breaking: `PydanticValidator` hands a service declaring `data` the model instance,** as
  `DataclassValidator` hands its dataclass instance, where it handed a dict of the
  fields. This breaks a service that reads `data["title"]` from a pydantic
  validator: read `data.title`, or take the fields by name, which are unchanged.
  A `many` call's `data` is a list of model instances. `validated()` is now its
  own, so a subclass that overrides only `validate()` no longer changes what
  dispatch hands the service, which asks `validated()`: override that as well.
- **A read a provider requires itself is demanded of the caller.** A `kwargs` or
  `input_data` provider is handed its seat's reads and the seeds, never another
  provider's answer, so a read it takes by name with no default, such as `pk` in
  `kwargs=lambda *, pk: {...}`, can only come from the caller. The shape check used
  to relax such a read wherever a provider may fill it (an untyped provider, or a
  typed one's declinable key), and a call leaving it out failed with the provider's
  own `TypeError`. It is now refused with `InvalidArguments` naming the read, before
  the class-level check and before any provider runs; a call sending it runs as
  before. The same rule reaches every reader of it:
  - `spec_caller_input_schema` keeps such a read in `required`, so a transport
    advertising it asks the caller for it.
  - `provider_reached` no longer returns it.
  - **Breaking:** `check_server_arguments` refuses a `ServerArguments`
    withholding it. A transport calls it where it registers a spec
    (django-spec-mcp, django-spec-agents and django-spec-html do), so such a
    binding now fails at registration with `ImproperlyConfigured` instead of
    with that `TypeError` on every call.

  A read a typed provider of its seat fills is still not demanded: the caller's
  value for it is dropped, so no provider receives it either way, and `check_seeds`
  refuses such a spec.

## [0.24.0] — 2026-11-03

### Added
- **`validator_parameters` is public**, from `django_service_specs.validation` and
  the root. It asks a Validator's `parameters()` as dispatch does, handing the
  call's context only to one that declares `call_context`, so a transport asking a
  Validator itself during a call, for a `many` spec's rows say, describes one that
  opted in as dispatch does, whoever wrote it.
- **`PermissionCheckDenied`, a `NotPermitted` marking a declared check's denial.**
  `authorize`, `authorize_target` and `authorize_scope` raise it when one of the
  spec's checks answers `False`, carrying the `check` that answered (a
  combinator, for a check inside one) and the `spec` it was asked about, the
  compiled one for a declaration of another library's. The message is unchanged.
  Every other `NotPermitted` stays bare: a grant or seeds carrier that does not
  cover the call, a service's own refusal, and a check raising `NotPermitted`
  itself. So a transport can answer a check's denial of an anonymous caller with
  a challenge and every other refusal as forbidden; a denial inside a service's
  own `dispatch` propagates out as the same class, so it compares `exc.spec` with
  its own call's spec. It is in `REFUSALS`: a map read as ordered rows answers it
  with its `NotPermitted` row, while one looked up by exact class now reports it
  unanswered until it gets an entry.

## [0.23.0] — 2026-11-02

### Added
- **`spec_caller_input_schema`, the input schema a transport advertises.** It is
  `spec_input_schema` less what the server fills, with a key a provider fills or
  may fill left out of `required`. A `many` spec gets the same in each row, so a
  field `input_data` fills is not asked for, while the list is, unless the
  transport binds it.
- **`AllOf`, `AnyOf` and `NoneOf` combine permission checks into one.** Each takes
  checks and an optional `message=`, is a `PermissionCheck` like any other, and
  nests. `AllOf` stops at the first check that fails; `AnyOf` passes at the first
  that passes, and at the row and scope questions counts a check only where it
  passes the class-level question too, asked again, so a check allowing every row
  by default does not admit a principal it refused at class level, under a grant
  as without one; `NoneOf` passes only when no check passes `has_permission` and
  allows at the row and scope questions. A check inside one is handed only the
  arguments, context and seeds it declares, and a seed it names is resolved as
  one a spec's own check names is; every answer is read as one at the top is, so
  a coroutine fails closed, and a check that raises ends the call. A refusal says
  the combinator's `message`. Refused when built, with `ImproperlyConfigured`: no
  checks, a check `permissions=` would refuse, `Unrestricted` or a subclass of it,
  a check opting into a seed named for a parameter its combinator's own method takes
  (`principal`, `spec`, `target`, `scope`, which no seed can reach it through), and,
  inside `NoneOf`, a check judging rows or a scope at any depth.
- **A Validator may declare `parameters(self, *, call_context=None)`** and is handed
  the call's context on every ask inside a call, and none outside one; a Validator
  declaring no keyword is asked as before. `ServiceSpec.parameters()` and
  `SelectorSpec.parameters()` take the keyword.
- **`dispatch` and `adispatch` take `seeds=`**, the `CallSeeds` that `check_call`
  and `resolve_target` now hand back on `.seeds`, with the grant beside them, so
  their checks and the run see one value of each registered seed a check names,
  resolved once rather than once by each. The carrier is bound by identity to
  the spec, principal, `call_context` dict and `pool_seeds` registry its prelude
  ran with; one for another is refused as `NotPermitted` before any seed resolves,
  and `seeds=` without `grant=`, `adispatch`'s `seeds=` with `principal_id=`, or
  anything but the carrier, is a `TypeError`. It cannot be pickled.
- **`resolve_seeds`** resolves the seeds a spec's checks name ahead of `authorize`,
  as a `CallSeeds`, and `authorize`, `authorize_scope`, `authorize_target` and
  `resolve_target` take it as `seeds=`, so a page that admits a request before it
  resolves the row holds one value of each from the class-level check to the run;
  a carrier for another spec, principal, call context or registry is refused as
  `NotPermitted` before any check. `CallSeeds.values_for` is the one place that
  refusal is made.

### Changed
- **`check_seeds` runs its positional-only refusal on every callable it reads, and
  its optional-read refusal on those that are handed reads.** The positional-only
  parameter with no default is now refused on an affordance condition, a
  precondition, the output selector and an `extend_queryset`, as well as on the
  service, the selector and the target selector. A keyword only an optional read
  fills is now refused on a precondition and an `extend_queryset`, the only ones
  of these handed the spec's reads; a condition and the output selector are handed
  none, so it finds nothing on them. Until now it ran only the unfilled-keyword
  refusal on these seats, so a spec that mounted before may now be refused at
  mount. Every call reaching such a spec failed already: with `TypeError` for the
  positional-only parameter, and as missing for the keyword when the call left the
  read out. The array-read refusal is still not run on them. A positional-only
  parameter is refused beside a Validator or an untyped provider too.
- **`check_seeds` reads the `kwargs`, `input_data` and `progress_reporter`
  providers' signatures**, each against what dispatch hands it: a `kwargs`
  provider, the spec's own or its target selector's, and `input_data` are handed
  what every pool carries, the mount's seeds and their seat's reads less those
  the seat's typed `kwargs` provider fills, and a service's the target as
  `instance` or `collection`, never `data` or a Validator's value. A
  `progress_reporter` is handed only the call's seeds, and is read whenever the
  run takes `progress`, by name or through `**kwargs`. Each seat runs the
  unreadable-signature, positional-only, unfilled-keyword and optional-read
  refusals, whether the provider annotates its keys or not and beside a
  Validator too, so a spec that mounted before, such as one whose typed `kwargs`
  provider requires a seed the mount does not register, may now be refused at
  mount. Every call reaching such a provider failed already, with the
  provider's own `TypeError`, and every call reaching such a `progress_reporter`
  failed on its first report, or before an `async def` run. The optional-read refusal says so for a provider:
  a call leaving the read out fails with the provider's own `TypeError` rather
  than being refused as missing.
- **`check_call` returns a `CheckedCall` and `resolve_target` a `ResolvedTarget`**
  where each was annotated as a plain tuple. Both are still the same 2-tuple,
  `(arguments, grant)` and `(target, grant)`, and add only `.seeds`. Like a grant,
  neither can be copied or pickled, since the carrier they hold cannot.
- **Breaking: a subclass overriding `ServiceSpec.parameters` or
  `SelectorSpec.parameters` must accept `call_context`.** Dispatch now passes it
  as a keyword, so an override written `def parameters(self)` raises `TypeError`
  (an unexpected keyword argument) under dispatch. Declare
  `def parameters(self, *, call_context=None)` and pass it on to `super()`.
- **A `many` spec whose typed `kwargs` or `input_data` is annotated to fill, or may
  fill, its `many_argument` is now refused with `ImproperlyConfigured` at
  construction.** It built before, and `server_owned_keys` listed the list, so a
  transport withholding those names dropped a list that dispatch still demanded.
  No provider reaches the list, so the key is refused even when a Validator row
  field shares its name. Rename the key or the `many_argument`.
- **`check_seeds` reads affordance conditions, preconditions, the output selector
  and `extend_queryset`**, each against what dispatch hands it, so a spec that
  mounted before may now be refused at mount with `ImproperlyConfigured`. Such a
  spec raised `TypeError` on every call reaching that callable: a condition is
  handed only the call's seeds, so one requiring a seed the mount does not
  register (a rename whose condition reads `frozen`) failed every call. Only the
  unfilled-keyword check and the unreadable-signature refusal run on these.
- **Breaking: `reserved=` is now required on `unmet_operation_affordance` and
  `aunmet_operation_affordance`.** A call without it raises `TypeError` rather than
  asking the conditions with the kernel's reserved seeds only, which failed a
  condition reading a registered seed (a tenant, a frozen flag) at describe time
  though dispatch serves it. Pass the mount's `pool_seeds.reserved`.
- **Breaking: `reserved=` is now required on `enforce_affordances` and
  `aenforce_affordances`.** A call without it raises `TypeError` rather than asking
  the conditions with the kernel's reserved seeds only, which failed a condition
  reading a registered seed (a tenant, a frozen flag) for a transport running a
  service without dispatch though dispatch serves it. Pass the mount's
  `pool_seeds.reserved`.

## [0.22.0] — 2026-10-31

### Changed
- **A `SelectorSpec` seated in a `ServiceSpec` as its `instance_selector_spec`,
  `collection_selector_spec` or `output_selector_spec` is refused when it declares
  `permissions`.** Dispatch never asks a nested selector's checks: the spec being
  dispatched is what authorizes, so they guarded nothing while reading as if they
  did. Any declared checks, `Unrestricted()` included, are refused when the
  `ServiceSpec` is built (or derived), with `ImproperlyConfigured` naming the seat.
  Declare the checks on the `ServiceSpec`, or nest `spec.derive(permissions=None)`
  to reuse a selector spec that is also registered or dispatched on its own. A spec
  that nested a selector declaring permissions now raises at construction where it
  used to pass.

### Fixed
- **A pool seed named for a dispatcher-owned value, or registered twice, is
  refused when the registry is built directly.** `PoolSeeds.extend` refused a
  reserved name (`user`, `call_context`, `shapes` with its rename hint) and a name
  registered twice, but `PoolSeeds(seeds=(("shapes", f),))` skipped both checks,
  so a reserved seed reached dispatch and shadowed the dispatcher's own value.
  Both checks now run when the registry is constructed, with the same
  `ValueError` messages, and every name is checked before any resolver, so a
  reserved name still raises `ValueError` when an async resolver is also
  registered. `request` and `view` are not reserved and still register directly.

## [0.21.1] — 2026-10-30

### Fixed
- **A form class that sets a `prefix` commits.** `FormValidator` bound the
  form's data under the bare field names, so a form with a `prefix`, set on the
  class or handed through `form_kwargs`, looked for `entry-title`, found
  nothing, and refused every filled field as required. The data and files are
  now keyed by the form's own `add_prefix`, and an optional file's clear
  checkbox by its widget's name for that, so the form keeps its prefix and an
  `add_prefix` override is followed. The parameters stay the bare field names.

## [0.21.0] — 2026-10-30

### Added
- **A translation catalog, and refusals that read in the active language.**
  Each refusal type's `default_message` (`ServiceError`, `ServiceNotFound`,
  `ServiceConflict`, `ServiceValidationError`, `ActionUnavailable`,
  `DispatchError`, `NotPermitted`, `PrincipalUnavailable`, `InvalidArguments`)
  is now a msgid looked up with `gettext` each time a refusal is built with no
  message of its own, where it was the English text whatever the language. A
  message the caller passes is shown as given, and the class attribute keeps
  the English msgid. The msgids are unchanged, DRF's four included:
  `Not found.`, `You do not have permission to perform this action.` and
  `ListField`'s two length messages. The package ships its source catalog,
  `django_service_specs/locale/en/LC_MESSAGES/django.po`, and no translated
  language; CI regenerates it with `make messages-check` and fails on a
  difference. **List `"django_service_specs"` in `INSTALLED_APPS` for its
  catalog to load**, which reverses the docs' "needs no entry": the package
  still runs unlisted. The docs show how a project keeping one catalog merges
  these msgids into its own with `msgcat` and `msgmerge`. Building a refusal
  with no message now calls `gettext`, so it needs Django's settings
  configured, as the shape check's messages already did.
- **`Validator.unsendable`**, a property on the `Validator` contract returning
  a `frozenset[str]`, empty by default: the fields the Validator requires that
  its `parameters()` leaves out, which no caller can send. A transport can read
  it where it registers a spec and refuse the spec there rather than on every
  call, without a `getattr` fallback for a Validator that does not define it.
  The dataclass, form and pydantic adapters keep the empty default, since each
  declares every field it requires; an adapter whose library can require an
  undeclared field overrides it with a property.
- **`bind_arguments(..., pool_seeds=)`** binds as dispatch binds with the call's
  seeds. A `reflected` read a registered seed fills is no longer demanded of the
  caller, and the caller's value for it is refused as an unknown argument under
  `REJECT` and dropped under `IGNORE`, as dispatch refuses it; a parameter
  dispatch refuses for sharing a seed's name raises `ImproperlyConfigured`. The
  Validator's `ambient` is dispatch's base pool, every seed resolved once for the
  principal against `call_context`, so a `FormValidator` whose `form_kwargs`
  names a registered seed is handed it, where it raised `TypeError` before, and a
  page can check a form scoped by a seed before it posts. A deactivated principal
  is refused with `PrincipalUnavailable` first, before the arguments are
  checked, as dispatch refuses one. Any registry
  passed counts, an empty one too, since the call's `request` and `view` are
  seeds of every pool dispatch builds. Without `pool_seeds` the function is
  unchanged: no seed resolves, every read is checked as declared and `ambient`
  is empty. It still runs no `input_data` or `kwargs` provider, and neither
  resolves the target nor authorizes.
### Changed
- **`check_seeds` refuses an array read with no `items` over a keyword
  annotated with its element.** A `Parameter(..., "array")` that declares no
  `items` takes any element, so a selector annotated `pks: list[int]` behind
  one was handed a query string's strings, and on an HTTP route `?pks=1,3`
  failed inside the selector. Where the keyword the read fills on its own seat
  is annotated `list[X]`, `tuple[X, ...]` or `Sequence[X]`, or one of those
  `| None`, and `X` is neither `Any`, `object` nor a type variable, the read is
  now named in the
  one `ImproperlyConfigured`, beside any other refusal, with a message that
  says to declare `items`. Nothing is derived from the annotation. Each hint
  is resolved on its own, so one that does not resolve leaves only its own
  keyword alone; a bare `list`, an unannotated keyword, a keyword a seed fills
  and one a provider fills or may fill, as the other refusals read a provider,
  are not refused. Dispatch is unchanged: a spec nobody checks still runs.

## [0.20.0] — 2026-10-29

### Added
- **`flat_arguments(parameters, source)`**, in a new opt-in subpackage
  `django_service_specs.flat`: a query string or a form's fields, a `QueryDict`
  or any `MultiValueDict`, read by the declaration into strings and lists of
  strings. An array takes every value of a repeated key, and anything else the
  last; an array of numbers, integers, booleans or decimal strings, or of
  strings whose choices hold no comma, also splits a value on its commas
  (`?ids=1,2`, `?o=title,-pk`), no further than one element past the most it
  takes; a blank is absent unless `""` is a value the parameter can take; and
  Django's `csrfmiddlewaretoken` is dropped. Nothing is coerced: a transport
  merges its route's kwargs into the result and calls `coerce_flat`, so every
  transport reading a flat wire reads it by the same rules. Dispatch never
  imports it.
- **`check_permissions(permissions, *, label)` and `sync_answer(answer, *,
  asked)` are public**, exported from the root, with the behaviour and
  signatures they had. A transport that accepts `PermissionCheck`s on something
  other than a spec, such as a prompt or a view, passes them through
  `check_permissions` and gets a tuple, or `ImproperlyConfigured` naming its
  own `label`, by the rules a spec's `permissions=` gets: an empty sequence, a
  class, a value that is no `PermissionCheck` and an `async def` method are all
  refused. A transport that asks a check itself reads the answer through
  `sync_answer`, so a coroutine, another awaitable or an async generator fails
  closed with `ImproperlyConfigured`, as it does in `authorize`, instead of
  being read as a pass.

### Changed
- **`FormValidator` advertises a `CharField`'s lengths**, so the schema a
  transport lists for a form changes. A `CharField`, or any field extending it
  (`EmailField`, `URLField`, `SlugField`, `RegexField` and the rest), whose
  value Django's `MaxLengthValidator` bounds, from `max_length` or appended by
  hand, now declares the limit as the parameter's `json_schema_extra`
  `maxLength`, and a required one bounded by `MinLengthValidator` declares
  `minLength`: `CharField(max_length=32)` is
  `{"type": "string", "maxLength": 32}` in `parameters_schema` and an MCP
  `tools/list`, where it was a bare `string`. A `ModelForm` field carries its
  column's `max_length`. Only those two validators are read, by exact type, so
  a `SimpleArrayField`, whose `max_length` counts its items, declares no
  length. An optional field's minimum is not declared, since the form takes
  `""` whatever it says, and nor is a `URLField`'s, since the form counts a
  URL with the scheme it adds and takes one shorter than the minimum.
  Nothing about validation changes: the shape check enforces neither keyword,
  and the form still refuses a string past one in its own words and with
  Django's code. An `IntegerField`'s and a `FloatField`'s `min_value` and
  `max_value` stay undeclared, because a declared bound is refused by the
  shape check before the form runs, which would replace the field's own error
  message for it and its other fields' refusals beside it.
- **`parameters_schema` no longer states `"minimum"` and `"maximum"` on a
  decimal string.** JSON Schema applies those keywords to a number instance
  only, so on `{"type": "string", "format": "decimal"}` a validating client
  ignored both and a strict validator such as Ajv could flag them as keywords
  that do not apply. The advertised schema of every decimal changes: a
  django-filter number filter, each side of a numeric range filter, each
  element of a CSV number filter, and any `Parameter(..., format="decimal",
  minimum=...)` now states `"type": "string"` and `"format": "decimal"` and
  no bound. The
  bounds are still enforced: the shape check refuses a decimal past
  `minimum` or `maximum` exactly as before, and the `Parameter` still carries
  them. An `integer` and a `number` still state theirs, scalar or array
  element.

### Fixed
- **`check_seeds` refuses a callable whose signature cannot be read.** A
  service, selector or target selector such as a builtin type (`dict`) let the
  `ValueError` from `inspect.signature` escape, where every other refusal it
  makes is one `ImproperlyConfigured`. It is now refused as one, naming the
  seat and the callable. Dispatch cannot bind a keyword to such a callable, so
  every call reaching it fails. The seat is answered by that refusal alone
  and the other seats are still checked, so one exception still names
  everything the spec gets wrong.

## [0.19.0] — 2026-10-27

### Added
- **`InvalidArguments.missing`**, the sorted names of the call's top-level
  arguments that were left out: those with a message coded `required`, whoever
  stamped it (the shape check, a selector, the Validator adapters). A
  nested object's field and a `many` call's row field are not arguments of the
  call and are never listed, nor is `non_field_errors`. A transport words a
  missing argument from one reading instead of walking `detail` itself.
- **`InvalidArguments.after_authorize`**, a keyword-only constructor argument
  (default `False`) kept as an attribute, `True` on the one refusal `check_call`
  raises after the class-level permission check: a `many` call's refused rows.
  A transport that called `check_call` before charging a rate limit tells a
  refused row, where the caller was admitted, from a refused call without asking
  the checks again. Every refusal before the check, and `dispatch`'s own refusal
  of the same rows, leaves it `False`.
- **`checks_read_arguments(spec)`**, whether any of a spec's permission checks
  declares `arguments` on a question asked before the call's arguments name a
  row: every check's `has_permission`, and `has_scope_permission` too for a
  service spec with no target selector (a create). A transport's filtered
  listing has no arguments to hand a check that declares them; this lets it
  decide without calling the check, answering what a check declares and not what
  it does with `None`. A declaration with `as_kernel_spec()` is read as the spec it compiles
  to, and the reading is `authorize`'s own.
- **`row_affordance_answers(spec, row)`**, exported from the root and from
  `django_service_specs.affordances`: one row's affordances, read off the row
  itself, for a page that holds raw rows - a queryset's instances, a table's
  records - rather than presented dicts. It returns the object `present` adds to
  the row, `{name: {"available": bool}}` with `code` and `reason` when
  unavailable: the first unmet condition in declaration order, and
  `{"available": False}` alone for a row that no longer exists. It takes a
  `SelectorSpec`, a `ServiceSpec` (read through its output selector) or a
  `SpecSource`. A spec that presents no affordances answers `{}`, so a caller
  asking for a name the answer lacks must treat it as not declared. `present`
  reads rows through the same function.
- **`check_seeds(spec, *, pool_seeds=)`**, exported from the root: refuses,
  as `ImproperlyConfigured` naming every offender in a sorted list, a
  declaration that cannot hold as written on a mount registering
  `pool_seeds`. A transport calls it when it registers a spec, rather than
  listing a tool or a route whose calls fail in a way the declaration
  already settled. It refuses a parameter a registered seed or the call's
  own `request` or `view` would meet, which `dispatch` refuses on every
  call, in the words `dispatch` refuses it in; a positional-only parameter
  with no default, and a keyword the service, the selector or the target
  selector requires that nothing fills, each of which fails every call
  reaching the callable (the kernel hands `data` to a service only, and
  `instance` or `collection` only where a target selector resolves one); and
  an optional read over a keyword that requires it, so a call leaving the
  read out, as the declaration says it may, is refused as missing. A seat
  whose provider does not annotate its keys, and a service beside a
  Validator, are not judged for the keywords they require, since either may
  fill one this cannot see.
- **`unreceived_fields(spec, *, pool_seeds=)`**, exported from the root: the
  Validator fields a service takes neither by name, nor through `data`, nor
  through `**kwargs`, so a value sent for one is validated and then reaches
  the service by no route. An answer rather than a refusal, because such a
  spec runs and may mean to: a Validator checking that `password` and
  `confirm` agree returns `password` alone. A transport decides whether to
  refuse, warn or advertise the field anyway. A field named like a
  registered seed reaches the service through `data` alone; a service taking
  a keyword nothing declared explains, or beside a `kwargs` provider that
  does not annotate its keys, is answered for none of its fields.
- **`seed_named_parameters(spec, *, pool_seeds=)`**, exported from the root:
  of a spec's parameters named like a registered seed or the call's
  `request` or `view`, the `reflected` reads the seed fills and the
  parameters `dispatch` refuses on every call. The reader `dispatch` answers
  by, so a transport refusing the spec when it registers it cannot drift
  from the call.
- **`provider_reached(spec)`**, exported from the root: every top-level
  parameter a `kwargs` or `input_data` provider fills or may fill, which the
  shape check does not demand of the caller. A transport building a schema
  reads it rather than restating which seat each provider reaches.

### Changed
- `audience_projection_for_spec(..., name=)` words the two-label refusal in
  the mount's `name`, with or without `overrides`, where it said `Output`
  whatever the spec was called. Without `name` the message is unchanged.
- **A `ServiceSpec` read, a target selector's read or a `ServiceSpec` shape
  named `request` or `view` is refused when the spec is built**, unless it is
  a read marked `reflected`, which the call's own value fills. Dispatch hands
  both names to every callable from the call's context on every mount, so
  such a spec was refused by `dispatch` on every call, with or without a seed
  registered under the name; it is now refused where it is declared, naming
  the parameter in the form `['request']` and ending with `'request' and
  'view' are the call's own, read off its context.`, as dispatch's refusal
  does on a mount registering no seed of either name. Because such a spec
  can no longer be built, every reader handed it raises where 0.18.0
  answered, `bind_arguments`, `spec_input_schema` and `authorize` among
  them, although no call to the spec could run, and a module declaring one
  fails at import. A reflected shape is refused too, since no seat fills a
  shape. A `SelectorSpec`'s own read or shape of either name is not refused
  when it is built, since an output selector's reads and a FilterSet handed to
  `shape_queryset` are no call's parameters; one dispatched on its own is
  refused by `dispatch`, as before. A top-level Validator field of either
  name stays the caller's, as before.

## [0.18.0] — 2026-10-26

### Added
- **The call's `request` and `view` for every callable `dispatch` and
  `adispatch` bind**, read off `call_context`: the very objects the transport
  put there, and `None` for a key it left out. Every stage that declares either
  by name is handed it - a seed's resolver, the selectors (the target selector
  on every route, `resolve_target` included), `extend_queryset`, a FilterSet,
  the providers, a `FormValidator`'s `form_kwargs`, the affordance conditions,
  the preconditions, the run's `progress_reporter`, the service and the output
  selector, and the row services and callable scopes of a nested write. A
  tenant read off the request is `tenant=lambda *, request: request.tenant`. A
  spec callable written for HTTP now binds on every transport rather than only
  on the ones that registered the two as seeds of their own.
- **`CALL_SEEDS`**, the two names, exported from the root beside
  `RESERVED_POOL_SEEDS` and outside it. A transport refusing a caller's
  argument by these names reads it.
- `authorize`, `authorize_target` and `authorize_scope` offer both to a
  permission check that declares one, and `form_keywords`, `bind_arguments`
  (through `form_kwargs`), `enforce_affordances`, `aenforce_affordances`,
  `unmet_operation_affordance` and `aunmet_operation_affordance` read them off
  the `call_context` they are handed, so a page or a listing asks what dispatch
  would. Each already took `call_context`; no signature changes.
- `base_pool` hands a resolver declaring `request` or `view` the one in the
  `call_context` its caller passes in, and a resolver may name `call_context`
  itself. Dispatch passes the call's context in for its resolvers and keeps it
  out of the pool it hands on.

### Changed
- **A spec declaring a parameter named `request` or `view` is now refused at
  dispatch on every route**, with `ImproperlyConfigured`. Transports that
  registered the two as seeds refused such a spec already; django-spec-html,
  which registers neither, accepted one. A `kwargs` provider or an
  `extra_kwargs` key of either name is refused the same way, and so is a
  `ServerArguments` naming either, by `check_server_arguments` and
  `check_call`. A read reflected off a selector's own signature is not
  refused: the call's value fills it, as a registered seed fills one named
  like it, and `server_owned_keys` lists it on every mount.
- **A top-level Validator field named `request` or `view` takes the seat** a
  field named like a registered seed takes: it validates into `data`, is never
  spread into the service's pool under its name, and is not refused. On a
  mount that registers neither, as django-spec-html's, a service declaring
  `request` or `view` beside such a field used to be handed the submitted
  value and is now handed the call's; it reads the field from `data`. A value
  of either name that a Validator returns without declaring it, or binds for
  the call, is refused with `ImproperlyConfigured`, as a provider's key is.
- **The values the kernel fills reach only a callable that names them.** A
  `**kwargs` catch-all at any seat is handed neither, as it is never handed
  `call_context`, and neither is a pool entry: the Validator's `ambient` and a
  presenter's hold neither.
- **A mount that registers `request` or `view` keeps its own.** `PoolSeeds`
  accepts both, by the constructor or `extend()`, and the registered seed is a
  pool entry: the value at every stage and every check, outranking the
  context's, and handed to a `**kwargs` catch-all as any seed is. Another
  seed's resolver on that mount still reads the call's value, since seeds
  resolve against the pool before any seed is written.
- `PoolSeeds.reserved` and `server_owned_keys` keep their published answers:
  neither names `request` or `view` unless the mount registers it.

## [0.17.0] — 2026-10-26

### Added
- **`authorize(..., pool_seeds=)`**, so a transport that admits a request
  before showing a form - and holds the `PoolSeeds` it would hand dispatch
  rather than resolved values - can answer a class-level check that names a
  seed. Only the seeds the spec's `has_permission` checks name are resolved,
  once, for the principal, as dispatch resolves them; a seed no check names
  is never resolved, and none is when a covering grant answers first. Such a
  check previously failed with `TypeError` unless the caller resolved the seed
  it names by hand and passed it as `seeds=`, which `seeds=` still does.
  `authorize_target` and `authorize_scope` take the same keyword for the seeds
  their own question names. Handing `seeds=` and `pool_seeds=` together raises
  `TypeError`, even when a covering grant or `target_checked` would have
  answered the call, and a deactivated principal handed with `pool_seeds=`
  raises `PrincipalUnavailable` before any seed resolves, as dispatch refuses
  one before anything else. A call without `pool_seeds=` behaves as before,
  a deactivated principal included.
- **`form_keywords(spec, principal, *, pool_seeds=, target=, call_context=)`**,
  what a `FormValidator`'s `form_kwargs` returns, for a transport that builds
  the form itself before the call runs, such as a page showing it. It calls
  `form_kwargs` from the pool dispatch would: the principal as `user`, the
  no-op reporter as `progress`, `call_context` (the dict handed in, or a fresh
  one), the target under the name dispatch hands it by, and only the seeds of
  `pool_seeds=` the callable would be handed. Its answer is checked as the
  Validator checks it. A spec whose Validator is not a `FormValidator` is
  refused with `TypeError`, and a `FormValidator` with no `form_kwargs`
  returns `{}`. Where it would resolve a seed for a deactivated principal it
  raises `PrincipalUnavailable` first, as dispatch does.

## [0.16.0] — 2026-10-26

### Added
- **`Presenter.presented_rows(values, context)`**, the method dispatch's
  `present` calls once for a list result, with every row being presented as a
  tuple and the context they share. A transport serving a page presents the
  page's rows, so a Presenter that overrides it can batch a lookup over the
  page - one query for every row rather than one per row. The default is
  `presented(value, context)` for each row, so every existing Presenter,
  `DataclassPresenter` and `PydanticPresenter` included, presents exactly as
  before. `present`, and through it `present_for_audience` and `apresent`,
  refuses an answer that is not a list, or whose length differs from the
  rows', with `ImproperlyConfigured`, because a selector spec's affordances
  are added to each presented row by its position. An `async def
  presented_rows` is refused when the spec is built, as an async `present` or
  `presented` is, and an answer still to be awaited is refused where it is read.
- **`call_context["transport"]` is documented as the family's key for naming
  the transport serving a call**: `"agent"`, which django-spec-agents sets on
  every call, and `"http"` and `"mcp"` for an HTTP and an MCP transport. The
  transport sets it, replacing an entry already there, so a provider, a
  condition or a presenter reads one key under every transport. It is a
  convention only: the kernel neither sets nor checks it and defines no
  constant for it, so a dict built by hand or handed to `dispatch` directly
  has none, and a stage reads it with `.get`. Described in the dispatching
  guide and on `ValidationContext` and `PresentationContext`.
- **A `shapes` pool seed**: what the caller sent for the spec's `shapes`,
  keyed by shape name and read-only - the mapping the presenter reads as
  `PresentationContext.shapes`, so a selector can load what the presenter
  will render, as django-restql's `query` needs. Every callable dispatch
  resolves receives it by naming `shapes`: a selector and its
  `extend_queryset`, a `kwargs` or `input_data` provider, a precondition, the
  run's `progress_reporter`, the service, and a service spec's output
  selector, which is handed the write's shapes. A spec declaring no shapes
  hands an empty mapping. A `**kwargs` catch-all is never handed it, as it is
  never handed `call_context`; an affordance condition naming it is refused
  when declared, since what the caller sent would decide availability; the
  Validator never sees it, and neither context's `ambient` holds it. A
  service spec's target selector is handed an empty mapping on every route,
  not the write's shapes: `resolve_target` checks only the target's own
  parameters, so its lookup has none, and a lookup that read them under
  `dispatch` would find a different row from the one `resolve_target` found.
  A target selector naming `shapes` is not refused, since it is often a
  read's own selector reused.
  It is in `server_owned_keys`, so no transport asks a caller for it.
  Described in the dispatching guide's pool seeds and on the paging page,
  whose example joins a book's author only when the caller chose it.

### Changed
- **Breaking: `shapes` is a reserved pool name**, in `RESERVED_POOL_SEEDS`.
  A read, shape or `many` list named `shapes` is refused when the spec is
  built, and a Validator field of that name when the spec's
  parameters are first read, which is a transport's registration or the first
  dispatch. A provider, overlay or Validator value returned under it is
  refused when the call is dispatched. Rename the declaration for what it
  holds - `fields`, `query` - and have the callable that read it declare
  `shapes` instead; the refusals of a read, shape, `many` list or Validator
  field say so, and the provider, overlay and Validator-value refusals name
  the key without saying it. `PoolSeeds.extend()` refuses a seed of that name
  and says to register it under another. An affordance condition taking a
  parameter named `shapes` is refused at its declaration. A transport or test
  pinning the reserved set exactly sees one more name. A drfs user on the
  kernel route sees it differently: a serializer field named `shapes` leaves
  the input schema, and a required one makes the spec uncallable; a
  `QueryParam` or `UrlKwarg` named `shapes` is refused with drfs's own
  message when the spec is compiled for the kernel, and
  `validate_channel_names` refuses either.
- **`spec_output_schema` promises no field of a row for a spec declaring
  `shapes`.** A shape is the presenter's to apply, and a `fields` selection
  there leaves keys out, so the item now lists no `required` at any depth -
  the item itself, a nested object, an array's rows - wherever it sits: a
  retrieve's item, an array's `items`, or a page's. Every field is still
  described. The `affordances` object dispatch adds to each row stays
  required, with its answers' schema unchanged, and the paging envelope keeps
  its `items`, `page`, `totalPages` and `hasNext`. A spec declaring no shapes
  is described exactly as before, and `output_schema` is unchanged. A caller
  of `spec_output_schema` that read a shaped spec's `required` to learn which
  keys every row carries sees none; `always_present=False` is still how a
  presenter says a key is left out of some rows of a spec declaring none.
  Among the family's transports only django-spec-agents reads this schema,
  and it already advertised a shaped spec's schema this way, so what its
  tools advertise is unchanged.

## [0.15.0] — 2026-10-22

### Added
- **`Parameter.reflected`**, a trailing keyword defaulting to `False`, for a
  read an adapter took off a callable's signature rather than one an author
  wrote. A `reflected` read named like a registered pool seed is filled by the
  seed on every call, and the caller's value for it never reaches the pool,
  under either unknown-argument policy. An unmarked read, or a shape, named
  like a seed is still refused at dispatch. `check_server_arguments` refuses
  binding or withholding a `reflected` read a seed fills, since that would do
  nothing. The field takes part in equality and hashing, and no schema emits it.

### Changed
- **A parameter a provider may fill is no longer demanded of the caller.** A
  read or Validator field that a typed provider fills or may decline, or that
  an untyped provider's values reach, passes the shape check absent. Its
  requiredness is checked where the provider's answer is merged, after the
  class-level permission check, as `InvalidArguments` keyed by the parameter in
  the shape check's wording, and for a Validator field before the Validator
  runs, whichever Validator it is. A required parameter nobody filled is
  refused there, including one the provider declined whose callable has a
  default, which used to run on that default; an optional one is absent. Such a
  refusal is its own `InvalidArguments`: it is no longer one tree with the
  caller's other shape errors, which answer first, nor with the Validator's
  refusals of the call's other fields, which answer once it is supplied. A
  permission check may therefore see `arguments` without such a key, so it
  should read one with `.get`. `check_call` and `bind_arguments` relax the same
  keys, and `check_server_arguments` lets a read or Validator field an untyped
  provider reaches be withheld. `bind_arguments` runs no provider, so it makes
  no presence check for these keys: an absent one reaches the Validator, as a
  field `input_data` fills always did; and it is handed no seeds, so it still
  demands a required `reflected` read that dispatch fills from a seed.
- **A top-level Validator field named like a registered pool seed is
  allowed** on a service spec that is not `many`. It stays the caller's
  argument and is validated into `data`, and it is never spread into the
  service's pool, so the seed keeps its own value.
  `server_owned_keys(pool_seeds=)` leaves such a field out, and
  `check_server_arguments` allows binding it. A field named like one of the
  dispatcher's own names is still refused when the spec's parameters are
  assembled.

## [0.14.0] — 2026-10-22

### Added
- **`ServiceSpec.shapes` and `SelectorSpec.shapes`: the arguments that shape
  the output.** A Parameters group beside `reads`, for what the presenter
  renders rather than what the service does - which fields, a query over the
  rows. It is part of `parameters()`, after the reads and before the
  Validator's (on a `many` spec, before the list), so the schema, the closed
  argument set and the shape check cover it as any argument; it is never
  handed to the Validator, a provider, a selector or the service. What the
  caller sent for it reaches the presenter alone, on
  `PresentationContext.shapes`, whether the presenter is the spec's or its
  output selector's. A name a read, the target selector, the `many` list or
  the Validator also declares is refused, as is a seed's name and a key a
  provider is annotated to fill; so is a nested selector declaring shapes of
  its own, since the outer spec's call is the one presented. A partial call
  keeps a required shape required, as it keeps the reads.
- **`dispatch(call_context=...)`: the call's context, handed to every
  stage.** `dispatch`, `adispatch`, `check_call`, `bind_arguments` and
  `resolve_target` take the transport's `dict` for its scope - a request, an
  agent run - and a fresh one when none is passed. The same object, never a
  copy, reaches every callable that names `call_context`: the selectors and
  their `extend_queryset`, the providers, the preconditions, the affordance
  conditions, the service, the run's `progress_reporter`, the output
  selector, `FormValidator(form_kwargs=)`, the Validator's and the
  presenter's contexts, and a `PydanticValidator`'s field validators, on
  pydantic's `info.context` beside `principal` and `target`. `create_model`,
  `update_model`, `delete_model` and their async twins hand it on to the row
  services and scopes they call, so a nested service reuses what an outer
  stage put there. The kernel writes nothing to it and pre-fills nothing;
  what a transport puts there, such as DRF's `request`, is that transport's
  convention.
- **A permission check opts into the call's context, its arguments and the
  registered seeds by name.** `has_permission`, `has_object_permission` and
  `has_scope_permission` may name `call_context`, beside `arguments`, and
  any registered seed, as a parameter the call does not fill by position;
  `authorize`, `authorize_target` and `authorize_scope` take `call_context=`
  and `seeds=` to offer them. Only the seeds a spec's checks name resolve
  before the checks, and the run reuses those values, so each such seed
  resolves once per call and the check and the service see one value. A seed
  raising `PrincipalUnavailable` there ends the call as a refusal does. A
  parameter the call fills by position never opts in, whatever its name.
- **`call_context=` on `unmet_operation_affordance`, `enforce_affordances`
  and their async twins.** The dict passed, else one the pool carries, else
  a fresh one; two different dicts are refused with `ImproperlyConfigured`.
- **`call_context` on `ValidationContext` and `PresentationContext`: the
  call's context.** One plain `dict` the transport creates for its natural
  scope - a request, an agent run - shared by the Validator and the presenter
  as the same object, so a later stage, and a nested presenter handed the same
  context, reuses what an earlier one put there rather than computing it
  again. It is the stages' to read and write, as a DRF serializer's `context`
  is; the kernel writes nothing to it. A context built by hand gets an empty
  dict of its own. Both fields trail the others and stay out of equality and
  the hash, as `ambient` does, so an existing construction is unchanged.
- **`PresentationContext.shapes`**: what the caller sent for the spec's
  declared shapes, by name and read-only; an argument left out is absent
  rather than `None`.
- **`json_schema_extra` on `Parameter` and `OutputField`.** A mapping of the
  JSON Schema keywords no field spells - a `pattern`, a string's
  `maxLength`, `uniqueItems` - added to that parameter's or field's schema
  node, so an adapter whose library declares more than a Parameter carries
  keeps it on every route. A keyword a field states is refused at
  construction, naming the field to declare it on, whether or not this
  declaration sets that field: on a `Parameter`, `type`, `format`,
  `default`, `enum`, `anyOf`, `const`, the bounds, `minItems`, `maxItems`,
  `items`, `description`, `properties`, `required` and
  `additionalProperties`; on an `OutputField`, `type`, `format`, `items`,
  `enum`, `oneOf`, `const`, `title`, `properties` and `required`. A value
  JSON cannot carry, at any depth, is refused naming its key, and the mapping
  is held as a deep copy. It is advertised, not enforced: the shape check
  never reads it.
- **`ServiceSpec(returns_many=True)`: a service whose own return is a list
  of rows.** The output half of `many`, leaving the input alone: the call
  takes one set of arguments and dispatch presents a return that is not
  `None` as a list, row by row, while `spec_output_schema` describes an array
  of the item, never paged. A `None` return stays one value, so `allow_none`
  still decides whether the schema admits `"null"`. Refused beside an
  `output_selector_spec`, whose kind decides what is presented, and beside a
  `many` spec with none, which presents its return as a list already. A
  transport that pages reads it beside `many`: it pages by the spec, never by
  a result's kind.

### Changed
- **`call_context` is a reserved pool name**, in `RESERVED_POOL_SEEDS`: a
  seed, a provider, an overlay or an argument naming it is refused. A
  transport or test pinning the reserved set exactly sees one more name.
- **`resolve_callable_kwargs` withholds `call_context` from a `**kwargs`
  catch-all.** The call's context reaches a callable only by its name, so a
  catch-all receives the rest of the pool but not the context unless it names
  it too. A caller passing its own pool with a `call_context` key sees the
  difference. It follows that a hand-written service handing its `**kwargs`
  on as a helper's `context=` hands on no call context: one whose nested row
  services should see it names `call_context` and hands it on beside the
  pool, as `create_model` does.

## [0.13.0] — 2026-10-21

### Added
- **`FormValidator(form_class, form_kwargs=...)`: a form whose `__init__`
  takes keywords of its own.** `form_kwargs` is a callable returning a mapping
  of extra constructor keywords, passed beside `data`, `files` and `instance`,
  so a form whose `__init__` requires a keyword, such as one scoping a
  queryset to the caller's tenant or user, validates on every transport where
  it raised `TypeError` before. It binds through the pool as every spec
  callable does: `user` (the principal, on every path), `progress`
  (`null_progress` where the call carries no reporter), the registered seeds,
  and the target under the name the service receives it by - `instance`,
  `None` included under `allow_none`, `collection`, or neither for a create -
  the target itself rather than the copy a `ModelForm` edits. Off dispatch,
  in `bind_arguments` or with a `ValidationContext` built by hand, there are
  no seeds. It is called on each `validate()`, once per
  row on a `many` call, on the thread `adispatch` runs its synchronous phases
  on, so it may query; a query every row shares belongs in a seed. A `form_kwargs` that is not callable is refused with
  `ImproperlyConfigured` when the Validator is built; a return that is not a
  mapping, or that names `data`, `files` or `instance`, for a plain form as
  for a `ModelForm`, is refused with `ImproperlyConfigured` naming it. The
  callable is kept as the `form_kwargs` attribute, for a transport that
  builds the form itself. `parameters()` still reads the class's fields: a
  field `__init__` adds is not a parameter.
- **`ValidationContext.resolved`: the target under its pool name.** A
  read-only mapping, `{"instance": row}` for a spec with an instance selector
  (`{"instance": None}` when one allowing none finds no row),
  `{"collection": rows}` for one with a collection selector, and empty for a
  create, so a callable a Validator resolves through the pool names the
  target as the service receives it. It trails the other fields with an empty
  default and is left out of equality and the hash, as `ambient` is, so a
  context built by hand, positionally or not, is unchanged.
- **`dispatch`, `adispatch` and `bind_arguments` fill
  `ValidationContext.resolved`.** Dispatch fills it from the target it
  resolved, and `bind_arguments` from the `target=` it is passed and the
  spec's selectors, by the rule dispatch names the target by.

## [0.12.0] — 2026-10-21

### Removed
- **The plain-Django HTTP transport now ships as
  [`django-spec-html`](https://artui.github.io/django-spec-html/)**:
  `pip install django-spec-html`. Each name below has left the root `__all__`
  and is imported from `django_spec_html` instead, under the same name:
  `SpecView`, `AsyncSpecView`, `dispatch_request`, `adispatch_request`,
  `error_response`, `request_arguments`, `request_principal`,
  `route_arguments`, `add_argument_errors` and `UnsupportedMediaType`. So
  `from django_service_specs import SpecView` becomes
  `from django_spec_html import SpecView`. The module
  `django_service_specs.http` is gone with them. There is no re-export and no
  deprecation period: the kernel cannot import a package that depends on it.
  No setting and no check id goes with it: `SERVICE_SPECS_MAX_ARRAY_LENGTH`
  is still read here, by the shape check and the schema, and
  django-spec-html's request reader reads the same key under the same name.
  The kernel functions that reader is built on, `coerce_flat`,
  `check_requested_input`, `refusal_messages` and the rest, stay exported from
  the root.

## [0.11.0] — 2026-10-20

### Removed
- **The management command, and everything only it read, now ships as
  [`django-spec-cli`](https://artui.github.io/django-spec-cli/)**:
  `pip install django-spec-cli`. Each name below has left the root `__all__`
  and is imported from `django_spec_cli` instead, under the same name:
  `SpecCommand`, `ExitCode` (also gone from `django_service_specs.types`),
  `exit_code_for`, `render_result`, `render_table`, `render_json_lines`,
  `wants_table`, `ParameterDescriptor`, `describe_parameters`,
  `add_spec_arguments`, `parsed_arguments` and `unguarded_message`. So
  `from django_service_specs import SpecCommand` becomes
  `from django_spec_cli import SpecCommand`. The modules
  `django_service_specs.commands`, `django_service_specs.types.exit_code` and
  `django_service_specs.checks` are gone with them. There is no re-export and
  no deprecation period: the kernel cannot import a package that depends on
  it.
- **The setting `SERVICE_SPECS_COMMAND_OUTPUT` is no longer read.** Its
  replacement is django-spec-cli's `SPEC_CLI_OUTPUT`, which takes the same
  `"auto"`, `"table"` and `"json"`; a project still setting the old name gets
  the default format, with nothing raised.
- **The system checks `django_service_specs.W001` and
  `django_service_specs.W003` are no longer emitted.** They are
  `django_spec_cli.W001` and `django_spec_cli.W003` now, registered by listing
  `"django_spec_cli"` in `INSTALLED_APPS`, so a `SILENCED_SYSTEM_CHECKS`
  entry naming the old id needs the new one. Listing `"django_service_specs"`,
  or `"django_service_specs.apps.DjangoServiceSpecsConfig"`, still works and
  now registers nothing. `unguarded_specs`, `UnguardedSpec` and
  `UnguardedReason`, the registry fact those checks report, stay here,
  exported from the root as before.

## [0.10.0] — 2026-10-20

### Added
- **`ServiceSpec.derive(**changes)` and `SelectorSpec.derive(**changes)`: a
  variant of a spec without restating it.** Returns a new spec of the same
  class with the named fields replaced and every other field equal to the
  base's (the same object, except a read's `reads`, which the constructor
  rebuilds when it has a `filter_set`), built through the constructor, so every check a fresh declaration
  passes runs again on the result, the combinations included. The base is
  never changed. A field is replaced, never extended: `reads=` is the
  variant's whole `reads`, and a read's `filter_set` filters follow whichever
  `reads` it declares. A name that is not one of the spec's own fields - a
  misspelling, a method's name, a private field the constructor writes for
  itself - is refused with `TypeError` naming it.
- **`SpecRegistry.replace(name, spec)`**, a view like `by_tag`, `subset` and
  `merge`: a new registry with `spec` under `name` in place of the spec
  registered there, keeping the entry's tags and its place in the order and
  sharing every other entry. The source registry is unchanged. The
  replacement is checked as `register` checks a spec, and a name that is not
  registered raises `KeyError`. With `derive`, it is how one transport serves
  a variant of an operation under the operation's own name.
- **`REFUSALS` and `unanswered_refusals(answers, *, unanswered=None)`: one
  check that a transport's refusal-to-outcome map is total.** `REFUSALS` is
  every refusal the kernel defines, both family bases and `ServiceConflict`
  included, and not a refusal a transport defines itself, such as
  `UnsupportedMediaType`. `unanswered_refusals` takes the map as it is
  written - an ordered table of `(refusal class, outcome)` rows read by
  `isinstance` with the first match winning, or a callable given one
  instance of each refusal - with `unanswered=` naming the outcome that is no
  answer, so a table row holding it answers nothing below it either - and
  returns a tuple of findings, so a transport asserts `== ()` from its own
  suite. Each is a frozen `RefusalFinding`: the refusal it is about, its
  `RefusalFindingKind`, and for a shadowed row the row above it, with `str()`
  giving the finding in a sentence. A transport allowing a gap on purpose
  filters by refusal or kind, never by the words. Three kinds: `UNANSWERED`,
  a refusal nothing answers; `BARE_BASE`, a base answered nowhere while every
  refusal under it is, since either base may be raised bare; and
  `SHADOWED_ROW`, for a table, a row below a row of its own base or a repeat of
  an earlier row, which never answers. Each transport keeps its own
  vocabulary: an exit code, a status and a run state stay its own.
- **Seven readings the kernel's transports share are public, so a
  transport outside this package makes them the same way**, each exported
  from the root and from its subpackage: `is_deactivated`, the one rule for
  a principal that may not act; `relax_partial`, what a partial call may
  leave out; `refusal_messages(value)` and `NON_FIELD_KEYS`, how a refusal
  of arguments is read as paths to messages; `expected_type_refusal(kind)`,
  the refusal of a value of the wrong kind, over a closed set of eight keys;
  `max_length_in_force`, the most elements an array takes; and
  `clean_held_to_their_columns`, a bound form validated as its `full_clean()`
  does, with a number no integer column holds refused in Django's words
  rather than handed to the database driver. Each is the one object the
  kernel's own readers call, so a transport reading it cannot drift from
  them.

### Changed
- **A selector raising Django's `Http404`, as `get_object_or_404` does, is a
  missing row**, on `dispatch` and `adispatch` alike, where it used to escape
  both to the transport. A RETRIEVE's `Http404` is what its `DoesNotExist` is:
  `DispatchResult(kind="not_found")`, or `None` under `allow_none`, and a
  write's instance selector raising one is not found before the service runs.
  A LIST raising `Http404`, usually of a parent row it looked up first, is
  `not_found` whatever `allow_none` says, and so is a write's collection
  selector, before its scope check and on `resolve_target` too. A
  `DoesNotExist` escaping a LIST is still a fault inside the selector and
  raises. An output selector runs after the write, so a LIST one raising
  `Http404` now raises a `RuntimeError` chained from it, a fault on every
  transport, where the bare `Http404` was answered 404 by the kernel's HTTP
  views and by DRF although the write had happened; a RETRIEVE one's is its
  `None`, as its `DoesNotExist` is. Only the selector's
  own raise counts: an `Http404` from its `extend_queryset` passes through on
  both entry points, as before.
- **`unguarded_specs` and `UnguardedSpec` now live in
  `django_service_specs.registry`**, as they read a registry and nothing of the
  management-command layer, so a transport other than the command can call
  them without importing it. Both are still exported from
  `django_service_specs` itself, so a root import is unchanged; the module
  paths `django_service_specs.commands.report.unguarded_specs` and
  `...unguarded_spec`, and the two names on `django_service_specs.commands`
  and `commands.report`, are gone, though the API reference has listed them
  there since 0.7.0: import them from the root or from `registry`.
  `unguarded_message` stays under `commands`.
- The docs index states the package's three layers: core, the import
  closure of dispatch and the registry with authorization always on; opt-in
  modules, which core never imports and no setting switches; and transports,
  which only wire. It names `typing_extensions` beside Django as a
  dependency, says `djangorestframework-services` is the DRF adapter over
  this kernel, and that the MCP server and Pydantic AI toolset reach specs
  through it today.
- **The package and its suite are simpler, with no behaviour a caller can
  rely on changed.** Duplicated bodies became shared helpers, comments that
  restated the code or told its history went, and repeated tests became
  parametrised ones with every case kept. Three changes reach past a private
  name: `resolve_callable_kwargs` returns its keyword arguments in the order
  the callable declares them, where the order was arbitrary;
  `adapters.dataclass.utils` no longer re-exports `scalar_type`, so import it
  from `adapters.utils`; and `relations.utils.validate_relation_services`
  takes the spec and reads its mappings off it, as
  `validate_relation_services(spec, *, label)`.

### Fixed
- **`clean_held_to_their_columns` leaves the form as it found it.** It took
  a model choice field sent a key past its column off the form while the
  form validated, and put it back only if validation returned, so a
  `clean()` raising anything but a `ValidationError` left the form without
  that field. It also left its column check wrapped round the form's
  `_post_clean` for good. Both are now restored whether validation returned
  or raised: the form keeps every field it had, in its order, and its own
  `_post_clean`.

## [0.9.0] — 2026-10-16

### Added
- **`ServerArguments`: declared parameters a transport answers for itself.**
  A frozen value of `values`, which outrank whatever the caller sends under
  those names, and `withheld` names, which are taken from no one, so the
  parameter is absent and the callable's own default answers. `names()`
  returns both together. `values` is copied into a read-only mapping of its
  own when the value is built, so nothing added after the check reaches a
  call, and the value still copies, deep-copies and pickles; `withheld` is
  held as a `frozenset`, and a bare string for it is refused with
  `TypeError`.
- **`check_server_arguments(spec, server, *, pool_seeds=...)`**, for a
  transport to call once when it is built. It raises `ImproperlyConfigured`,
  naming the spec's callable, for a name that is no top-level declared
  parameter (so a field inside a `many` spec's rows cannot be bound), a name
  both bound and withheld, a name a pool seed occupies, a name a typed
  provider fills or may decline (the spec's `kwargs`, a service spec's
  `input_data` and its target selector's `kwargs`, whose answer dispatch
  keeps over the bound value on any call where it gives one), a withheld
  name no call could then do without, and a bound value its own parameter
  refuses. A withheld name cannot be done without when the shape check
  demands it, read as dispatch relaxes a `partial` spec, or when it is a
  read the callable receiving it declares with no default of its own:
  dispatch applies no declared default, so the callable's is the one that
  answers. Bound values take the wire's spelling, so a `uuid.UUID`, a `date`
  or a `Decimal` for a string parameter fails here, at startup.
- **`apply_server_arguments(spec, arguments, server)`**, for a transport to
  call on every call before `dispatch` or `adispatch`. It returns a new dict:
  the caller's value for every bound or withheld name is dropped first, so a
  value sent for a name the caller was never offered cannot refuse the call,
  and then the bound values are laid over the rest, as the shape check hands
  them on. A bound value that fails its own parameter is raised as
  `ImproperlyConfigured` with the shape check's refusal as its cause, never
  as `InvalidArguments`, since no caller can correct it. Neither `dispatch`
  nor `spec_input_schema` takes a binding: a transport applies the helpers,
  and subtracts `names()` from the input schema it builds, beside
  `server_owned_keys`.
- **`format="uuid"` on a string parameter or output field.** The shape check
  refuses a string that spells no UUID - `"null"`, `"undefined"`, the
  parameter's own name, a value padded with whitespace - with `"Enter a
  valid UUID."` and the code `invalid`, on every route, where a lookup
  handed one raised Django's `ValidationError` from inside the ORM. The
  reference is `models.UUIDField.to_python`, the parse a lookup on a UUID
  column runs, so hyphenless, braced, upper-case and `urn:uuid:` spellings
  pass. A UUID that passes is handed on in its canonical spelling,
  `str(uuid.UUID(value))`, so every reader sees one; it is still a string,
  as a date's is, and a `uuid.UUID` object is refused as not a string.
  A `Parameter`'s declared `choices`, and the keys of its `choice_labels`,
  are held in the same spelling, so a listed id matches its value in any
  spelling and the schema advertises the canonical one; a choice that spells
  no UUID is kept as listed. Two spellings of one id become one choice, in
  the first one's place and with its label, so the schema lists the id once;
  no other repeat is collapsed. An `OutputField`'s choices are held and
  collapsed the same way, the first display winning, so its schema and the
  display a row is spoken with are keyed by the spelling `str()` gives a
  model's UUID; an output value is not canonicalised. The
  schema states it as `{"type": "string", "format": "uuid"}`. An array's
  element takes no `uuid` format; `decimal` stays the one an element takes.

## [0.8.0] — 2026-10-14

### Added
- **`OutputField` takes `any` as its type**, as `Parameter` does, for a value
  whose JSON type is open: a computed field, a JSON column. `output_schema`
  describes it as `{}`, with its `title` when it has a label, and never as a
  string it may not be. As on `Parameter`, an `any` field lists no choices, and
  an array of any element declares no `items` rather than `items="any"`, which
  is refused. A formatter over a property that states nothing about its value
  - `{}`, or annotations such as a `title` alone - keeps admitting the null
  it passes through unformatted; one carrying a `$ref`, a composition or a
  shape is read as before.
- **`Validator.supports_partial` may be set per instance.** It is declared
  as an ordinary `bool` attribute rather than a `ClassVar`, so an adapter
  whose answer depends on what it was built over sets it in `__init__`, and
  a `ServiceSpec` declaring `partial=True` over an instance answering `False`
  is refused when it is built, as one over a class answering `False` is. The
  bundled dataclass and pydantic Validators keep their class-level `False`.
- **`Validator.validated_many(rows, context, *, many_argument)`**: what
  dispatch asks of a `many` spec, once for the whole list, where it called
  `validated()` per row. `rows` maps each row's index in the caller's list
  to its arguments, after the shape check and with `input_data` merged in;
  a row the shape check refused is not among them. It returns the call's
  `Validated`, with the rows' values under `many_argument` alone, the list
  as `data`, and a `pool` bound once for the call, which now reaches a
  `many` spec's service. Its refusal is the list's own node: failing rows
  by index, and a message about the whole list under `non_field_errors`,
  which dispatch reports after the rows and beside the shape check's
  refusals, in index order whatever order they were raised in. Where that
  node carries the list's own message it mixes `int` keys with a string one,
  so `json.dumps(..., sort_keys=True)` over it raises `TypeError`. The
  default is the per-row loop dispatch ran before, so every existing
  Validator behaves as it did, and a value one row binds is still refused. A
  Validator whose library validates a list as one overrides it. An override
  returning values under any other name is refused, and one declared
  `async def` is refused when the spec is built.
- **`ValidationContext.ambient`**: the call's resolved seeds, as a mapping
  read-only at its top level, whose values are the call's own live objects
  and must not be mutated - `user`, `progress` and every seed registered through
  `PoolSeeds`, such as an HTTP adapter's `request` - so a library whose
  validation reads what its caller registered, as a serializer reads its
  context, finds it there. `dispatch` and `adispatch` fill it, on a single
  call and on every row of a `many` call alike; it holds no argument, no
  validated value and not the target. It trails the other fields with an
  empty default and takes no part in equality, so a context built by hand,
  and the one `bind_arguments` builds, which is handed no seeds, are as
  they were.
- **`PresentationContext` and `Presenter.presented(value, context)`**: a
  Presenter can read the call it renders for. `dispatch` and `adispatch`
  carry a `PresentationContext` on the `DispatchResult` as `context` - the
  principal, the target a service spec resolved (`None` for a create and
  for a selector spec), and the call's resolved seeds as `ambient`,
  read-only at its top level, its values the call's own live objects - and
  `present`, `apresent` and `present_for_audience` hand it to `presented()`
  with each value. `presented()` is `present(value)` by
  default, so every existing Presenter is unchanged; one whose library
  renders under a context overrides it. A method of its own rather than a
  keyword on `present()`, so no Presenter written against `present(value)`
  stops being one and nothing inspects a signature. `DispatchResult.context`
  is `None` on a result built by hand and takes no part in equality. An
  `async def` `presented` is refused when the spec is built, as an
  `async def` `present` is.
- **`extra_kwargs=` on `dispatch` and `adispatch`**: a transport's per-call
  service keywords, merged beneath the spec's `kwargs` provider, so a view's
  per-request hook needs no spec rebuilt for the call. The spec's provider
  wins on a clash. It is read as the provider's return is: an `UNSET` entry
  is dropped, a key the provider is annotated to fill is the provider's
  alone, and a key naming a seed is refused. So is a key naming a parameter
  the spec declares - a read, a Validator field, a target selector's read, a
  `many` spec's list - unless its value is `UNSET` or the spec's typed
  `kwargs` provider fills it: the caller's value for a parameter is what the
  permission checks and the target selector see, so the value authorized is
  the value run. Those refusals are static, turning on the spec alone. The
  overlay is the lowest of three tiers: beneath the spec's provider, and
  beneath the values the Validator computed and the pool it bound, so a key
  among those is left to the Validator and the overlay's entry is dropped
  for that call, never refused - whether a Validator computes a key can turn
  on the request. It reaches a selector spec's selector and a service spec's
  service, never a target or output selector. There is no overlay for the
  Validator's input; a transport merges such values into `arguments`.
- **A permission check can read the call's arguments.** A
  `PermissionCheck` method that declares a keyword `arguments` - on
  `has_permission`, `has_object_permission` or `has_scope_permission` - is
  handed the call's shape-checked arguments at that question, as a read-only
  mapping whose values are the call's own objects, which a check must not
  mutate: what an HTTP permission class reads off the view's captured
  kwargs. The base methods do not declare it, so every existing check keeps
  its signature, stays a valid override under a type checker, and is asked
  exactly as before; opt-in is by name. The callable dispatch calls is the
  one read, so a callable set on the instance or a mock patched over the
  method answers for its own signature. Behind decorators the
  `functools.wraps` chain is read a layer at a time: a layer spreading
  `**kwargs` passes the keyword on, so it is handed only where a layer names
  it before any layer without `**kwargs`, and a forwarding decorator keeps an
  opted-in check opted in. A callable with no signature to read, such as a
  builtin behind `functools.partial`, is asked as one that never opted in. A
  check that needs the arguments decides for itself what `None` - a transport
  calling `authorize()` without them - means. A `many` call's rows are not
  among them, since they are validated after every check. `dispatch`, `adispatch`,
  `check_call` and `resolve_target` hand them over, and `authorize`,
  `authorize_target` and `authorize_scope` take them as `arguments=` for a
  transport that calls them itself.

### Changed
- **`ModelT` is a pinned import path.** The type variable `ChangeResult` is
  generic over, `django_service_specs.mutations.change_result.ModelT`, is
  read by a downstream subclass that parameterizes `ChangeResult` with it,
  so its module, name, bound (`Model`) and place as `ChangeResult`'s only
  type parameter are now held by the surface test. It stays importable from
  that module alone, not from the package root.
- **No module imports another back, at any depth.** A nested write persists
  each related row through the same create or update that is writing its
  parent, and that recursion was the one import ring the package still had:
  each of `create_from_input`, `update_from_input` and their async siblings
  imported `mutations/utils.py`, which imported each of them back inside the
  function writing a row. The bodies of the four, the relation writers they
  call, the row create and update those call back and the delete cascade over
  owned relations now live in one private module,
  `django_service_specs.mutations.nested_writes`, and the four entry points
  are thin callers of it. No public import path or signature changed, and no
  call returns or raises differently. Private helpers moved from
  `mutations/utils.py` to that module, and five that both modules read lost
  their leading underscore. A nested row no
  longer looks up the entry point on its module at call time, so a patch of
  `django_service_specs.mutations.create_from_input.create_from_input` or a
  sibling now sees the top-level call only. The test of the import graph now
  allows no ring at all.

## [0.7.0] — 2026-10-14

### Added
- **`SpecCommand`**: a registry of specs as one management command, declared
  by subclassing in a project's own `management/commands/` module and naming
  `registry`. It runs as `manage.py <command> <spec> --as-user PK [--json |
  --table] [--option value ...]`: one subcommand per registry entry (each `_`
  shown as `-`), built on every run so `--help` lists them all. Options are
  derived from the spec's parameters, less the keys the server fills; argv
  values stay strings and `coerce_flat` coerces them, a boolean takes
  `--flag`/`--no-flag`, an array is a repeated option, and a nested or file
  parameter gets no option (the subcommand's epilog names them). No option is
  matched by a prefix. `dispatch` enforces the permission checks for the user
  `--as-user` names: the command passes no `Grant` and opens no transaction.
  The command is a mistake-prevention and attribution surface, never an
  authorization boundary. It is sync only, and `pool_seeds` on the class names
  the seeds the specs' callables are resolved with, as `SpecView.pool_seeds`
  does. `resolve_as_user` is the overridable lookup (by primary key, through
  `resolve_principal`); an override answering `None` or an anonymous user is
  refused with exit status 5, so no run goes unattributed.
- **`ExitCode`, `exit_code_for`**: the exit status a refusal ends a run with,
  a published contract (0 success, 1 error, 2 usage, 3 invalid arguments, 4
  not permitted, 5 principal unavailable, 6 not found, 7 conflict, 8 input
  required, 9 refused by the operation). `AdditionalInputRequired` has its
  own code because a command line cannot ask: the message names the options
  to run it again with.
- **Output**: `render_result`, `render_table`, `render_json_lines` and
  `wants_table`. A result is a table for a terminal and JSON Lines for a pipe;
  `--table` and `--json` choose, then the `SERVICE_SPECS_COMMAND_OUTPUT`
  setting (`auto`, `table` or `json`), then whether stdout is a terminal.
  JSON Lines writes each row as presented, streamed, with the three Unicode
  line breaks JSON leaves raw escaped.
- **The argv functions** `describe_parameters` (with `ParameterDescriptor`),
  `add_spec_arguments` and `parsed_arguments`, public so a host's own command
  reads a spec's parameters by the same rules. `add_spec_arguments` refuses a
  parameter whose option another already claims or the command owns.
- **`unguarded_specs`, `UnguardedSpec`, `UnguardedReason`,
  `unguarded_message`**: the specs of a registry that authorize nothing,
  because every check it declares is `Unrestricted` or a subclass of it.
  `manage.py <command> --explain` prints them and runs no spec.
- **The `django_service_specs` app**: listing it in `INSTALLED_APPS` registers
  a system check over every `SpecCommand` of the installed apps.
  `django_service_specs.W001` names each spec a command serves that authorizes
  nothing, as a warning, never an error: an open spec is a choice. W003
  reports a command that could not be loaded or whose parser could not be
  built, since without the check nothing would load it until an operator ran
  it. The package needs no app entry to be used; the entry adds only the
  check. `call_command` skips system checks, so a test reaches this one
  through `call_command("check")`.
- The commands documentation page, and an "Open specs, reported" section in
  the registry page.

### Changed
- **Module paths moved; every name importable from `django_service_specs` is
  unchanged.** The nine enums now live in `types/`, one file each:
  `SelectorKind`, `FieldAudience`, `UnknownArguments`, `RelationMode`,
  `RelationOrphan`, `RelationPhase` and `RelationOutcome` (from `specs/`,
  `output/`, `validation/`, `relations/` and `mutations/`), beside the new
  `ExitCode` and `UnguardedReason`. `is_async` moved from `services/` to
  `types/`. The eight model write helpers (`create_model`, `update_model`,
  `delete_model`, `delete_collection` and their `a` forms) moved from
  `services/` to `mutations/`, which ends the import cycle between those two
  packages. `filters/` moved to `adapters/filters/`, beside the other adapters.
  A project importing by a deep path (`django_service_specs.specs.selector_kind`)
  or from a subpackage (`django_service_specs.services` for `is_async` or
  `create_model`, `django_service_specs.filters`) updates the path; one
  importing from the package root changes nothing.
- **Further module paths moved, and three typing changes, to break the import
  rings between packages.** `authorize`, `authorize_scope`, `authorize_target` and `Grant`
  moved from `authorization/` to `dispatch/`, as did
  `audience_projection_for_spec` from `output/`; they take a spec, so they sit
  above the packages a spec is made of. `Parameter` (with `JSON_TYPES`,
  `PARAMETER_TYPES` and `FORMATS`) moved into `parameters.parameters`, and
  `OutputField` into `output.output`, because each pair holds the other and
  can only share a file or a guarded import. The `spec` argument of
  `PermissionCheck.has_permission`, `has_object_permission`,
  `has_scope_permission` and `Unrestricted.has_permission` is now `Any`, as
  every example already wrote it: a subclass may still annotate it with the
  two spec classes. `ServiceSpec` gains a base class, `AffordanceDeclarer`
  (`django_service_specs.types.affordance_declarer`, not exported from the
  root), and `SelectorSpec.affordances` is annotated with it. No
  `if TYPE_CHECKING:` guard remains in the package and none may be added: a
  lint rule and a test of the package's import graph, which reads imports at
  every depth, hold both. The one recursion left is the nested-write entry
  points and `mutations/utils.py`, which import each other and are named in
  that test.

## [0.6.0] — 2026-10-14

### Added
- **`SpecSource`, `kernel_spec`**: any object with an `as_kernel_spec()` method
  is taken wherever a spec is, and read as the spec it compiles to. The
  compile runs once per object and is cached by identity, so a `Grant` minted
  for the object covers dispatching it again. `ServiceSpec` and
  `SelectorSpec` answer `as_kernel_spec()` with themselves. An object that
  cannot be weakly referenced, has no callable `as_kernel_spec`, or compiles to
  something that is not a spec is refused with a `TypeError`; `SpecRegistry`
  and the views also refuse an object that answers itself but is neither
  spec class. It reaches
  `dispatch`, `adispatch`, `check_call`, `present`, `apresent`,
  `resolve_target`, `dispatch_request`, `adispatch_request`,
  `enforce_affordances`, `aenforce_affordances`, `operation_affordances`,
  `unmet_operation_affordance`, `aunmet_operation_affordance`,
  `bind_arguments`, `check_requested_input`, `spec_input_schema`,
  `spec_output_schema`, `can_present_nothing`, `server_owned_keys`,
  `present_for_audience`, `audience_projection_for_spec`, `authorize`,
  `authorize_target`, `authorize_scope`, `shape_queryset` and `SpecRegistry`.
- **`check_call`**: the prelude of `dispatch` run alone, keyword for keyword
  and in its order: a deactivated principal refused, a parameter a registered
  seed occupies refused, the shape check, then the class-level permission
  check. It returns the checked arguments and the grant, and runs no query of
  the kernel's own, so a queue can refuse a call at enqueue exactly as
  `dispatch` would at the worker. It is `bind_arguments`' complement, which
  validates and does not authorize. It runs no lookup, object-level or scope
  check, no Validator, no affordance and no precondition.
- **`check_requested_input(spec, schema)`**: refuses an
  `AdditionalInputRequired.schema` that some route could not ask or could not
  hear answered, so a service asks the same question on every route or on
  none. It reads the spec's top-level `parameters()` and runs no query, and
  raises `ImproperlyConfigured` naming the key for a key no top-level
  parameter declares (on a `many` spec the top level is the list and the
  spec's `reads`, so a key declared only inside a row is refused), a key a
  provider is annotated to fill or a registered seed occupies (dispatch would
  drop the answer; it takes `pool_seeds` as `dispatch` does), a fragment that
  is not a schema object, a shape an MCP elicitation form cannot render
  (anything but `string`, `number`, `integer`, `boolean` or an array of enum
  values), and a `type` the declared parameter would refuse. A `schema` of
  `None` asks nothing and passes. `dispatch_request` and
  `adispatch_request` call it before writing a 422 body, so a schema nobody
  could answer is the service's `ImproperlyConfigured` rather than a
  well-formed answer that cannot be answered.
- **`register_row_error(error_class, read_detail)`** re-roots a refusal class
  this package cannot name under the row that raised it, as a relation write
  does its own. The reader returns the class's detail, which lands at the
  row's address (a list or string under `non_field_errors`), and the class is
  rebuilt from the re-rooted tree at every row the refusal passes. The
  nearest registered class in the method resolution order answers.
  Registering the same pair again does nothing; a second reader, or a class
  overlapping one the kernel re-roots already (`ServiceValidationError`,
  `InvalidArguments`, `ValueError`, `TypeError`, Django's `ValidationError`) or
  a base of one of them such as `Exception`, is refused.
- **`create_model`, `update_model`, `delete_model`, `delete_collection`** and
  their async forms **`acreate_model`, `aupdate_model`, `adelete_model`,
  `adelete_collection`** build the service an operation would otherwise write
  as one helper call on the relation layer. They return the row, or `None`
  for a delete, open no transaction, and take the rest of the pool, which the
  three model services hand on as the helper's `context`. `delete_model` runs
  `delete_relations` before the delete or `soft_delete`, and refuses a value
  that is not a relation spec when the service is built. `relations=` is the
  one map.
- **`CreateService`, `UpdateService`, `DeleteService`, `ListSelector`,
  `RetrieveSelector`, `Selector`, `AsyncSelector`**: typing Protocols naming
  the shapes `dispatch` calls a service or selector with; every other pool key
  arrives through `**extras`. **`implements`** states which one a callable
  conforms to, an identity decorator so a type checker such as ty reports
  drift at the decorator. **`NoInput`** fills a Protocol's input type for a
  service that reads none.
- **`combine_progress`**: one progress reporter that hands each report to
  several sinks. A sink that raises neither silences the sinks after it nor
  reaches the service.
- **`aenforce_affordances`, `aunmet_operation_affordance`**: the async twins
  of the sync affordance helpers. They answer every condition in one
  thread-sensitive hop, and make none for a spec with nothing to ask.
- **`can_present_nothing`**: whether a spec's dispatch may present `None`,
  the answer `spec_output_schema` already used, exported so a transport
  writing its own output schema gives the same one.
- **`request_principal`, `route_arguments` and `NON_FIELD_ERRORS`** are
  public, from the root and their subpackages. The first two are how the HTTP
  entry points read the principal (a deactivated account refused before
  anything else is read) and the route (merged last, uncoerced, an undeclared
  kwarg raising `ImproperlyConfigured`), so a host's own view reads a request
  by the same rules. `NON_FIELD_ERRORS` moved from `parameters/utils.py` to
  `parameters/non_field_errors.py`.
- **`RegisteredSpec.agent_contract`**: read-only, the registered object's own
  `agent_contract()` when it has one and `None` for every kernel spec. The
  entry keeps the object as registered.
- **`UnknownArguments.PASSTHROUGH`**: a member kept as a name and refused as
  a policy. Every function that takes a policy raises `ValueError` for it
  rather than running it as `IGNORE`.

### Changed
- **Breaking: `SpecFormView` is removed.** It moves to a separate package for
  server-rendered pages; this one serves the plumbing, not the pages a person
  reads. `add_argument_errors` stays, for placing a refusal on a host's own
  bound form.
- **Breaking: `annotate_output_schema` keeps a formatted property's null in
  the spellings below.** It reads a null stated as an `anyOf` member (how a dataclass
  field typed `X | None` is described), as `None` in an `enum` or a `const` (a
  nullable choice) and as a `oneOf` entry (a labelled nullable choice), as well
  as in a type list. A formatted property that admits one is restated as
  `[produces, "null"]`, so the schema no longer refuses the null the server
  serves. An `enum` in the formatter's own `schema` fragment lists `None` too,
  and a `const` there becomes an `enum` of that value and `None`. Schemas
  supplied from outside, such as those written for a
  `ChoiceField(allow_null=True)` or a dataclass walk, change; this package's
  own `output_schema` already stated the null in the type, so its formatted
  nullable fields change only when their formatter declares an `enum`.
- **`ValueFormatter.timestamp()` reports a date-time that names no real moment
  as stored.** A string Django's parser refuses with `ValueError` (the thirtieth
  of February, a thirteenth month, a 25th hour) is returned unformatted instead
  of raising, so one bad row no longer fails the page it is paged onto. It was
  documented and tested as raising.
- **`SpecRegistry`** keeps a registered declaration as registered, classifies
  it by what it compiles to, and refuses one that compiles to an unguarded spec
  as it refuses an unguarded spec. `SpecRegistry.specs()` and
  `RegisteredSpec.spec` may therefore hand back a non-kernel object.
- **A `Grant` compares specs as compiled.** A grant minted from a declaration
  covers dispatching that declaration or the spec it compiles to, and each
  permission check is asked about the compiled spec. `Grant.covers` can raise
  `TypeError` where it returned `False`, for a grant holding something that is
  not a spec or an object that cannot be weakly referenced.
- **`enforce_affordances` raises `TypeError` for a `SelectorSpec`**, and
  `aenforce_affordances` raises the same, whatever the selector spec declares;
  the async path used to return `None` for one declaring nothing.
- **Breaking: `dispatch_request` and `adispatch_request` raise
  `ImproperlyConfigured` for an asked schema no route could hear** (an
  undeclared key, a server-filled one, an unrenderable shape or a type the
  parameter disagrees with, per `check_requested_input`), where they wrote it
  into a 422 body; a client now sees a 500, and the service is what to fix.
- **`SpecView` and `AsyncSpecView` serve a `SpecSource` as their `spec`**,
  compiled when `as_view()` runs; a declaration that does not compile is
  `ImproperlyConfigured` there. The message for a view given no spec now says
  what a spec is. `shape_queryset` takes a source too, and raises `TypeError`
  for a `ServiceSpec` where it raised `AttributeError`.
- `UnknownArguments` has three members; iterating it yields `PASSTHROUGH`.

## [0.5.1] — 2026-10-14

### Added
- `CodedMessage`, a `str` carrying a `code`, and every refusal the kernel and
  its shipped adapters make is one: the shape check's, `coerce_flat`'s,
  `request_arguments`', dispatch refusing a read a selector asks for and
  nothing filled, a FilterSet's, a relation write's, and
  `DataclassValidator`'s, `FormValidator`'s and `PydanticValidator`'s. The
  code is the one a DRF field gives the same
  mistake - `required`, `null`, `invalid`, `not_a_list`, `max_value`,
  `min_value`, `invalid_choice`, `max_length`, `min_length` - plus `unknown`
  for a key refused under `REJECT` and `parse_error` for a body that is not
  JSON. A message Django raised keeps Django's code (`unique_together` from a
  form, where DRF says `unique`), pydantic's error types map to DRF's codes,
  and a `PydanticCustomError` keeps its own type. So an adapter building
  DRF's error details reads each code off `InvalidArguments.detail` rather
  than every one of those refusals reading as `invalid`. A `CodedMessage`
  equals, hashes, serializes and `repr`s as its message, so the JSON body a
  transport writes and the text of a tree printed with `str` are unchanged; a
  copy and a pickle keep the code. Dispatch still hands on a
  Validator's own messages as it raised them, a library's coded message
  keeping its code and a plain `str` staying plain.
- An output selector is handed the service's return as `instance` as well as
  `result`, as djangorestframework-services binds it, so a re-read written
  `def reread(*, instance)` runs rather than raising a `TypeError` for a
  missing keyword. The two names are one value, whatever the service returned,
  `None` included, and `instance` there is the return, never the target the
  service acted on.
- `Parameter.min_length` and `Parameter.max_length`, how many elements an
  `array` takes, inclusively. Each is a non-negative `int`, refused on any
  other type, and a `min_length` past the `max_length` is refused where it is
  written. The shape check and `coerce_flat` read the list's length before any
  of its elements, so a list outside its bounds is refused whole, at its name,
  in DRF's words (`"Ensure this field has no more than {max_length}
  elements."`, `"Ensure this field has at least {min_length} elements."`),
  which DRF's catalog translates wherever DRF is installed. The schema states
  them as `"minItems"` and `"maxItems"`.
- `ServiceSpec.many_min_length` and `ServiceSpec.many_max_length`, the same
  two bounds on a `many` call's list of rows, read by the list's own
  parameter. A list outside them is refused at `many_argument` before any row
  is checked or validated, beside the top level's other refusals. Neither is
  declared by default, so an empty list still runs the service on no rows;
  `many_min_length=1` refuses one. Each is refused on a spec that is not
  `many`, and a pair no list could meet when the spec is built.
- The `SERVICE_SPECS_MAX_ARRAY_LENGTH` setting, the most elements an array
  takes where its parameter declares no `max_length`, and the most rows a
  `many` call carries where its spec declares no `many_max_length`. `1000`
  when unset, Django's own `DATA_UPLOAD_MAX_NUMBER_FIELDS`; `None` bounds no
  array. It is read at the call, so `override_settings` reaches a spec built
  at import, and anything but a non-negative `int` or `None` is refused as
  `ImproperlyConfigured` where it is read. A `min_length` past it on a
  parameter with no `max_length` of its own, which no call could meet, is
  refused the same way at the call and when its schema is built.
- `Parameter`'s `format`, `minimum` and `maximum` on an array describe each
  element, as its `choices` do. An array of `integer` or `number` takes a
  bound, and an array of `string` takes `format="decimal"` and then a bound
  too; the shape check reads each element as a scalar of that declaration
  and refuses one past a bound at its index, with the code `max_value` or
  `min_value`. The schema states them on `"items"`, never on the array. Over
  HTTP a decimal array splits `?pks=1,2` as a number array does, since no
  decimal holds a comma, and drops a blank element. Any other format on an
  array, and a format or a bound on an element that cannot carry it, is
  refused at construction.
- `PydanticValidator` declares a list field's length as the model states
  it: `Field(min_length=, max_length=)`, `conlist`, and `annotated_types`'
  `Len`, `MinLen` and `MaxLen`, on the field or inside an `Annotated` in its
  annotation, are the parameter's `min_length` and `max_length` and the
  schema's `"minItems"` and `"maxItems"`. So a list the model allows 5000 of
  is no longer held to the `SERVICE_SPECS_MAX_ARRAY_LENGTH` default of 1000,
  and one past the model's own maximum is refused by the shape check, in the
  kernel's words and under pydantic's `max_length` code, before the model
  runs. A field stating a length twice declares the last pydantic applies,
  which is the one it enforces. A length on a string or a `dict` stays the
  model's, and so does every numeric bound: `gt` and `lt` are exclusive,
  which a parameter cannot state.
- `list[Decimal]`, on a dataclass or a pydantic model, and a
  `ModelMultipleChoiceField` matching rows on a `DecimalField` declare the
  `decimal` format for each element, as the scalar is declared. The shape
  check now takes a JSON number for each element, as `DataclassValidator`
  and pydantic do and as it did for one decimal, where it refused one as no
  string; it refuses an element that is no decimal at its index, in the
  words it uses for one decimal; and a query string's `?prices=1.5,2.25` is two
  elements rather than one string. Django matches a
  `ModelMultipleChoiceField`'s keys against the column's own spelling, so
  `"12.50"` names a row a two-place column holds and `12.5`, which the shape
  check now passes, is refused by the form as no choice. A list of dates or
  date-times is still an array of strings, since an element takes no other
  format.

### Changed
- **Breaking:** a django-filter CSV number filter (`BaseInFilter` or
  `BaseRangeFilter` over a `NumberFilter`) is declared an array of bounded
  decimal strings, `items="string", format="decimal", minimum=-1e50,
  maximum=1e50`, as a scalar number filter is, where it was an array of
  `number`. Each element reaches the FilterSet as the string it was sent, so
  a fraction keeps every digit where a float rounded it, and one past
  `1e50` either way is refused at its index before the FilterSet runs, where
  the CSV filter carried no bound. `filter_set_parameters` and the schema a
  selector spec states change accordingly: its `items` are `{"type":
  "string", "format": "decimal", "minimum": -1e+50, "maximum": 1e+50}`
  rather than `{"type": "number"}`. A malformed element is refused with
  `"Enter a number."` by the shape check, where a JSON caller's was
  `"Expected a number."`.
- `SelectorSpec.allow_none` is accepted on a `LIST`, where it was refused at
  construction since 0.1.0. A list selector declaring it may return `None` for
  "no rows", and the result is the empty list wherever the selector runs: a
  selector spec's own, on `dispatch` and `adispatch`, a collection target,
  including through `resolve_target`, and a `LIST` output selector. Its
  shaping is skipped, its scope check and `preconditions` are asked of the
  empty set, and its output schema stays an array. Without `allow_none`, a
  list selector's `None` is passed on as before.
- **Breaking:** every array argument is bounded. One whose parameter declares
  no `max_length` takes at most 1000 elements, and a `many` call at most 1000
  rows, unless `SERVICE_SPECS_MAX_ARRAY_LENGTH` says otherwise; a call past it
  is refused with `InvalidArguments` at the list's name where it used to run.
  A comma-separated query value reached round Django's
  `DATA_UPLOAD_MAX_NUMBER_FIELDS`, which counts keys, so `?ids=` with 40000
  values into a django-filter `in` lookup passed the database's variable
  limit and answered a 500; it is now a 400 at the filter's name, and the
  value is split into no more than one element past the bound. A `many` call
  carried no bound at all on the rows it validated inside one transaction.
  The schema states the maximum in force as `"maxItems"` on every array input,
  so a client learns the bound it meets, and under a setting of `None` an
  array with no `max_length` states none. Since the setting is read whenever
  such an array is checked or described, `parameters_schema`,
  `spec_input_schema`, `check_arguments` and `coerce_flat` raise
  `ImproperlyConfigured` outside a configured Django for an array with no
  `max_length`, where each returned a schema or the checked arguments. A
  default stated before `settings.configure()` would describe a bound the
  calls after it need not meet, so there is no fallback; configure settings,
  or declare the `max_length`, before building such a schema.
- **Breaking:** `SpecFormView`'s GET shows the row an update's post would
  act on. Every GET finds its target as dispatch would, through
  `resolve_target` on the route's kwargs - the row or set a target selector
  resolves, or `None` for a create - and the unbound form shows a row's values
  for its own fields: a `ModelForm` of the row's model is built on a copy of
  the row, as `FormValidator` binds it, and any other form takes those values
  for its enabled fields as its `initial`. So a held file is shown with the
  clear checkbox an optional file's `ClearableFileInput` offers, where it
  appeared only when the form class declared an initial file. The page is
  refused where the post would be: an object-level or scope check refusing
  the target, a create's `None` included, raises `PermissionDenied`, a missing
  row or a selector's `ServiceNotFound` raises `Http404`, and a route value
  the spec's parameters refuse raises Django's `BadRequest`; each of these
  rendered the page before. A create, a collection target and a missing row
  `allow_none` lets through still show an empty form.
- **Breaking:** `SpecFormView`'s POST finds its target as its GET does,
  before the form is built or read, and hands dispatch that target with the
  grant `resolve_target` returns, so nothing is looked up or checked twice.
  The form a refused post re-renders is built on the row, so it shows the held
  file and its clear checkbox, which it lost on every refusal. The target now
  answers before the shape check: a principal the object-level or scope check
  refuses gets `PermissionDenied`, and a missing row `Http404`, for a
  malformed post too, where the page was re-rendered at 400 with the post's
  errors. A route value the target's reads refuse is still refused in
  dispatch's one tree beside the form's errors. `as_view()` refuses a `many`
  spec, whose list of rows no form posts.
- **Breaking:** a `SelectorSpec.filter_set` that declares no filters is
  refused at construction unless it is a django-filter `FilterSet` class. Only
  one with no `base_filters` attribute at all was refused, so a duck-typed
  stand-in whose `base_filters` was empty or `None` was accepted, declared no
  arguments, and was handed none of the caller's data. A real `FilterSet`
  declaring no filters is still accepted and narrows nothing. The check reads
  django-filter only if it is already loaded, so a duck is refused in the same
  words with or without the `filter` extra. A step narrowing the queryset by
  no argument belongs in `extend_queryset`.
- `spec_input_schema` and dispatch's shape check read what a `partial` call
  may leave out through one function, where each kept its own copy of the
  rule. Nothing either answers changes; the schema's `required` less
  `server_owned_keys` is exactly what dispatch refuses when it is absent,
  and a test now holds the two to that.

### Fixed
- **Breaking, and a security fix: a `Grant` with `target_checked` skipped a
  selector spec's checks on any row.** On a selector spec it skipped
  `has_object_permission` on whatever row the selector found and
  `has_scope_permission` on whatever list it read, although a selector spec
  takes no `target=` to bind the claim to a row: a grant minted after
  checking one row admitted another principal's, named in the arguments.
  The flag now covers a selector spec's row and list never, as it covers a
  service spec's lookup never, on `dispatch` and `adispatch` alike; the
  grant still stands for the class-level check. Every caller handing a
  selector spec `Grant(..., target_checked=True)` is affected: the checks
  run again, so a call the grant let through may now be refused with
  `NotPermitted`, never the other way round. `resolve_target` never minted
  such a grant, since it refuses a read.
- **A nested write's own refusals carry codes.** A null row in a relation
  write is refused with the code `null`, and Django's failures to write a
  row's data keep theirs: each message of a `ValidationError` carries its own
  `code`, or `invalid` where it was raised with none, and the message of a
  `TypeError` or `ValueError` is `invalid`. They were plain strings, so a
  client reading codes found none where the shape check's refusals had one. A
  row service's refusal, re-rooted under its relation, keeps its messages as
  they were, codes included.
- **`FormValidator` refuses a model choice key past its column's range.**
  An integer key past the range of the column a `ModelMultipleChoiceField`
  matches rows on reached the database driver through Django's `__in`
  lookup, and SQLite's raised `OverflowError`, answered as a 500, on every
  Django version; a `ModelChoiceField`'s did the same on Django 4.2. Such a
  key names no row, so it is refused as the field refuses a key no row
  holds, `invalid_choice` in its own words, beside the form's other
  refusals and before the form queries. The range is the database's own for
  the column, and a key handed to `validate` as a string of digits is the
  integer it spells. An integer argument a project's selector or service hands the
  database is still the database's to range; declare a `minimum` and
  `maximum` on one that reaches a column unchecked.
- **An integer past a float's range is refused, never raised.** JSON's
  number has no range, so the shape check hands such an integer on, and
  `DataclassValidator`'s `float` field and `FormValidator`'s `FloatField`
  each read it through `float`, which raised `OverflowError`, answered as a
  500. Each refuses it as no number now, as the shape check refuses a
  non-finite one: `"Enter a number."`, code `invalid`, and the form field's
  own `invalid` message where it has one. `SpecFormView` reading a posted
  `IntegerField` past a float's range raised the same way asking whether it
  was finite, and hands the integer on.
- **A decimal sent as an integer is read whatever its digits.**
  `DataclassValidator`'s `Decimal` field and `FormValidator`'s
  `DecimalField` read an integer through `str`, which raises `ValueError`
  past 4300 digits from Python 3.10.7 on. Each reads it as the exact
  `Decimal` it is.
- **`FormValidator` refuses a `ModelForm` value past its integer column's
  range.** Django 4.2 states no range for SQLite, so a `ModelForm` took an
  integer past 64 bits, and a uniqueness check or a constraint querying with
  it raised the driver's `OverflowError`. Such a value is refused before
  either queries, in the words and with the code of the validator Django's
  model field carries from 5.0: `max_value` past the column's top,
  `min_value` past its bottom. It is judged where Django 5.0 and later judge
  it, after the form field, its `clean_<field>()` and the form's `clean()`,
  on the value they hand back, read as the model reads it, so digits a text
  field cleans to are the integer they spell. A value the field or a
  `clean_<field>()` refuses is still refused in their words, and one a
  `clean_<field>()` brings inside the range is taken, on every version. Only
  a column Django validates is judged, as Django leaves the others out of
  the model's checks: a value `clean()` sets in `cleaned_data` for a column
  the form has no field for, and a field the form declares over a column
  `Meta.fields` leaves out or `Meta.exclude` names, are the form's, whatever
  their size.
- **A relation write's key past its column's range names no row.** A
  forward relation's or a many-to-many's `match_key` past the range of the
  integer column it is matched on reached the database driver through the
  scoped lookup, and SQLite's raised `OverflowError` on Django 4.2. It is
  refused as any key matching nothing in scope is, at the row, on
  `create_from_input`, `update_from_input` and their async twins; a string
  of digits is read as the integer it spells, as the lookup reads it, and a
  key the column reads as no number, such as a row, is left to the lookup.
  A foreign key's column is held to the range of the key it points at, a
  `match_key` written as a path, `catalog__pk`, to the column it ends on, and
  one naming a many-to-many or a reverse relation to the related row's key.
  And `resolve_principal` refuses an identifier past its integer key's range,
  an infinity included, with `PrincipalUnavailable`, as a key no row holds,
  where it raised the same way.
- **Breaking on Django 5.0 and later, and otherwise a fix: a FilterSet's
  number past 64 bits is refused.** A number a selector spec's FilterSet
  accepted, for a filter on an integer column - a key, a foreign key's own
  column, or the key of the row a foreign key, a many-to-many or a reverse
  foreign key reaches, at the end of a path or alone - reached the database
  driver past a signed 64-bit integer, and SQLite's raised `OverflowError`,
  answered as a 500: for an `in` or a `range` lookup, a CSV filter's and a
  `RangeFilter`'s, and for any lookup on a relation, on every Django
  version, and for any lookup on Django 4.2. It is refused before the
  query, in the words and with the code of Django's range validators,
  `max_value` past 64 bits' top and `min_value` past their bottom, at the
  argument that carried it: a range filter's bound at its own `_min` or
  `_max` argument, and a CSV filter's value at its index, as the shape check
  refuses a number past 1e50. A number inside 64 bits is answered whatever
  range the column states, so `gte=-1` on a `PositiveIntegerField` is every
  row on every version, and a decimal or float column still takes any
  number inside 1e50; on Django 4.2.0 and 4.2.1 a decimal past the column's
  `max_digits` raises in Django's own decimal handling, fixed in Django
  4.2.2, which this does not change. **Breaking** only where Django 5.0 and later answered
  a number past 64 bits without the query: an `exact`, `gt`, `gte`, `lt` or
  `lte` lookup on an integer column itself, its own or one reached through a
  relation, a `RangeFilter` given one bound included, answered no rows or
  every row, and is refused now, so a call has one answer on every version.
  A model choice filter's key past the range of the column its rows are
  matched on raised the same `OverflowError` as the FilterSet validated, for
  a `ModelMultipleChoiceFilter` on every version and for a
  `ModelChoiceFilter` on Django 4.2; it is no choice now, `invalid_choice`
  in its form field's words, beside the FilterSet's other refusals. A
  filter with a `method`, a lookup that reads its value as text such as
  `contains`, a path through a transform or to an annotation, a relation
  over more than one column, and a `filter_set` that is not a django-filter
  `FilterSet` are left to the database.
- **`paginate_output` serves a `limit` past 64 bits.** With no
  `max_page_size`, a `limit` past a signed 64-bit integer reached the
  queryset's slice whole, and SQLite refused the `LIMIT` with
  `IntegrityError: datatype mismatch`, answered as a 500, on every Django
  version. No page is longer than the rows counted now, so such a limit
  serves every row, and the page reports the `limit` asked for. A `limit`
  past the rows asks for a `LIMIT` of the rows counted rather than of the
  limit; the rows served are the same. A page past the end already clamped
  to the last one before its offset was computed, so no offset reaches past
  the rows.
- **A re-upload under the held file's name is written.** `update_from_input`,
  `aupdate_from_input` and `apply_input` compared a file field's new value
  with the held file by name, so an upload named as the file the row held -
  any re-upload to a field whose `upload_to` is empty - was taken for no
  change: nothing was written and nothing reported, where a `ModelForm` writes
  every upload. An upload, or any `File` that is not one a row holds, is now
  always a change, written and reported with the replaced file as its old
  value. The held file handed back as itself, which is what a form's file
  field cleans to when nothing is uploaded, is still no change; `None` still
  keeps the file and `False` still clears it.
- A string sent for a `number`, by a flat transport or in a JSON body, is read
  as a JSON decoder reads the same literal: digits alone are the exact `int`
  they spell, and a point or an exponent makes a `float`. Read through `float`
  alone, every integer past `2**53` was rounded to a neighbour, so a key
  sent for a `number` matched the neighbour's row. The strings accepted are
  unchanged but one kind: digits alone that `int` refuses, past the 4300 it
  reads from Python 3.10.7 on, which zeros in front can reach while `float`
  still reads them as finite, are refused as no number, as they are no
  integer, rather than rounded to a neighbour; that refusal is **Breaking**
  for a call that sent such digits and was answered with the neighbour. And
  `"3"` reaches the Validator as `3` rather than `3.0`, as the JSON `3`
  always did.
- An `async def` selector spec's `progress_reporter` provider is called only
  once the selector's keywords are bound, and only for a selector that takes
  `progress`, as a service spec's is. It was resolved before the binding, so
  a call refused for a read the caller left out had already called it, and a
  selector that could never report called it on every call. The selector
  spec's affordance conditions, `extend_queryset` and preconditions now read
  the transport's reporter, as a service spec's do; the spec's own sink is
  the run's alone.
- **`SpecFormView` re-renders a refused post carrying a number no column
  holds.** To place a refusal, the view validated the page's own form and
  then cleared its errors, and that validation has none of the Validator's
  guards: a refused post carrying a key past its column's range, or a
  `ModelForm` integer past its column's, re-rendered by handing the value to
  the database driver, which raised `OverflowError`, answered as a 500 - for
  a `ModelMultipleChoiceField` on every Django version, and for a
  `ModelChoiceField` and a `ModelForm` integer on Django 4.2. The page's form
  is never validated now: its errors start empty, and the refusal is placed
  on them, so the page still carries the refusal and nothing else.
  `add_argument_errors`, handed a form not yet validated, validates it with
  the guards a `FormValidator`'s form is validated with, reading a model
  choice field's keys as the field reads them, every value a `QueryDict`
  carries and the form's prefix included: the key is refused as
  `invalid_choice` and the integer as `max_value` or `min_value`, the words
  the kernel's refusal uses, so it is placed once.

## [0.5.0] — 2026-10-13

### Added
- `ServiceSpec.reads`, the arguments a service, its providers and its
  preconditions read with no Validator in front of them - the `project_pk` a
  create is scoped by - named after `SelectorSpec.reads`. They are part of
  `parameters()`, after the target selector's and before the Validator's, so
  the schema, the closed argument set and the shape check cover them; they
  reach the service and the providers by name and are never handed to the
  Validator. A read the target selector also declares is refused when the
  spec is built, and one the Validator declares when `parameters()` is
  assembled.
- `ServiceSpec.partial`, for an update that sends only what changes, as an
  HTTP `PATCH` does. Dispatch and `bind_arguments` do not refuse an absent
  Validator parameter of a partial call, at any depth, while the spec's
  `reads` and the target selector's - the `pk` among them - stay required as
  declared unless a `kwargs` provider fills them, and a present value is checked as on a whole call. The Validator
  is told through `ValidationContext.partial`. `FormValidator` binds only the
  fields the caller sent and returns no key for any other, so an absent
  `BooleanField` does not come back `False` nor an absent `CharField` `''`,
  while a `ModelForm`'s uniqueness checks and constraints still read the
  whole row, so one field of a unique pair sent alone is refused as a whole
  call refuses it rather than raising `IntegrityError` on save. A partial
  spec is refused with `ImproperlyConfigured`, naming the service, when it is
  built in two cases: with no `validator`, where it would relax nothing,
  since only a Validator's parameters are made optional; and over a
  Validator whose `supports_partial` is `False`, `DataclassValidator` and
  `PydanticValidator` among them, because each validates every field, where
  the message names the Validator's class and says a partial call needs one
  that can bind only what was sent, such as a `FormValidator`. Each of those
  adapters also refuses a partial call made to it directly. A service
  parameter a partial call left out is not refused as missing.
  `spec_input_schema` lists none of a partial spec's Validator parameters in
  `required`, at any depth, a `many` spec's rows included, while its `reads`
  and its target selector's stay required as declared, a read a provider
  fills among them, which `server_owned_keys` names for a transport to take
  out; `parameters()` still says what a whole update needs.
- `ServiceSpec.many` and `many_argument`, for a call carrying a list of rows
  under one argument, `"items"` by default, for one run of the service over
  all of them inside one transaction. Each row is shape-checked and
  validated by the spec's Validator before the service runs, and every
  failing row is refused in one `InvalidArguments`, addressed by the row's
  `int` index under `many_argument`: `{"items": {2: {"title": [...]}}}`, a
  message about the row itself under `non_field_errors` inside the row, and
  the list's own refusal as `{"items": [...]}`. Beside the list a `many` spec
  takes its `reads` and nothing else. The service receives the rows' `data`
  as a list under `data`, and their values as a list under `many_argument`.
  A `many` spec must declare a Validator and no target selector; its scope
  check is asked of `None`; a row condition among its affordances is
  refused; a Validator binding a value for the call is refused on it.
  `spec_input_schema` describes the list and the reads, and with no output
  selector `spec_output_schema` describes an array of the item, and dispatch
  answers `kind="list"` unless the service returned `None`.
- `preconditions` on both specs: raise-to-abort callables, called with the
  keywords they declare from the call's pool, in declaration order, after the
  affordances and before the service, outside its transaction. A selector
  spec's preconditions run on what its selector found, never on a missing row.
- `kwargs` on both specs and `input_data` on `ServiceSpec`: providers called
  with the keywords they declare from the base pool, the reads and, on a
  service spec, the resolved target. `kwargs` returns pool entries merged after the caller's
  arguments, so a key it answers is the author's value - on a target
  selector it scopes the lookup. `input_data` returns values merged over the
  caller's arguments before the Validator sees them, so a `ServiceSpec`
  declaring `input_data` with no Validator is refused with
  `ImproperlyConfigured` when it is built, since its values would reach
  nothing. A parameter a provider is
  annotated to fill is not demanded of the caller where the provider's values
  reach it - a selector's `kwargs` that selector's `reads`, a service spec's
  `kwargs` its `reads`, `input_data` the Validator's fields - and a
  `ServiceSpec` whose typed provider fills a parameter declared anywhere else
  is refused with `ImproperlyConfigured`, when the spec is built or, for a
  Validator field, when `parameters()` is assembled. A value of `UNSET`
  declines its key. A provider returning a key dispatch seeds itself is
  refused.
- `ProviderKeys` and `provider_keys(provider)`, which read the keys a provider
  annotated to return a `TypedDict` fills, and those it may decline, before
  it runs; and `server_owned_keys(spec)`, every name a spec's dispatch fills
  from the server, for a transport building an input schema of its own. None
  of them is a parameter dispatch demands of the caller, so a transport
  subtracts the set from what `parameters()` lists.
- `progress_reporter` on both specs: a provider of a `ProgressReporter` sink
  the run reports to beside the transport's. On a service spec it is
  resolved on the run's first report, so a call refused before its run never
  calls it; a selector spec's selector is its run, so one refused after the
  selector may already have.
- `dispatch(..., target=)` and `adispatch(..., target=)`: a service spec's
  target resolved by the caller, which stands in for the lookup. It is still
  checked unless the grant says `target_checked`. A selector spec and a
  `many` spec refuse it.
- `resolve_target`, the lookup and the checks
  dispatch runs on a service spec's target, run ahead of the call: it returns
  the target and a grant with `target_checked` set, which
  `dispatch(..., target=, grant=)` takes, or `DispatchResult(kind="not_found")`.
  Only the target selector's reads are checked, so a page showing the row
  before a form is posted resolves it from the route's arguments alone.
- `PermissionCheck.has_scope_permission(principal, spec, scope)` and
  `authorize_scope`: the object-level question for a call that resolves no
  single row. Dispatch asks it of a collection target's set, empty or not,
  of the set a `LIST` selector spec reads, and of `None` for a create, a
  `many` spec and a missing row a service spec's `allow_none` lets through.
  It allows by default, and `Grant.target_checked` skips it - on a service
  spec only when the target is handed to dispatch as `target=`.
- `Validator.validated(arguments, context)` and `Validated`: the values the
  service is spread with, the call's `data`, and any value the Validator binds
  for the call, which dispatch reads in place of `validate()`. The default
  wraps `validate()`, so an existing Validator needs no change. A bound value
  named after a seed, a validated value or a parameter is refused.
- `ValidationContext.partial`.
- A `file` Parameter type, a Django `File`: `request_arguments` reads a
  multipart body's uploads as arguments, `FormValidator` declares a
  `FileField` or `ImageField` as one and binds it as the form's `files`
  rather than refusing it, and its schema is `{}`, since no JSON value is
  one.
- An `any` Parameter type, for a parameter that declares no type, as an
  unannotated argument does: `3` and `"abc"` are both one. Its value is
  handed on as it arrived, with no coercion, so a query string's `"3"` stays
  the string `"3"`; `null` is accepted only where it is `nullable`. Its schema
  is `{}` with its `description` and `default`. `choices` on one, and an
  array declaring `items="any"`, are refused with `ImproperlyConfigured`, as
  `format`, `fields`, `items` and a bound already are on anything they do not
  describe.
- `Parameter.minimum` and `Parameter.maximum`, an inclusive bound on an
  `integer`, a `number` or a `decimal` string, which the shape check enforces
  in the words of Django's `MinValueValidator` and `MaxValueValidator` and the
  schema states as `"minimum"` and `"maximum"`. A decimal string is compared
  by its exponent, so `"1E+999999999"` is refused without building the
  integer it names. Each bound is an `int` or a finite `float`, and a bound on
  any other type is refused with `ImproperlyConfigured`.
- `Parameter.choice_labels`, a label for each choice, which the schema
  carries as `"title"`. `FormValidator` labels every choice field's choices,
  and the dataclass and pydantic adapters label a Django `Choices` enum's;
  a plain `Enum` and a `Literal` stay unlabelled.
- `check_arguments(..., partial=True)`, under which no absent parameter is
  refused at any depth. Dispatch relaxes a `partial` spec's Validator
  parameters and a parameter a provider is annotated to fill;
  `bind_arguments` relaxes exactly what dispatch does.
- `SelectorSpec.filter_set`, a django-filter `FilterSet` applied after
  `extend_queryset`, whose filters are read as Parameters and join the
  selector's `reads` after the author's own; and `filter_set_parameters`, that
  reading. An object with no `base_filters` - a duck-typed stand-in taking
  `(data, queryset)` - is refused with `ImproperlyConfigured` when the spec is
  built, since it declares no Parameters and so would be handed none of the
  caller's data and never filter. A number filter, and each bound of a numeric range, is read as a
  `decimal` string, which its `DecimalField` reads exactly, so a key past
  `2**53` matches its own row. Each is bounded at `minimum=-1e50` and
  `maximum=1e50`, django-filter's number filter's limit drawn on both sides
  and on a range's bounds, which django-filter leaves open: past it, a value
  such as `"1E+999999999"` would reach an integer column's conversion, which
  builds every digit and holds a worker for minutes. A real FilterSet needs
  the new `filter` extra.
- `run_selector`, `arun_selector`, `materialize_retrieve`,
  `amaterialize_retrieve` and `is_queryset`, the selector steps dispatch runs,
  exported for a transport that runs a selector itself.
- Over HTTP, an array of numbers, integers or booleans reads a value holding
  commas as its elements, so `?ids=1,2` is `[1, 2]`, as a django-filter CSV
  filter is spelt. So does an array of strings whose choices hold no comma,
  so a django-filter `OrderingFilter` takes `?o=title,-pk` as it does
  `?o=title&o=-pk`; any other array of strings is never split.
- `Validator.supports_partial`, a class attribute saying whether a
  Validator can honour a `partial` call by returning only what was sent.
  `True` by default; `DataclassValidator` and `PydanticValidator` set it
  `False`.
- An optional file field of a `FormValidator` can be cleared. Its widget's
  clear checkbox, `<name>-clear`, is declared as a `boolean` parameter right
  after the file, so the closed argument set, which refused it, takes it,
  and the shape check and the schema describe it. Checked with no upload,
  the form cleans the field to `False`, returned under the field's name,
  which a `ModelForm` writes as no file through the model field's
  `save_form_data`; on a partial call a checked checkbox alone sends its
  field. Only an optional field whose widget is a `ClearableFileInput`
  declares one, and a form field named as a checkbox is refused when the
  Validator is built. Over HTTP it is a flat boolean, `true` or `1`. The
  mutation helpers - `create_from_input`, `update_from_input`, `apply_input`
  and the async forms, nested rows included - write a file field as a
  `ModelForm` does, through the model field's `save_form_data`, so a service
  handing them the validated values clears the file with no more code: the
  `False` stores no file and is reported as a change to `""`, where it
  reached the column, and on Django 6.1 raised `AttributeError`.

### Changed
- **Breaking:** a `DataclassValidator` call's `data` is the dataclass
  instance it built, where it was a dict of its fields. A service declaring
  `data` receives the instance, and so does `DispatchResult.data`; a service
  declaring the fields by name receives them as before.
- **Breaking:** a string spelling a number is accepted where an `integer` or a
  `number` is declared, and the number is handed on: `"3"` is 3, and a
  number's `"1e3"` is 1000.0. The shape check refused it, from a JSON body
  too; it now reads it as Django's forms and pydantic's lax mode do, and as
  Django's `IntegerField` where the two differ, so an integer's `"5."` is 5.
  A string spelling no number is still refused, and so is `true`.
- **Breaking:** only an ASCII string spells an `integer` or a `number`, in a
  query string, an argv call and a JSON string alike. Arabic-Indic and fullwidth digits, and a
  number padded with a Unicode space, were read as the number by a flat
  transport, as Python's `int` and Django's fields read them; they are now
  refused as the type they are not, as pydantic and JSON refuse them.
- **Breaking:** a multipart upload is an argument, under the name its part
  carries, in any method's body. An upload the spec declares no parameter for
  was dropped; it now reaches the closed argument set, which refuses it under
  `REJECT`. An upload replaces a form field of the same name.
- **Breaking:** a parameter whose choices carry labels is described with an
  `"anyOf"` of `{"const": value, "title": label}` in place of its `"enum"`,
  with `{"type": "null"}` for a `null` among them. That is every choice field
  of a form, and every Django `Choices` enum in a dataclass or a pydantic
  model, where a label says more than its value. `anyOf` rather than `oneOf`,
  over entries that are disjoint so the two admit the same values, because
  an OpenAI strict schema and Gemini both refuse `oneOf`.
- **Breaking:** an `async def` callable in a seat that is called from sync
  code and never awaited is refused when it is declared, with
  `ImproperlyConfigured` naming the seat: a permission check's methods, a
  Validator's `validate` and `validated`, a Presenter's `present`, a
  selector spec's `extend_queryset` and `filter_set`, an affordance's `when`,
  a pool seed's resolver, and the new providers and preconditions. One
  declared so at import time stops the project at import. A seed resolver
  handing back an awaitable from a plain `def` is refused where it is
  resolved, and an `extend_queryset` doing so where it is called, where its
  coroutine stood in for the queryset and came back as a list's value.
- **Breaking:** `None` for a file field keeps the file, in
  `update_from_input`, `aupdate_from_input` and `apply_input`, where it was
  written over it and the row stored no file; it is no change, as it is to a
  `ModelForm`, whose cleaned value it is for a file left alone. In
  `create_from_input` and `acreate_from_input` it leaves the field to the
  model. `False` clears a file.
- A selector nested in a service spec that declares `preconditions` or a
  `progress_reporter` is refused when the service spec is built, as is an
  output selector declaring `kwargs`: dispatch never runs them.
- The package depends on `typing_extensions>=4.14`, to read a provider's
  annotations, Python 3.14's lazily evaluated ones included.

### Fixed
- **Security: an `async def` permission check allowed every call.** A
  permission check is read for truth from sync code and never awaited, and a
  coroutine is truthy, so a check whose `has_permission` was declared
  `async def` let the call run whatever it would have answered - one returning
  `False` included - on `dispatch` and `adispatch` alike, and an `async def`
  `has_object_permission` passed every row the same way. A callable
  affordance condition declared `async def` was read the same way, and
  reported every unmet condition as met. Every published release is
  affected, 0.4.2 included. A spec now refuses a permission check declaring any of
  its methods `async def` when the spec is built, `Affordance` refuses an
  `async def` condition when it is declared, and an answer still to be
  awaited - from a plain `def` handing back a coroutine, a decorated
  `async def` - is refused where it is read, with `ImproperlyConfigured`, so
  the call fails closed instead of running. A pool seed's resolver declared
  `async def` is refused when it is declared, and one handing back an
  awaitable from a plain `def` where it is resolved.
- A dataclass field declared `init=False` was written to the row by the
  mutation helpers, although the dataclass computes it and no caller sends
  it: `create_from_input`, `update_from_input`, their async twins and
  `apply_input` read every field of a dataclass row, the rows of a relation a
  `DataclassValidator` hands over as instances included. Only its `__init__`
  fields are written now, at every depth.
- A multipart PUT, PATCH or DELETE body past `DATA_UPLOAD_MAX_MEMORY_SIZE`
  (2.5 MB by default) was refused with `RequestDataTooBig`, because its body
  was read whole into memory before it was parsed, where a POST of the same
  upload was taken. It is parsed from the request's stream now, as Django
  parses a POST, so a file part streams to the upload handlers and the limit
  bounds the fields alone. As after a POST, the body is then gone: reading
  `request.body` after the view, or calling `request_arguments` again, raises
  `RawPostDataException`, where it returned the body and the same arguments.
  Code that reads the body after the view - a middleware, an audit log, an
  error reporter - reads it first instead, and the arguments are parsed from
  that copy; being a whole-body read, that brings the size limit back on the
  uploads.
- `update_from_input` and `aupdate_from_input` save an `ImageField`'s
  `width_field` and `height_field` with it. Setting the image writes them on
  the instance, `None` for a cleared one, while the default
  `update_fields=True` saved only the changed columns, so the row kept the
  old image's dimensions beside the new image, or beside no image at all,
  and a nested row written through a relation spec did the same. A
  `ModelForm` saves the whole row, and the two now store the same values.
  An explicit `update_fields` list is still saved as given.
- **Security: an empty `permissions` sequence allowed every call.** A spec
  declaring `permissions=[]` or `()` had no check to fail, so anyone ran it.
  Every published release is affected, 0.4.2 included. `ServiceSpec` and
  `SelectorSpec` refuse it when built; declare `permissions=[Unrestricted()]`
  to mean that.
- **Breaking, and a security fix: a `Grant` that checked one row admitted
  another.** A grant with `target_checked` covers a service spec's target
  only when that target is handed to `dispatch` or `adispatch` as `target=`.
  Without it dispatch runs the object-level or scope check on the row it
  looks up itself, so a grant `resolve_target` returned for one row no longer
  admits a different row named in the arguments, and a create, a collection
  or a `many` call is scope checked again. Every 0.4.2 caller passing
  `Grant(..., target_checked=True)` is affected, because 0.4.2's dispatch
  took no `target=`: such a grant could only skip the checks on the target
  dispatch looked up itself, and now they run again - `has_object_permission`
  on the row, and `has_scope_permission` on a create, a collection or a
  `many` call. It fails closed: a call the
  grant let through may now be refused with `NotPermitted`, never the other
  way round.
- `dispatch` and `adispatch` refuse a precondition that answers with a
  coroutine or an async generator, with `ImproperlyConfigured` naming it,
  instead of reading the unawaited answer as a pass and running the service.
  `present`, `apresent` and `present_for_audience` refuse a presenter
  answering the same way instead of returning the coroutine as the payload.
  A sync `extend_queryset` handing back an awaitable is refused likewise.
- A key a typed `kwargs` or `input_data` provider is annotated to fill is the
  server's: the caller's value for it is checked, then dropped, in `dispatch`,
  `adispatch`, `resolve_target` and `bind_arguments`, and in each row of a
  `many` call. A provider that leaves the key out or returns `UNSET` leaves it
  absent, and the step reading it refuses the call, where before the caller's
  value was used. A `declinable` key stays the caller's.
- `resolve_target` refuses a spec any of whose parameters a registered pool
  seed occupies, a Validator field included, as `dispatch` does.
- A `SpecFormView` page clears an optional file when its clear checkbox is
  ticked. The widget reads a ticked box as `False`, which the view sent on as
  the file and the shape check refused with `Expected a file.`; it now sends
  the checkbox as the argument the `FormValidator` declares for it. Ticked
  beside an upload, both are sent, and the form refuses the pair in its own
  words rather than the shape check in its.

## [0.4.2] — 2026-10-06

### Added
- `allow_none` on `ServiceSpec`, the name `SelectorSpec` already uses:
  `True` declares that a service with no output selector may present nothing,
  and `spec_output_schema` then admits `"null"` beside the item. Dispatch
  presented a `None` the service returned all along, while the schema
  described a strict object, so a transport advertised a shape its own answer
  could fail. Left `False`, the default, the item stays strict, as before.
  Beside an output selector it changes nothing: a `RETRIEVE` re-read already
  admits `"null"`, and a `LIST` one presents its rows.

### Fixed
- A parameter with no default that a caller could have filled and nothing
  did - a read declared optional that the caller left out, whether the
  selector or its `extend_queryset` takes it, or a Validator parameter the
  caller left out, which the service takes - reached the callable as a
  `TypeError`, on `dispatch` and `adispatch` alike. It is now refused before
  the call as `InvalidArguments` keyed by the parameter, with the shape
  check's `"This field is required."`. Only those: a parameter no caller can
  fill still raises the callable's own `TypeError`, because the argument set
  is closed and refusing it would ask for a value nobody can send. That is a
  selector parameter that is none of its `reads`, a service parameter its
  Validator does not declare - every one, without a Validator - and anything
  the output selector declares, since its pool carries no argument and the
  service has already run. So does a Validator parameter the caller sent and
  the Validator did not return under that name, as a form popping it in
  `clean()` or a pydantic alias does, because the caller has sent it
  already. It is decided at dispatch, because a registered
  seed may fill such a parameter.
- A manager built with `BaseManager.from_queryset`, which is not a `Manager`,
  was counted as a queryset and then handled as something else:
  `paginate_output` refused it at the slice after counting it, a list
  selector returning one could not be presented, and the dataclass and
  pydantic presenters could not read a relation through one. Every
  `BaseManager` is now read through its `.all()`.
- `annotate_output_schema` narrowed the `"type"` beside a `oneOf` to the
  displays' types even where an entry with no `const` admitted more, so a
  value that entry matched failed the projected schema. The type is now left
  as written there. `"null"` is named where the stated type admitted it and
  a null is still served: a null admitted by a `{"type": "null"}` entry is
  now kept, a `None` listed beside a type that refused it is no longer newly
  admitted, and a `None` the choices give a display, as Django's
  `(None, "Unknown")` does, is served as `"Unknown"` and names no null, as
  before.
- `annotate_output_schema` kept `uniqueItems` on an array of choices whose
  values collapse onto fewer displays. Two values selected together are
  served as one display twice, so the payload failed its own schema; the
  array no longer claims its items are unique there.

## [0.4.1] — 2026-10-06

### Fixed
- A JSON request body nested deeper than Python's decoder reaches ended the
  request in a 500 rather than a refusal. `json.loads` raises `RecursionError`
  for one, which is no `ValueError`, and nothing between the decode and the
  response caught it, so every spec request through `request_arguments` -
  `dispatch_request`, `adispatch_request`, `SpecView` and `AsyncSpecView` -
  could be made one by its body. It is now refused as `InvalidArguments` under
  `non_field_errors`, as every other body that is not JSON is. The depth this
  takes moves with the interpreter: about 1,000 levels through Python 3.11,
  10,000 on 3.12 and 3.13, and from 3.14 whatever the thread's stack allows.

## [0.4.0] — 2026-10-04

### Added
- `Affordance(code, reason, when)` and `ServiceSpec.affordances`: when an
  operation is possible right now, as a fact about the world rather than about
  the caller. `when` is an ORM boolean expression, a condition on the row
  answered in SQL with every one in a single query, or a callable over the
  pool's seeds, which never sees the call's target, input or arguments. A
  Python callable over the row, a non-boolean expression, a code declared twice
  and a condition on the row beside a `collection_selector_spec` are refused at
  construction.
- `enforce_affordances`, `unmet_operation_affordance` and
  `operation_affordances`, in the new `affordances` subpackage, with
  djangorestframework-services' signatures. The first refuses a call with
  `ActionUnavailable`, in declaration order, and a row that vanished since it
  was resolved with `ServiceNotFound`. The other two tell a transport listing
  operations which ones no call could pass right now, skipping conditions on
  the row without a query.
- `ActionUnavailable`, a `ServiceConflict` carrying the unmet affordance's
  `code`. `error_response` answers it at 409 with `code` beside `detail`.
- `AdditionalInputRequired(message, *, schema=None)`, a `ServiceError` a
  service raises when it needs one more value, with `schema` keyed by the
  argument it expects back. `error_response` answers it at 422, with `schema`
  beside `detail` when there is one.
- `ServiceSpec.idempotent`: whether repeating the call leaves the state making
  it once did. Declaration-only, and `None`, the default, means undeclared, so
  a declared `False` is told apart from silence.
- `SelectorSpec.affordances`: a mapping from a name to the `ServiceSpec` whose
  affordances a list's rows are answered for. Each answer is named
  `affordance__<name>__<code>`, and a name colliding with an `annotations` key
  or with another entry's is refused at construction. `dispatch` and
  `adispatch` answer them wherever the selector runs, a service spec's output
  selector included, and a target lookup's too, though nothing presents
  those: on a queryset in the one `.annotate()` call shaping
  makes, before `extend_queryset` and before `paginate_output` slices it, so
  the list costs no extra query and a page's rows carry their answers; on
  instances a selector returns directly by one query per model class, and on
  mappings with the callable answers only. A callable condition is answered
  once per call, against the seeds alone. `present`, `apresent`,
  `present_for_audience` and the HTTP views then add an `affordances` object
  to every presented row: per name `{"available": true}`, or the first unmet
  condition's `code` and `reason`, or a bare `{"available": false}` for a row
  deleted before it was asked. `spec_output_schema` declares that object on
  the item, codes enumerated, with or without paging and a projection. A
  spec declaring `affordances` with no presenter, a presented row that is not
  an object or already has an `affordances` key, a row condition beside
  mapping rows, and a row that is neither an instance nor a mapping are
  refused as `ImproperlyConfigured`.
- `dispatch` and `adispatch` answer a service spec's `affordances`
  themselves: after object-level authorization and the Validator, and before
  the run's transaction opens, so a principal who may not see the row is
  never told what state it is in and a refusal never opens a transaction. The
  first one not met refuses the call with `ActionUnavailable` and the service
  never runs. A callable condition sees every registered seed. `adispatch`
  answers them inside its one executor hop. A selector spec's `affordances`
  refuse nothing.
- `progress=` on `dispatch` and `adispatch`: the transport's
  `ProgressReporter`, seeded under the reserved name `progress` into the pool
  of the call's run (the service, or a selector spec's own selector) and of
  that spec's callable affordance conditions, as it is; a falsy reporter is
  kept. `base_pool` takes the same keyword. With no reporter the pool carries
  `null_progress`, so a callable that declares `progress` runs on every
  transport; a target or output selector, and its affordance conditions,
  always get `null_progress`. `ProgressReporter` and `null_progress` keep
  djangorestframework-services' signatures.
- `paginate_output(rows, *, page=None, limit=None, max_page_size=None)`,
  `DEFAULT_PAGE_SIZE` and `OutputPage`: a list result's value sliced into the
  one page a transport serves, and `OutputPage.envelope(rendered)` wrapping the
  presented rows as `{items, page, totalPages, hasNext}`. Out-of-range values
  clamp at both ends and the envelope reports the page actually served; a
  queryset is counted before it is sliced, so a page past the end is never an
  unbounded `OFFSET`. A `Manager` is paged as its `.all()`. The names a
  caller pages by and the ceiling are the transport's, and `SpecView` does
  not page. All three keep djangorestframework-services' signatures.
- `spec_output_schema(spec, *, paginate=False, projection=None,
  handle_description=None)`: `paginate=True` describes a list as the page
  envelope and changes nothing that is not a list, which stays a bare array by
  default; `projection=` describes the projected payload, applied to the item
  and never to the array or the envelope.
- `AudienceProjection`, `audience_projection_for_spec`, `project_payload`,
  `annotate_output_schema` and `present_for_audience`: the `FieldMarking`s an
  `Output` declares, applied to the presented value and to the output schema
  for a caller that names an audience. A hidden field is dropped from both, a
  choice is spoken by its display with its schema's stated `type` restated to
  match, a display two choices share is listed once, and a handle keeps its
  value and takes the transport's `handle_description`. djangorestframework-services
  states neither the restated `type` nor the single listing, so its projected
  schema refuses rows its own payload serves. A mount's `overrides=` are layered over the
  declaration, and two fields left marked as the label are refused, naming
  both. `present`, and so every HTTP response, applies no marking.
  `present_for_audience` is `present` plus the projection, as
  djangorestframework-services' `render_for_audience` is its serializer
  render plus the projection, and it is named apart because that one takes
  the view and request its serializer reads.
- `ValueFormatter(render, produces, schema=None)`, `FieldMarking.formatter`
  with the `FieldMarking.formatted()` and `FieldMarking.timestamp()`
  constructors, and `AudienceProjection.formatter(name)`, with
  djangorestframework-services' signatures. A formatter renders one field's
  value for an agent audience and declares the JSON type it produces:
  `project_payload` serves the rendered value, and `annotate_output_schema`
  restates the property as that type, keeping its `title` and `description`.
  It wins over a choice's display and never applies to a `HANDLE`. A null
  passes through unformatted, so a property whose type admits `"null"` keeps
  admitting it, which djangorestframework-services does not do.
  `ValueFormatter.timestamp()` renders a date-time in Django's active time
  zone.

### Changed
- An integral decimal is an integer. `coerce_flat` reads `"5.0"` and `"5."` as
  5, as Django's and DRF's `IntegerField` do, for a parameter and for each
  integer element of an array; `"5.5"` is still refused. The shape check
  accepts an integral float such as `5.0` for an `integer`, as JSON Schema
  does, and hands the Validator an `int` at every level the declaration
  reaches. `bool`, NaN and the infinities are refused as before, and a
  `number` keeps its float.
- A service with nothing to present, at a `success_status` other than 204,
  answers an empty body with no `Content-Type`, at the caller's status, from
  `SpecView`, `AsyncSpecView`, `dispatch_request` and `adispatch_request`.
  They wrote `null`. A read whose value is `None` still answers `null`. A 204
  no longer carries `Content-Type: text/html` either.
- Dispatch refuses a deactivated principal. `dispatch` and `adispatch` raise
  `PrincipalUnavailable` for an authenticated principal whose `is_active` is
  false, before the shape check and with or without a grant, by the rule the
  HTTP entry points and `resolve_principal` already applied: a principal with
  no `is_active` reads as active, and anonymous goes on to the permission
  check. A caller that hands dispatch such a user object reached the
  permission check in 0.3.0, and the stock permission classes pass one.
- Every pool dispatch builds carries `progress`, so a callable taking
  `**kwargs` receives it beside `user`.

### Fixed
- A `Parameter` with a list or dict default was unhashable, although a frozen
  declaration reads as hashable. `default` now takes no part in the hash, so
  `hash()` no longer raises `TypeError`; equality still compares it, and the
  reported value is unchanged.
- A list selector returning a `Manager`, such as `Note.objects`, could not be
  presented: `present` raised `TypeError`, on every transport, unless the spec
  declared shaping. Dispatch now takes the Manager's `.all()`, as a selector
  returning every row means.

## [0.3.0] — 2026-09-29

### Added
- `items_nullable` on `Parameter` and `OutputField`: whether a `null` may
  stand where an array's element would, as `list[int | None]` declares it.
  It is independent of `nullable`, which remains the array's own, and it
  needs a declared `items`. The dataclass and pydantic adapters set it from
  the element's annotation, the shape check keeps a null element where it is
  set, and both schemas state it on `items`, choices included.
- `dispatch_request` and `adispatch_request`, in the new `http` subpackage: a
  spec served from a hand-written Django view, answered as JSON with no API
  framework in between. The principal is `request.user`, anonymous included,
  and an authenticated account with `is_active` false is refused as
  `PrincipalUnavailable`. A not-found result is 404; a success is the
  presented value, bare, at the caller's `success_status`, else 204 for a
  service with nothing to present and 200 otherwise. The async one reads the
  request off the event loop, since `request.user` is a session query.
- `SpecView` and `AsyncSpecView`: one spec as a class-based view. A selector
  spec answers GET and HEAD and a service spec POST, unless `methods` names
  others; any other method is Django's own 405 with a matching `Allow`. The
  URL kwargs are arguments, so a route capturing one its spec does not declare
  raises `ImproperlyConfigured` rather than answering the client 400, under
  either `unknown_arguments` policy: the route is the host's. A view with no
  spec is refused by `as_view()`.
  Nothing is exempted from CSRF: that is the host's middleware.
- `request_arguments`: a request read as arguments. GET and HEAD read the
  query string; any other method a JSON object body as it is, or a form or
  multipart body, which is parsed for PUT, PATCH and DELETE too rather than
  arriving empty. A flat source takes every value for an array parameter and
  the last otherwise, reads a blank value as absent unless `""` is one the
  parameter can take (a plain string, or one whose choices name it), drops
  `csrfmiddlewaretoken`, and goes through `coerce_flat`. URL kwargs are
  coerced and merged last, so the route wins a clash. A malformed JSON body,
  or one that is not an object, is `InvalidArguments` under
  `non_field_errors`; a body in any other format is `UnsupportedMediaType`
  rather than no arguments; files are not arguments.
- `error_response`: either family of refusal as JSON, at the statuses
  djangorestframework-services answers with. `InvalidArguments` and
  `ServiceValidationError` are 400 and both bodies are field maps, a service's
  string or list detail under `non_field_errors`; `NotPermitted` and
  `PrincipalUnavailable` are 403, `ServiceNotFound` 404, `ServiceConflict`
  409, any other `ServiceError` 422, `UnsupportedMediaType` 415, each as
  `{"detail": message}`. Never 401.
- `UnsupportedMediaType`, a `DispatchError`: a request body that is neither
  JSON nor a form, refused rather than read as no arguments, since an
  operation whose parameters are all optional would run with nothing and
  answer success.
- `SpecFormView`: a `ServiceSpec` whose Validator is a `FormValidator`, served
  as the page its form is. GET runs the spec's class-level permission check
  and renders `template_name` with an unbound `form`, `view` and `spec`. POST
  runs the same check before it builds the form from the post, since a
  refused post is answered with the page and dispatch's shape check comes
  before its own permission check, and hands dispatch the grant so the check
  runs once. It
  reads the post through the form's own widgets, so a checkbox is a boolean
  and a multi-select a list, and neither the CSRF token nor a submit button
  is an argument; a blank field is absent, and a number, date or date-time in
  one of the field's input formats is sent on in the form the shape check
  reads. A URL kwarg the spec does not declare raises `ImproperlyConfigured`
  under either `unknown_arguments` policy, since the route is the host's. A
  success redirects to `get_success_url(result)`, `success_url` by default;
  a refusal re-renders the bound form carrying that refusal and none of the
  form's own errors, at `error_response`'s status, since the page's form is
  bound to no row and its uniqueness check would call an update's unchanged
  value taken. A denial or a missing row is Django's own `PermissionDenied`
  or `Http404`.
  `as_view()` refuses a view with no `ServiceSpec`, no `FormValidator` or
  nowhere to redirect. Sync only.
- `add_argument_errors`: a refusal tree placed on a bound form with
  `form.add_error`, beside the form's own errors and never duplicating one. A
  field's key goes on the field; `non_field_errors`, Django's `"__all__"` and
  any key the form has no field for go to its non-field errors, the last
  prefixed with its dotted path.

### Fixed
- The shape check refuses NaN and the infinities for a `number` and for an
  element of an array with no `items`, with `"Enter a number."` at the
  value's address, as it already did for a decimal; every other type already
  refused one as the wrong type. JSON has no spelling for either, so they are
  outside the number type rather than a stricter check. Python's decoder
  reads an overflowing literal such as `1e400` as an infinity, so a JSON body
  carrying one reached the Validator, and so could a Python caller's. Inside
  a container nothing declares, the contents stay the Validator's, as for
  every other rule.
- `FormValidator` read a decimal argument with three places through the
  active locale when its field was localized, so under a locale whose
  thousands separator is a dot, `"1.500"` validated as 1500. A number
  field's string argument is now bound as the `Decimal` it spells, which
  no locale reinterprets. `SpecFormView` reached it from an ordinary form:
  `1,500` typed on a German page is sent on as `"1.500"`.
- `ServiceValidationError` raised with a lazy translation replaced it with
  its default `message`, since a lazy string is not a `str`. The lazy string
  is now the message, and renders in the language active where it is read.
- An operation declaring `list[X | None]` refused every null element before
  its Validator ran, although both adapters accept one: the declaration had
  no way to say the element was nullable, so the shape check read a gap as a
  wrong type. The output schema claimed the same elements were never null.
- A collection relation (child, generic or many-to-many) wrote a `null` row
  as a row with no fields, created or matched on nothing. It is now refused
  with `"This field cannot be null."` under that row's `non_field_errors`,
  every null row at once and before any row is written.
- The arguments page's HTTP-shaped ladder answered a `ServiceValidationError`
  422 and a plain `ServiceError` 400, the reverse of the statuses
  djangorestframework-services answers, and left `ServiceNotFound` and
  `PrincipalUnavailable` to fall through. It now answers as `error_response`
  does, and a test holds the two to each other.

## [0.2.0] — 2026-09-29

### Added
- `FormValidator`: a Django form class as a Validator. The form's fields become
  the operation's `Parameters`, with their JSON types, formats, choices and
  help, and validation is the form's own - its field validators,
  `clean_<field>()`, `clean()` and, on a `ModelForm`, the model's validation
  and uniqueness checks. A `ModelForm` is built on a copy of the resolved row,
  so an update's uniqueness check excludes that row without the form writing
  its cleaned values onto the row the service receives. A field the form
  cannot describe is refused where the Validator is built, by form, field and
  class. The form's own `__all__` errors come back under `non_field_errors`,
  like every other refusal.
- JSON Schema from the declarations: `spec_input_schema()` and
  `spec_output_schema()` describe an operation, and `parameters_schema()` and
  `output_schema()` a bare declaration. The schema is read from `Parameters`
  and `Output` alone, so it is one dialect whichever library declared the
  spec. The input schema closes every object the `UnknownArguments` policy
  closes and leaves a defaulted parameter out of `required`; the output schema
  is an array for a list, and nullable wherever the operation may return
  nothing. Each is flat, with no `$defs` or `$ref`.
- A pydantic adapter, with the `pydantic` extra: `PydanticValidator` and
  `PydanticPresenter` read a model into `Parameters` and `Output` from the
  same annotation table as the dataclass adapters, so a model and a dataclass
  declaring one field declare one parameter. Aliases are read as pydantic
  reads and writes them, and pydantic's refusals come back in the kernel's
  error tree, addressed by parameter name. A model that contains itself is
  described four levels deep and validated in full. The presenter reads rows,
  related managers, objects and mappings through `model_dump`. Both are
  exported from `django_service_specs.adapters.pydantic` alone: the package
  root never imports pydantic. Needs pydantic 2.11 or later.

### Changed
- `OutputField` refuses a `format` on anything but a string, as `Parameter`
  already did. Every format names what a string decodes into, and the JSON
  Schema states it beside the type, so a format on a number described a value
  the output never holds.

### Fixed
- The dataclass adapters declare a list of choices - `list[Literal[...]]`, a
  list of an `Enum` or of Django `Choices` - with its choices, which constrain
  each element. They declared a plain array of strings, so the shape check
  passed any string on to the Validator and a JSON Schema left the choices
  out.
- On Python 3.10, `DataclassValidator` names a refused parametrized generic
  as it was written, `set[int]` rather than `set`.
- The docs site no longer publishes the example sources and their bytecode
  beside its pages. `docs/` is also a Python package, so the suite can run
  every example, and MkDocs copied its `.py` files and `__pycache__` into the
  site. The pages are unchanged: they take the examples through snippets.

## [0.1.0] — 2026-09-29

### Added
- The kernel, whole. An operation is declared once as a `ServiceSpec` (a write)
  or a `SelectorSpec` (a read), and `dispatch()` runs it from any transport in a
  fixed order: the shape check and the closed argument set, class-level
  authorization, target resolution, object-level authorization, validation with
  the resolved row in the Validator's context, the run, and the output
  selector. `adispatch()` does the same with one executor hop for the whole
  prelude; only the run may be `async def`.
- A missing row is **reported**, as `DispatchResult(kind="not_found")`, never
  raised, so each transport answers it in its own terms. `present()` refuses to
  render one as a success.
- `Parameter` and `Parameters`: what an operation takes, as JSON types with
  formats, choices, nullability, and nesting for an object's fields or an
  array's rows. `check_arguments()` refuses every problem in one
  `InvalidArguments` tree, at every level: `{"books": {1: {"title": [...]}}}`,
  with a row's own message under `non_field_errors`, as Django and DRF place
  it. `coerce_flat()` reads argv-shaped strings into what typed JSON gives, and
  refuses a nested parameter by name rather than guessing.
- `UnknownArguments.REJECT` by default: an argument nobody declared is refused
  at its own address. `IGNORE` drops it instead, at every level.
- `Validator` and `ValidationContext`, with `DataclassValidator` and
  `DataclassPresenter` as the reference adapters: plain dataclasses, nested
  ones and lists of them, `Decimal`, `datetime`, `date`, `Literal`, `Enum` and
  Django's `Choices`. With `USE_TZ` on, an offset-less date-time is made aware
  in the current time zone, as Django's forms do. `bind_arguments()` runs the
  shape check and the Validator for a transport that binds input itself.
- `PermissionCheck`, with `Unrestricted()` as the explicit allow. An operation
  that declares no permission check is refused at registration and at dispatch,
  because off HTTP there is no view whose policy it could inherit. A transport
  that has already authorized passes a `Grant`, bound by identity to one spec
  and one principal and refusing to be serialized, so it cannot cross a queue.
- `resolve_principal()` turns an identifier into a user who may act, and
  refuses a missing, malformed or deactivated one with `PrincipalUnavailable`.
  Never an anonymous user.
- Two error families that say who refused. `DispatchError` (`InvalidArguments`,
  `NotPermitted`, `PrincipalUnavailable`) is dispatch refusing before the
  operation ran; `ServiceError` (`ServiceValidationError`, `ServiceConflict`,
  `ServiceNotFound`) is the operation refusing. Neither subclasses the other.
- `Output`, `OutputField`, `FieldMarking` and `FieldAudience`: what an
  operation returns, declared beside what it takes, with a marking for each
  field's audience.
- `PoolSeeds`: a project's own values in every dispatched callable's keyword
  pool, such as a tenant or a clock. A seed's name is reserved, so a spec
  declaring an argument by that name is refused rather than left to meet the
  seed in one pool.
- Relation writes: `ChildSpec`, `ForwardRelationSpec`, `ReverseOneToOneSpec`,
  `ManyToManySpec` and `GenericRelationSpec`, declared in one `relations=` map
  and applied by `create_from_input()`, `update_from_input()` and their async
  forms, with a `ChangeResult` describing what changed. Each spec takes its
  required fields by position and everything else by keyword. `apply_input()`
  sets a row's changed fields without saving.
- `delete_relations()` and `adelete_relations()`: the cascade a delete service
  runs before removing a row, through the same map the writes use, where the
  database will not cascade or should not be the one to - a `PROTECT` key, a
  soft delete, a row service that must see each row go. Owned rows are
  disposed of by each spec's `orphan` rule, a many-to-many loses only its
  membership, and a forward relation is left alone.
- A relation write refuses at the row. A `ServiceValidationError` or an
  `InvalidArguments` from a row is re-rooted under the row's address and keeps
  its class, and Django's own write failures on a row become `InvalidArguments`
  there. Any other error raised by a row service, a `scope` or an `m2m`
  callable passes through untouched, at any depth, and so does an
  `IntegrityError`.
- `SpecRegistry`: a named, taggable set of specs for a project exposing
  operations over more than one transport.

[Unreleased]: https://github.com/Artui/django-service-specs/compare/v0.53.0...HEAD
[0.53.0]: https://github.com/Artui/django-service-specs/compare/v0.52.0...v0.53.0
[0.52.0]: https://github.com/Artui/django-service-specs/compare/v0.51.0...v0.52.0
[0.51.0]: https://github.com/Artui/django-service-specs/compare/v0.50.0...v0.51.0
[0.50.0]: https://github.com/Artui/django-service-specs/compare/v0.49.0...v0.50.0
[0.49.0]: https://github.com/Artui/django-service-specs/compare/v0.48.0...v0.49.0
[0.48.0]: https://github.com/Artui/django-service-specs/compare/v0.47.0...v0.48.0
[0.47.0]: https://github.com/Artui/django-service-specs/compare/v0.46.0...v0.47.0
[0.46.0]: https://github.com/Artui/django-service-specs/compare/v0.45.0...v0.46.0
[0.45.0]: https://github.com/Artui/django-service-specs/compare/v0.44.0...v0.45.0
[0.44.0]: https://github.com/Artui/django-service-specs/compare/v0.43.1...v0.44.0
[0.43.1]: https://github.com/Artui/django-service-specs/compare/v0.43.0...v0.43.1
[0.43.0]: https://github.com/Artui/django-service-specs/compare/v0.42.0...v0.43.0
[0.42.0]: https://github.com/Artui/django-service-specs/compare/v0.41.0...v0.42.0
[0.41.0]: https://github.com/Artui/django-service-specs/compare/v0.40.0...v0.41.0
[0.40.0]: https://github.com/Artui/django-service-specs/compare/v0.39.0...v0.40.0
[0.39.0]: https://github.com/Artui/django-service-specs/compare/v0.38.0...v0.39.0
[0.38.0]: https://github.com/Artui/django-service-specs/compare/v0.37.0...v0.38.0
[0.37.0]: https://github.com/Artui/django-service-specs/compare/v0.36.0...v0.37.0
[0.36.0]: https://github.com/Artui/django-service-specs/compare/v0.35.0...v0.36.0
[0.35.0]: https://github.com/Artui/django-service-specs/compare/v0.34.4...v0.35.0
[0.34.4]: https://github.com/Artui/django-service-specs/compare/v0.34.3...v0.34.4
[0.34.3]: https://github.com/Artui/django-service-specs/compare/v0.34.2...v0.34.3
[0.34.2]: https://github.com/Artui/django-service-specs/compare/v0.34.1...v0.34.2
[0.34.1]: https://github.com/Artui/django-service-specs/compare/v0.34.0...v0.34.1
[0.34.0]: https://github.com/Artui/django-service-specs/compare/v0.33.0...v0.34.0
[0.33.0]: https://github.com/Artui/django-service-specs/compare/v0.32.0...v0.33.0
[0.32.0]: https://github.com/Artui/django-service-specs/compare/v0.31.0...v0.32.0
[0.31.0]: https://github.com/Artui/django-service-specs/compare/v0.30.0...v0.31.0
[0.30.0]: https://github.com/Artui/django-service-specs/compare/v0.29.0...v0.30.0
[0.29.0]: https://github.com/Artui/django-service-specs/compare/v0.28.0...v0.29.0
[0.28.0]: https://github.com/Artui/django-service-specs/compare/v0.27.0...v0.28.0
[0.27.0]: https://github.com/Artui/django-service-specs/compare/v0.26.1...v0.27.0
[0.26.1]: https://github.com/Artui/django-service-specs/compare/v0.26.0...v0.26.1
[0.26.0]: https://github.com/Artui/django-service-specs/compare/v0.25.1...v0.26.0
[0.25.1]: https://github.com/Artui/django-service-specs/compare/v0.25.0...v0.25.1
[0.25.0]: https://github.com/Artui/django-service-specs/compare/v0.24.0...v0.25.0
[0.24.0]: https://github.com/Artui/django-service-specs/compare/v0.23.0...v0.24.0
[0.23.0]: https://github.com/Artui/django-service-specs/compare/v0.22.0...v0.23.0
[0.22.0]: https://github.com/Artui/django-service-specs/compare/v0.21.1...v0.22.0
[0.21.1]: https://github.com/Artui/django-service-specs/compare/v0.21.0...v0.21.1
[0.21.0]: https://github.com/Artui/django-service-specs/compare/v0.20.0...v0.21.0
[0.20.0]: https://github.com/Artui/django-service-specs/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/Artui/django-service-specs/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/Artui/django-service-specs/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/Artui/django-service-specs/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/Artui/django-service-specs/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/Artui/django-service-specs/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/Artui/django-service-specs/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/Artui/django-service-specs/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/Artui/django-service-specs/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/Artui/django-service-specs/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/Artui/django-service-specs/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/Artui/django-service-specs/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/Artui/django-service-specs/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/Artui/django-service-specs/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/Artui/django-service-specs/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/Artui/django-service-specs/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/Artui/django-service-specs/compare/v0.4.2...v0.5.0
[0.4.2]: https://github.com/Artui/django-service-specs/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/Artui/django-service-specs/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/Artui/django-service-specs/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Artui/django-service-specs/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Artui/django-service-specs/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Artui/django-service-specs/compare/v0.0.0...v0.1.0

# Where an argument comes from

A call's arguments can arrive from several places at once: a route's captures,
the query string, the body, a tool's arguments, a command-line option, and the
server itself (a provider's keys, `server_arguments`, the dispatcher's seeds).
Every mount answers a name that arrives from more than one of them by the same
six rules, and the kernel holds them as functions each mount calls, so the
answer is one answer:

- [`merge_sources`][django_service_specs.sources.merge_sources.merge_sources],
  per call, merges a route's captures into what the caller sent;
- [`check_sources`][django_service_specs.sources.check_sources.check_sources],
  where a mount registers a spec, refuses a configuration that gives one name two
  homes;
- [`SOURCE_CASES`][django_service_specs.sources.source_cases.SOURCE_CASES] are
  the calls every HTTP mount answers alike, for its own endpoint tests.

## The rules

**P1. One name, one source, decided where the mount is built.** Every name a
call can carry has exactly one home, known at registration. A configuration
that gives one name two homes is refused at registration with
`ImproperlyConfigured`, on every mount alike, never resolved per call.
`check_sources` refuses the ones only a mount can see: a route capturing a name
the server fills, and a context argument named like one.

**P2. Reserved names are never caller names.** Dispatcher seeds, the call's
own names (`request`, `view`, `action`, `transport`) and a mount's own options
are not a caller's to send, and each is refused where it is known:

- The spec refuses the names every mount shares. When it is built it refuses a
  context argument named like any of them, `action` and `transport` included,
  and a service spec's read or shape named like one of the dispatcher's own
  seeds, `request` or `view`. A Validator's top-level field of such a name is
  refused when the spec's parameters are assembled, since a Validator may need
  the app registry: by `check_sources` and `check_seeds` where a mount
  registers the spec, and otherwise at a call.
- `check_sources(reserved=...)` refuses a parameter or a field named like one of
  the mount's own options, which only the mount knows. A read or a field named
  `action` or `transport` is refused only where a mount passes the name there.

A field named like a seed only the mount registers stays the caller's, as
[a registered seed](dispatching.md#pool-seeds) says.
A `reflected` read named `request` or `view` is accepted, since it is the
server's and not the caller's: the call's value fills it, and
[`server_owned_keys`][django_service_specs.specs.server_owned_keys.server_owned_keys]
names it. `check_sources(reserved=...)` reads every parameter, that one
included, so leave the call's own names out of `reserved`. A field of a `many`
spec's row may have either name, since it is no top-level argument.

**P3. The server outranks the caller, silently.** A server-owned value
replaces a caller's value of the same name, and the caller is not told, since
the value is not theirs to send. `merge_sources` drops the caller's value of
each `server_owned` name, and a capture of one; the mount lays the server's
values afterwards, through
[`apply_server_arguments`][django_service_specs.dispatch.apply_server_arguments.apply_server_arguments]
or its provider. A route capturing such a name is refused at registration (P1).
A withheld path, such as `address.secret`, is no top-level name, so
`merge_sources` leaves the field in and `apply_server_arguments` drops it.

**P4. The URL names the resource; the caller's other channels may repeat it but
not contradict it.** Where a route capture fills a parameter and the caller
also sends that name in the query or body, equal values pass and differing ones
are refused with
[`ConflictingArguments`][django_service_specs.parameters.conflicting_arguments.ConflictingArguments],
an `InvalidArguments`, so a `400` on HTTP, naming the parameter. The two are
compared once each is read as the parameter's type, so `PUT /clubs/3` with
`{"club": 3}` or `?club=3` passes, and with `{"club": 4}` is refused. A capture
named like a Validator field is a namesake and exempt: it is no argument, and
the field stays the body's whatever the capture holds, since a converter's
`to_python()` value and the field's value live apart. A hashid route
`notes/<hashid:id>/` hands `42` while the body's `id` reads `"h42"`, and both
name the same note.

**P5. A capture no parameter declares is not an argument.** It stays on
`view.kwargs`, where a `kwargs` provider or a spec reading its scope off the
view uses it, and `merge_sources` leaves it out of the arguments.

**P6. Context arguments follow the rules of any parameter.** A route may
capture one, and P1 to P5 apply to it as to a read.

## Per call

An HTTP edge reads its own wire into two mappings and hands both:

```python
from django_service_specs import merge_sources

arguments = merge_sources(
    spec,
    route=view.kwargs,
    sent=request.GET,
    server_owned=server_names,
    flat=True,
)
```

`sent` is what the caller sent, **before** the edge lays the route over it and
before it coerces anything, since P4 compares the two. Which of the query and
the body it holds on a write is the edge's: the rules leave a write's target
reads where each mount reads them. An edge that reads a name from one channel
and drops it from another (a write's target reads, read from the query and
dropped from the body) still checks both: it calls `merge_sources` on each
channel and keeps the answer for the one it reads. The answer is `sent` less
the server's names, with each capture that is an argument laid over it and
read through
[`coerce_flat`][django_service_specs.parameters.coerce_flat.coerce_flat]. With `flat=True`,
for a query string or a form, `sent` is coerced in the same call, so every
malformed value comes back in one refusal; without it, for a JSON body, the
rest of `sent` is left for the shape check. [Which captures are
arguments](http.md#which-route-captures-are-arguments) is
[`route_captures`][django_service_specs.specs.route_captures.route_captures]'
split, which `merge_sources` calls and which stays public for an edge that only
needs the split.

## At registration

```python
from django_service_specs import check_sources

check_sources(
    spec,
    captures=pattern_names,
    mapped=route_kwargs,
    server_owned=server_names,
    reserved={"page", "page_size"},
)
```

An HTTP mount learns its route's captures only from a request, so it calls
`check_sources` with the request's captures where it first reads them, before
`merge_sources`, or from a Django system check that walks its URL patterns; a
tool, a command or a task knows its names where it registers the spec. Every
refusal it finds is named in one `ImproperlyConfigured`, as
[`check_seeds`](dispatching.md#checking-a-spec-where-it-is-registered) names
its own. A mount that lays the keys a provider fills, as well as its
`server_arguments`, passes
[`server_owned_keys`][django_service_specs.specs.server_owned_keys.server_owned_keys]
in `server_owned` too.

## Proving a mount

Each [`SourceCase`][django_service_specs.sources.source_case.SourceCase] is one
call a mount makes on its own endpoint, serving reads `club` (a required
integer the route captures) and `note` (an optional string), with `owner`
filled from the server: the route, what the caller sends, and either the
arguments the reads receive or the names a `400` refuses. A mount parametrizes
its endpoint test over `SOURCE_CASES`, so each mount proves the same answers;
the kernel runs them through `merge_sources`.

## Not a second source

An answer an MCP client gives to an elicitation that supersedes one of the
call's arguments (django-spec-mcp's) is a re-asked value, not a second source:
the server asked the caller again for that argument, and the answer replaces
the first one before the call is dispatched. No rule here compares the two.

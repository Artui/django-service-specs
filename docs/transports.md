# The transports compared

One spec is declared once and served by any of five distributions over this
kernel: [django-spec-rest](https://artui.github.io/django-spec-rest/) (DRF),
[django-spec-html](https://artui.github.io/django-spec-html/) (pages and
plain-Django JSON views),
[django-spec-cli](https://artui.github.io/django-spec-cli/) (management
commands), [django-spec-mcp](https://artui.github.io/django-spec-mcp/) (MCP
tools) and [django-spec-agents](https://artui.github.io/django-spec-agents/)
(Pydantic AI tools). Only django-spec-rest imports DRF.

They run the same `dispatch`, but what each one does around it differs. This
page lists the differences a spec author can notice; the linked page owns each
behaviour.

| Behaviour | REST | HTML | CLI | MCP | Agents |
| --- | --- | --- | --- | --- | --- |
| [An argument no parameter declares](arguments.md#the-closed-argument-set) | Ignored | [Selector pages](https://artui.github.io/django-spec-html/selectors/) ignore a query key; the [JSON views](https://artui.github.io/django-spec-html/http/) refuse it | Refused: there is no such option | Refused, unless the tool is registered to ignore | Refused, unless the toolset is built to ignore |
| [A permission check refuses](dispatching.md#permissions) | 403; DRF's not-authenticated answer when no one authenticated | 403 | Exit code 4 | JSON-RPC error `-32006` under HTTP 403 | The run ends, unless [`reraise`](https://artui.github.io/django-spec-agents/policy/#a-denial-is-not-a-tool-failure) leaves the denial out |
| [A route capture the spec does not declare](http.md#which-route-captures-are-arguments) | Not sent as an argument | `ImproperlyConfigured` on the request, unless `route_kwargs` drops it | No routes | No routes | No routes |
| [`PATCH` over a Validator with `supports_partial = False`](declaring.md#partial-updates) | Validates every field, as `PUT` does | The method changes nothing: the spec's `partial` decides | No methods | No methods | No methods |
| [A choice in the output](paging-and-projection.md#a-choice-that-is-also-an-input) | The stored value | JSON views: the stored value. A page's `target_display` and `row_displays`: the display, through [`spoken_choices`][django_service_specs.output.spoken_choices.spoken_choices] | JSON Lines: the stored value; a table: the display | The stored value; the output schema carries the display as its `title` | The stored value; the return schema carries the display as its `title` |
| A description of the operation, from its docstring | n/a | n/a | `--help` shows the first paragraph | [No fallback](https://artui.github.io/django-spec-mcp/concepts/#the-tool-description): pass `description=` | [Falls back to the docstring](https://artui.github.io/django-spec-agents/spec-tools/quickstart/) when `descriptions` names none |
| [`view` in the call context](dispatching.md#the-calls-context) | The DRF view | The Django view | `None` | `None` | The run's `call_context` entry, else `None` |
| [A read beside an untyped `kwargs` provider](declaring.md#providers-and-preconditions) | Optional in a write's OpenAPI and `OPTIONS` schemas | Not demanded by dispatch | An optional option | Optional in the input schema | Optional in the tool's schema |

## Notes

- **Choices on pages.** `project_payload` keeps the stored value, so a page
  shows the display only where the transport calls `spoken_choices`. A
  django-spec-html release that does not call it yet shows the stored value.
- **Return schemas.** A Pydantic AI model is not sent a tool's return schema by
  default, so django-spec-agents shows it the display only on a toolset that
  [includes return schemas](https://artui.github.io/django-spec-agents/spec-tools/quickstart/).
- **Descriptions.**
  [`spec_description`][django_service_specs.specs.spec_description.spec_description]
  reads a spec's docstring for a transport that wants it. The rows above are
  each transport's own reading.
- **`view`.** A seed named `view` supplies what a callable's `view` parameter is
  handed and leaves the call context as it was (see
  [`CALL_SEEDS`][django_service_specs.pool.call_seeds.CALL_SEEDS]).
  django-spec-agents refuses one among its `pool_seeds` and takes it from
  [`call_seeds`](https://artui.github.io/django-spec-agents/spec-tools/quickstart/#per-call-seeds-and-the-runs-context).
- **Untyped providers.** The reach is the kernel's, so it holds for every
  transport. Building such a spec warns with
  [`UntypedProviderWarning`][django_service_specs.specs.untyped_provider_warning.UntypedProviderWarning]
  of a required read it relaxes that it does not take by name, and with
  [`UntypedProviderOverwriteWarning`][django_service_specs.specs.untyped_provider_overwrite_warning.UntypedProviderOverwriteWarning]
  of an optional read or filter whose sent value its answer may replace and
  that it does not take by name.
- **A principal acting for another.** `dispatch` checks each link of a chain
  it is handed, and a transport that dispatches `request.user` hands it none. A
  transport that authorizes first with
  checks of its own asks them of each link too, before it mints a grant for the
  [`ActingFor`][django_service_specs.authorization.acting_for.ActingFor]
  ([acting for someone](dispatching.md#acting-for-someone)). A transport that
  carries a chain must not carry a `request` whose user is one link, unless its
  checks and callables read `principal` or `user`: a check judging `request.user`
  judges that person for every link. It asks its checks with a fresh
  `call_context` dict for each link, or keys the answers it keeps by principal,
  since the copies dispatch makes per link start from what the dict already holds,
  and an answer cached there earlier answers for every link.
- **A principal logged in as another.** A transport that serves impersonated calls
  hands `dispatch`, and each function it runs first, the
  [`Impersonating`][django_service_specs.types.impersonating.Impersonating]
  itself, one object for the whole call, never the subject alone: a grant covers
  that object only, and handed the subject no policy is asked and the actor is
  lost ([logged in as someone](dispatching.md#logged-in-as-someone)). A transport
  that asks checks of its own asks them of the subject, after `authorize`, which
  asks the policy. It reads the actor from its own session or token, never from an
  argument or a header the caller sets.
- **A step that can stop a call.** A spec's preconditions run in whichever process
  dispatches the call, so a transport that queues one runs them in its worker, after
  the call is accepted. [Stopping a call](dispatching.md#stopping-a-call) says what
  that costs.

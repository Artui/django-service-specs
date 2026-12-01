# Portable specs

One spec can be mounted unchanged on every transport:
[django-spec-rest](https://artui.github.io/django-spec-rest/),
[django-spec-html](https://artui.github.io/django-spec-html/),
[django-spec-cli](https://artui.github.io/django-spec-cli/),
[django-spec-mcp](https://artui.github.io/django-spec-mcp/),
[django-spec-agents](https://artui.github.io/django-spec-agents/) and
[django-spec-tasks](https://artui.github.io/django-spec-tasks/). This page lists
what a spec declares to run on all of them, and then what no transport removes.
[The transports compared](transports.md) lists the differences between them.

Async is not a portability axis: `dispatch` runs an async service or selector
from sync code on every transport.

## The seats that run everywhere

A write and a read declared with these seats were answered on all six transports,
unchanged:

- **A validator that reads its input as plain fields**: a
  [`FormValidator`](forms.md) over a plain form.
- **A kernel `PermissionCheck`**, declared on the spec.
- **A presenter over a dataclass**, with one output field marked
  `FieldMarking.label()`.
- **Flat scalar parameters**: strings, numbers, booleans, and choices over them.
- **A name** that matches
  [`PORTABLE_NAME`][django_service_specs.types.portable_name.PORTABLE_NAME],
  the pattern an agent tool name must match.
- **A list read that declares no `page` or `limit`**: the names in
  [`PAGING_ARGUMENTS`][django_service_specs.types.paging_arguments.PAGING_ARGUMENTS]
  are the paging a transport adds itself, so a read declaring one is refused by
  MCP for a tool it pages and by agents for a list tool. `ordering` stays the
  spec's to declare.
- **No callable that declares `request` or `view`**, which the limits below
  explain.
- **A declared `metadata["json_schema"]` fragment**, when the schema a client
  reads needs a title or a description the declarations do not derive. Every
  transport that advertises a schema takes it from the kernel's builders, so the
  fragment reaches all of them ([the fragment](schema.md#a-schema-the-spec-declares)).

```python
--8<--
docs/examples/portable_spec.py:portable
--8<--
```

The same two specs are the REST routes, the HTML form and page, the CLI commands,
the MCP tools, the agent tools and the task callers.

## The limits that stay

A transport cannot remove these, so a spec meant to be portable plans around
each.

- **The request and the view.** The CLI and tasks have neither, agents usually
  have none, and `view` is `None` everywhere but REST and HTML. A target lookup
  reading `view.kwargs` gets nothing off HTTP: declare the capture as a read, so
  it arrives as an argument.
- **`call_context["action"]`** is the DRF action on REST, the tool name on MCP
  and agents, and `None` on HTML, the CLI and tasks. Branch on
  [`call_transport()`][django_service_specs.types.call_transport.call_transport],
  never on `action`.
- **Asking mid-call.** A call that needs more input ends the run on the CLI and
  in tasks (the CLI exits with code 8, a task ends `INPUT_REQUIRED`), and the
  caller runs it again with the answer.
- **Uploads** cross only REST and HTML.
- **Task semantics.** A task whose run lapsed is run again only under
  `idempotent=True`. With `atomic=False` it can end `ABANDONED`, its outcome
  unknown. Its output is capped by `max_output_bytes`. Its validator runs in the
  worker, later than the enqueue.
- **Declared permissions.** MCP and agents refuse a spec with
  `permissions=None`; REST falls back to the permission classes of the view.
- **DRF seats.** `SerializerValidator` and `DRFPermissionCheck` run off HTTP
  through an offline request and view, wherever DRF is installed.
  django-spec-mcp is DRF-free by layer, so a spec bound for it declares kernel
  seats instead.

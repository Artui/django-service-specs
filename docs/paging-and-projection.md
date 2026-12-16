# Paging and projection

A transport that serves an operation to an agent does two things to its output
that an HTTP response does not. It serves a long list **a page at a time**, so
one call cannot pour a whole table into a model's context. And it **shapes
each row for its reader**: an identifier is passed to the next tool rather than
read out, a choice is named by its display in the schema while the row keeps
the stored value, and plumbing is not shown at all.

Both are functions a transport calls between dispatch and the wire. Neither is
applied by [`dispatch`][django_service_specs.dispatch.dispatch.dispatch],
[`present`][django_service_specs.dispatch.present.present], so a caller that
names no audience is not projected: no marking
applies to it, so it is served every field, each value as presented, and a
list as a bare array.

```python
--8<--
docs/examples/paging_and_projection.py:declare
--8<--
```

The output says who each field is for, with the
[`FieldMarking`][django_service_specs.output.field_marking.FieldMarking]s
described under [declaring an operation](declaring.md): `id` is a handle,
`title` names the record, `author_id` is plumbing, `status` is content
whose choices have displays, and `price` and `published_on` are content
rendered through a formatter.

## Built once, where the transport registers

```python
--8<--
docs/examples/paging_and_projection.py:register
--8<--
```

[`audience_projection_for_spec`][django_service_specs.dispatch.audience_projection_for_spec.audience_projection_for_spec]
reads the spec's [`Output`][django_service_specs.output.output.Output] into an
[`AudienceProjection`][django_service_specs.output.audience_projection.AudienceProjection]:
each field's marking, the one field marked as the label, each choice field's
displays, and the same again for every nested output that has anything to
project. A second field marked as the label is refused here, naming both: a
record has one name.

[`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
takes that projection and describes what the projected payload will carry, and
`paginate=True` wraps the list in the page envelope. This is `output_schema`
above:

```json
{
  "type": "object",
  "properties": {
    "items": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "id": {
            "type": "integer",
            "description": "An identifier to pass to other tools. Never read it out."
          },
          "title": {"type": "string"},
          "status": {
            "type": "string",
            "oneOf": [
              {"const": "draft", "title": "Draft"},
              {"const": "published", "title": "Published"}
            ]
          },
          "price": {"type": "string", "examples": ["EUR 9.99"]},
          "published_on": {"type": ["string", "null"], "examples": ["31 January 2026"]}
        },
        "required": ["id", "title", "status", "price", "published_on"]
      }
    },
    "page": {"type": "integer"},
    "totalPages": {"type": "integer"},
    "hasNext": {"type": "boolean"}
  },
  "required": ["items", "page", "totalPages", "hasNext"]
}
```

Each change to the item is the mirror of one the payload undergoes:

- `author_id` is gone from the properties and from `required`.
- `status` keeps its stored values, and each carries its display as a
  `title`: a `oneOf` of `{"const": value, "title": display}`, the
  `{const, title}` entries an input schema gives a labelled choice too. The row serves `"published"`, and
  the schema tells the model to call it "Published".
- `price` and `published_on` are described as what their formatters produce,
  and nothing they said about the value before survives: the `"format"` of a
  decimal and a date is gone, since `"EUR 9.99"` is neither. `"null"` stays
  in `published_on`'s type, because a null is never formatted. It stays
  however the property stated it - in a type list, as a `{"type": "null"}`
  member of an `anyOf` (how a dataclass field typed `X | None` is described),
  as `None` among an `enum`'s values (a nullable choice), or as a
  `{"const": null}` entry of a `oneOf` (a labelled one) - and is always written
  as the formatter's type followed by `"null"`; an `enum` in the formatter's
  own fragment lists `None` too, and a `const` becomes an `enum` of that value
  and `None`, so the two never disagree.
- `id` keeps its values on both sides - a handle is passed to other tools,
  which take the stored value - and carries `handle_description`, the
  transport's sentence for a handle whose marking declares no description of
  its own. It defaults to nothing: what to do with an identifier is advice
  for one kind of reader, and only the transport knows which kind is reading.

The projection applies to the item, never to the array or the envelope around
it, whose keys belong to no `Output`.

## A choice that is also an input

A choice an agent reads is often one it sends next: it lists the books, then
calls a tool that sets a book's status. So the projection never replaces a
choice's value with its display. The row carries the stored value, the value
an input declaring the same choices accepts, and the schema carries the
display as that value's `title`, which is how the input schema of such a tool
names it too. A model reads "Published", sends `"published"`, and the call
passes the choices check. A display-only value would be refused there as
"not one of the available choices", since an input accepts values, never
displays.

This holds for every choice, marked or not; a `HANDLE` is not needed to keep
one sendable.

A transport whose reader is a person, a rendered page rather than a model,
shows the display instead. It calls
[`spoken_choices`][django_service_specs.output.spoken_choices.spoken_choices]
on what `project_payload` returned, which replaces each choice's value with
its display at every depth, an array member by member, and leaves a `HANDLE`
and a formatted field as they are. Never on a payload an agent reads: no
tool accepts a display as input. A formatted field is the exception, since its formatter decides
what is served, so a field another tool takes as input is not formatted.

## Formatting a value

A [`ValueFormatter`][django_service_specs.types.value_formatter.ValueFormatter]
is a transform and the JSON type it produces, declared together, and a
[`FieldMarking`][django_service_specs.output.field_marking.FieldMarking]
carries it. `euros` above is the generic form: `render` turns the presented
value - the decimal's string - into the string a reader is told, `produces`
is the type the schema states, and `schema` adds what the produced value
looks like. A fragment naming `type` is refused, so a formatter cannot
advertise one type and declare another.

[`FieldMarking.timestamp`][django_service_specs.output.field_marking.FieldMarking.timestamp]
is a formatter already written: a date-time as a local string, `strftime`'s
`fmt` defaulting to day-first and 24-hour, with the example in the schema
rendered from that same format. A date-time is converted to Django's active
time zone, which is the only zone it can be rendered in: the projection is
built once, before any request, so a zone chosen per call would describe one
payload and serve another. A date, like `published_on`, is read as midnight,
which is why its format names no time. A string that is not a date-time, and
one shaped like a date-time that names no real moment (the thirtieth of
February), is served as stored: one row's bad data does not fail the page it is
on.

[`ValueFormatter.duration`][django_service_specs.types.value_formatter.ValueFormatter.duration]
is the other one written, declared through
`FieldMarking.formatted(ValueFormatter.duration())`: a duration as `1h 30m`,
in days, hours, minutes and seconds, never folded into months or years. It
reads a `timedelta`, or the ISO 8601 or Django spelling a presenter wrote for
one; anything else is served as stored, as with `timestamp`. The field's own
`format: duration` describes the stored value for every other caller, so a REST
reader still gets `PT1H30M`.

Both sides of the projection read one formatter, so the payload and the
schema change together, and a formatter decides over the rest of the field's
declaration:

- it wins over a choice's values and titles, being the transform an author
  wrote by hand: the row serves what it produces;
- it is never applied to a `HANDLE`, which another tool takes as input, so a
  marking that declares both is honoured as the handle;
- a null passes through it unformatted.

## Asking for raw values

Formatted text reads well and cannot be computed with: `"$9.99"` cannot be
added, and `"01 May 1974"` sorts by its day. A transport can let one call ask
for the values without their formatting, and only a formatter that opts in
gives way. None does by default, `timestamp` and `duration` included, because
a formatter can also mask.

```python
--8<--
docs/examples/paging_and_projection.py:raw_declare
--8<--
```

**Opting in says the formatter's input may be shown as it is**, not only the
text it makes of it. `byline` writes an author's name, and its input is the
whole author. With the formatter gone, the nested output's own projection
applies, so `id`, hidden there, stays out; with nothing marked in `AuthorRow`,
the whole object would be sent. Mark what must not be seen before opting in a
formatter over an object.

```python
--8<--
docs/examples/paging_and_projection.py:raw_call
--8<--
```

[`split_raw_values`][django_service_specs.output.split_raw_values.split_raw_values]
takes `raw_values`, the name in
[`RAW_VALUES_ARGUMENT`][django_service_specs.types.raw_values_argument.RAW_VALUES_ARGUMENT],
off the call and returns the projection to present it with. Left out, `null`
or `false`, the call is formatted; `true` gives
[`AudienceProjection.raw()`][django_service_specs.output.audience_projection.AudienceProjection.raw];
anything else, `1` included, is refused as `InvalidArguments` before the spec
runs. A call sending `true` is served:

```json
{
  "title": "The Dispossessed",
  "price": "9.99",
  "published_on": "1974-05-01",
  "status": "p.",
  "author": {"name": "Ursula K. Le Guin"}
}
```

`status` is still an initial, since `initial` did not opt in. The raw value is
what the presenter returned: a decimal is its string, so a reader that adds it
reads it as a number first.

[`raw_values_schema`][django_service_specs.output.raw_values_schema.raw_values_schema]
is the argument's own schema, for the tool's input. It names the fields the
argument changes, by their path, with each formatter's `description`, so the
`description` is where to say a unit:

```json
{
  "type": "boolean",
  "description": "Send true to add, average, sort or chart the fields below, or to bind a widget to them: this call then returns them without formatting. Leave it out to read them. Fields it changes: price (US dollars); published_on; author."
}
```

It is `None` where no field opted in, or none that did can be reached: one
under a hidden field, or under a formatter that did not opt in, is never
shown. There `split_raw_values` returns what it was given, so a spec whose own
parameter or
[context argument](declaring.md#a-spec-that-reads-its-scope-off-a-view) is called
`raw_values` receives it. On a tool that does offer the argument the caller's
value never reaches the spec, nor its `build`, so a transport should refuse that
name where it registers the tool, as it does `page` and `limit` on a paged one.

`raw_values=True` on `spec_output_schema` describes both calls in one schema.
Each opted-in field keeps its title and description around an `anyOf` of what
the formatter produces and the raw value, whose side says the unit. This is
`price`:

```json
{
  "anyOf": [
    {"type": "string", "description": "US dollars."},
    {
      "type": "string",
      "format": "decimal",
      "description": "Unformatted, sent when raw_values is true. Formatted: US dollars."
    }
  ]
}
```

## Roles for a display

A display that lays a row out, a tool card drawing titled rows say, needs to know
which field names the row, which are handles to leave out, and which hold a
moment or a duration.
[`output_field_roles`][django_service_specs.dispatch.output_field_roles.output_field_roles]
answers that for one row of a spec's output, from the same projection the payload
goes through:

```python
--8<--
docs/examples/paging_and_projection.py:roles
--8<--
```

`id` is marked as the handle and `number` as the label; `due_at` is marked
nothing, so its `date-time` format makes it a `moment`:

```json
{
  "id": {"role": "handle"},
  "number": {"role": "label"},
  "due_at": {"role": "content", "kind": "moment"}
}
```

A field's `kind` is its formatter's `kind` when one formats it:
`ValueFormatter.timestamp()` sets `moment`, `ValueFormatter.duration()` sets
`duration`, and a host's own formatter names its own with
`ValueFormatter(..., kind="amount")`. An unformatted field takes its kind from
its `format`, `date-time` and `date` as a `moment` and `duration` as a
`duration`. A handle has no kind, hidden fields and plain content are left
out, and only the row's top level is described. A spec that presents
affordances adds an `affordances` object to each row, and the roles name it a
`handle`, `"affordances": {"role": "handle"}`: it says what may be called on the
row rather than what the row holds, so a display leaves it out with the other
handles. Nothing of this reaches the schema a model reads: it is for a display
beside the payload, and a transport that holds a projection with overrides
passes it as `projection=`.

## Serving a page

```python
--8<--
docs/examples/paging_and_projection.py:call
--8<--
```

`page` and `limit` are the tool's own arguments, not the spec's: they never
reach `dispatch`, whose argument set is closed.

[`paginate_output`][django_service_specs.dispatch.paginate_output.paginate_output]
slices a list result's value into one
[`OutputPage`][django_service_specs.types.output_page.OutputPage]. `page`
defaults to 1 and `limit` to
[`DEFAULT_PAGE_SIZE`][django_service_specs.dispatch.paginate_output.DEFAULT_PAGE_SIZE].
Both are clamped at both ends - `limit` to between 1 and `max_page_size`,
`page` to between 1 and the last page that exists - and the clamp is reported
rather than silent: the envelope's `page` is the page actually served, and
`totalPages` and `hasNext` are counted at the limit actually used. A queryset
is counted with one `COUNT` before it is sliced, so a page past the end is
never an unbounded `OFFSET`, and no page is longer than the rows counted, so
a `limit` no `max_page_size` bounds, however large, still serves every row
where a `LIMIT` past 64 bits would be refused by the database. The envelope
reports the `limit` asked for.

Whether to page is read off the spec, never off the result's kind. A `LIST`
selector spec is paged, as is a write whose output selector is a `LIST`, and
[`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
describes either as the envelope under `paginate=True`. A `many` write, and
one declaring [`returns_many`](declaring.md#a-service-returning-rows), come
back as `kind="list"` too, but their rows are what the service returned, all
of them, and they are never paged: their schema is a bare array whatever
`paginate` says, so a transport paging every `"list"` result would serve an
envelope its schema does not describe.

The names a caller pages by, and the ceiling, are the transport's. They are
not arguments of the spec, whose argument set is closed, so the tool takes
them off the call before dispatch sees the rest; and two mounts of one spec
may well allow different page sizes.

[`present_for_audience`][django_service_specs.dispatch.present_for_audience.present_for_audience]
is `present` followed by the projection, and the page's rows are what it
presents. [`envelope`][django_service_specs.types.output_page.OutputPage.envelope]
then wraps them. With three books, page 2 at a limit of 2 is:

```json
{
  "items": [
    {
      "id": 3,
      "title": "A Wizard of Earthsea",
      "status": "published",
      "price": "EUR 9.99",
      "published_on": "01 November 1968"
    }
  ],
  "page": 2,
  "totalPages": 2,
  "hasNext": false
}
```

`include_total=True`, passed to `paginate_output` and to `spec_output_schema`
alike, adds `total` after `hasNext`: the rows across every page, which is the
count already taken before the slice, so it costs no query. The schema lists the
integer `total` last in `properties` and `required`. It is off by default, and a
transport turns it on for both or for neither, so the schema never advertises a
key the envelope does not write.

The order matters. Paging first means only the page's rows are read and
presented. Projecting before wrapping means the projection never walks the
envelope's keys.

A selector spec declaring [`affordances`](affordances.md#answers-for-each-row-of-a-list)
pages the same way. Dispatch answers them on the queryset before
`paginate_output` slices it, so each page's rows carry the `affordances` object
the whole list would have, and the projection passes that object through
whole, `reason` included. `spec_output_schema` puts it on the item inside the
envelope, with or without `paginate=True` and `projection=`.

From async code, present with
[`apresent`][django_service_specs.dispatch.apresent.apresent], which runs the
queries in the executor, and project what it returns with
[`project_payload`][django_service_specs.output.project_payload.project_payload]:
projecting reads only the presented data and the declaration, so it is safe on
the event loop.

## One spec, two mounts

```python
--8<--
docs/examples/paging_and_projection.py:override
--8<--
```

`overrides` replaces the declared marking of the fields it names, for this
mount only. Here a tool whose callers go on to look up the author keeps
`author_id`, as a handle:

```json
{
  "id": 1,
  "title": "The Dispossessed",
  "status": "published",
  "price": "EUR 9.99",
  "published_on": "01 May 1974",
  "author_id": 1
}
```

An override that leaves two fields marked as the label is refused in the
mount's `name`, and so is a declaration that marks two, with or without
overrides: the refusal calls the output by `name` where it gave one, and
`Output` where it did not.

## A caller naming no audience

```python
--8<--
docs/examples/paging_and_projection.py:unprojected
--8<--
```

`present` applies no marking, so the same spec over HTTP still serves every
field, each choice as its stored value and each formatted field as it was
presented:

```json
{
  "id": 1,
  "title": "The Dispossessed",
  "status": "published",
  "price": "9.99",
  "published_on": "1974-05-01",
  "author_id": 1
}
```

Render an agent's **answer** with the projection. A pipeline that feeds one
spec's output into the next keeps presenting with `present`, or the handles
the next step reads by will have been projected away.

## Shaping each row by the call

Paging and projection are the transport's. What a caller may ask of the rows
themselves - which fields, a query over each - is the spec's, declared as its
`shapes`: Parameters beside its `reads` that no callable receives by name.

```python
--8<--
docs/examples/paging_and_projection.py:shapes
--8<--
```

`fields` is an argument like any other to the caller: it is in
`spec_input_schema`, with its `uniqueItems` from `json_schema_extra`, it is
shape-checked, so a field not among its choices is refused before the
selector runs, and an undeclared argument beside it is still refused. It
never reaches the selector, which declares no `fields` and would fail if
handed one. What the caller sent reaches the presenter on the
[`PresentationContext`][django_service_specs.output.presentation_context.PresentationContext]
as `shapes`, by name and read-only, with an argument left out absent rather
than `None`, so `ChosenFields` renders every field unless the call chose some.
Every row of a list is handed the same context, and so the same `shapes`.

A selector that should load what the presenter will render reads the same
mapping by declaring the [`shapes` seed](dispatching.md#the-calls-shapes),
never the shape by its own name. Here the author's row is joined only when
the caller chose `author`, or chose nothing, so each page is one query
whichever fields were asked for:

```python
--8<--
docs/examples/paging_and_projection.py:shapes_seed
--8<--
```

**A spec declaring `shapes` promises no field of a row.** A shape is the
presenter's to apply, and the kernel cannot see which keys it leaves out: an
adapter's `always_present` follows its library's rendering rule, not the call.
So
[`spec_output_schema`][django_service_specs.schema.spec_output_schema.spec_output_schema]
lists no presenter field in any `required`, at any depth, wherever the item
sits: the item itself, an array's `items`, or a page's. Here even `id`, which
every row carries, is not required, and a client is never promised a key a
row may not carry. What the kernel writes around the item keeps its own: the
`affordances` object dispatch adds to each row, and a page's envelope. A spec
declaring no shapes keeps the `required` its presenter's `always_present`
states.

A shape is refused by its declaration, before the call runs, never by its
presenter: the choices on `fields` are what turns away a field the presenter
cannot render, and a presenter that raised on one would fail after the
selector had read the rows. The schema advertises the same choices, so a
client is told the line before it crosses it.

## The pieces on their own

A transport with a schema or a payload that did not come from a spec uses the
two halves directly:
[`annotate_output_schema`][django_service_specs.output.annotate_output_schema.annotate_output_schema]
applies a projection to an item schema, or to an array of them, and
[`project_payload`][django_service_specs.output.project_payload.project_payload]
applies it to a presented value. Both return their input unchanged for an
empty projection, and neither modifies what it is given.

`project_payload` and
[`spoken_choices`][django_service_specs.output.spoken_choices.spoken_choices]
read rows out of a tuple as they do out of a list, and answer with a list. A
row that is itself a named tuple, such as one from `values_list(named=True)`,
comes back as an object keyed by its field names, as the schema describes it,
without its hidden fields. It is taken for a row when the projection knows at
least one of its fields: a marked one, a nested one, or one whose choices have
displays. A named tuple with none of those, such as a `Page(rows, total)`, comes
back as a list, with the rows inside it projected.

A page can be taken for a row: `Page(items, total)` holding orders that have a
nested `items` of their own. So inside a named tuple, a field the nested output
does not mark is also dropped where the outer output hides that name, and
formatted where the outer output formats it, since a formatter can be a mask. A
formatter that declares `raw_on_request=True` is not applied this way. A real
row pays for this where a nested field shares its name with such an outer field:
it is dropped though the schema lists it, or sent formatted though the schema
gives its plain type, which a client that validates may reject. To avoid that,
mark the field in the nested output, or return the row as a dict.

A formatter reached this way is not covered: it is handed its value as it is,
hidden fields included, as it is when the page is a dict. That is the orders'
own formatter on `items`, which gets the page's orders, and a formatter the
nested `items` declares on one of its fields, which gets that field of an order.
One that counts shows nothing; one that writes out its whole input, `str` say,
sends what the orders hide. Name a page's field differently from every field
its rows mark or nest, and none of this applies.

A named tuple row is an object once projected, so `spoken_choices` on that
result reads it as one: what a field the projection does not know holds keeps
its stored values, where a row inside it would have been spoken in a list.

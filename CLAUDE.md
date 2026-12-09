# django-service-specs

Guidance for working in this repository.

## What this package is

A service contract for Django. An operation is declared once - what it takes,
who may run it, how its arguments are validated, what it returns - and any
transport dispatches it: an HTTP view, an MCP tool, an agent tool, a management
command, a background task.

Two positions shape everything else, and both read as limitations:

- **Django is the base, and the only one.** There is no pure-Python protocol
  layer beneath the kernel and no Django-free subpackage inside it. A principal
  is a Django user, a target is a model row, a transaction is Django's.
- **DRF is an adapter, never a dependency.** The package exists so a Django
  project with business logic and no API framework can hand its operations to
  an agent, a command or a queue. Nothing in `django_service_specs` imports
  `rest_framework`, and nothing in the test environment installs it.

`djangorestframework-services` depends on this package rather than the other
way round: its `ServiceSpec` is the DRF adapter over this kernel, and every call
it serves runs through this package's `dispatch`.

## Commands

| Command | Does |
| --- | --- |
| `make init` | Sync all dependency groups and install the pre-commit hooks |
| `make test` | pytest with the 100% line+branch coverage gate |
| `make lint` | `ruff check` plus `ty check` |
| `make format-check` | `ruff format --check --diff` (CI runs this; `make lint` does not) |
| `make docs-build` | `mkdocs build --strict` |
| `make messages` | Regenerate the source catalog, `locale/en/LC_MESSAGES/django.po` (needs GNU gettext) |
| `make messages-check` | Regenerate it and fail on a difference (CI runs this in `lint`) |
| `make release-bump VERSION=X.Y.Z` | Rewrite the version and promote the changelog section |
| `RELEASE_BRANCH=release/X.Y.Z make release-check-branch` | Refuse a release branch whose version file, CHANGELOG heading or tag does not name X.Y.Z |

## Structural rules

Non-negotiable. They keep the package navigable.

1. **One exported class or function per file.** The file is named after the
   exported symbol in `snake_case`. One exception: a recursive pair, where each
   holds the other, lives in one file named for the container (`Parameters`
   with `Parameter`, `Output` with `OutputField`), because the alternative is a
   guarded import. A recursive group, not only a pair, does the same: functions
   that call one another round a cycle share one module named for what the group
   is, beside `utils.py`, and a public entry point among them stays in its own
   file as a thin caller. `mutations/nested_writes.py` is that module for a
   nested write, which writes each related row through the same create or update
   that is writing its parent.
2. **Private helpers used only in one file** stay in that file with a `_name`
   prefix.
3. **Non-exported helpers shared across files** go in that package's `utils.py`.
4. **Top-level imports only.** Lazy or function-local imports are forbidden
   unless the import targets a declared optional dependency gated behind an
   opt-in. Document the reason inline. A circular import is never the reason (rule 9).
5. **Full type annotations on every function and method signature.** `Any` is
   allowed only at the Django boundary where the type genuinely is `Any`, and
   the spec handed to a `PermissionCheck`, which the package that declares
   specs cannot name without a ring.
6. **`__init__.py` is the only re-export point.** Each `__init__.py` lists the
   public surface in `__all__`. Internal modules import from leaf paths, never
   from the package's `__init__`.
7. **The package root is a table of contents, not a drawer.** It holds
   `__init__.py`, `version.py`, `settings.py`, `apps.py`, and `locale/`, the
   source catalog, where Django looks for an app's translations, and nothing else;
   everything the package does lives in a subpackage. A subpackage is named
   for a **concern** (`parameters/`, `dispatch/`, `authorization/`) and never for
   a kind of thing - `helpers/`, `core/`, `common/` and `misc/` name nothing and
   become a flat root one level down. Three modules on one concern earn a
   directory. `types/` is the one standing subpackage, for value types: carriers,
   enums, and the predicates they need.
   There is no `exceptions/`: an exception lives in the subpackage that raises
   it.
8. **`types/` imports nothing else in the package, and that is load-bearing.**
   Any import of a submodule runs its package's `__init__` first, and a
   subpackage's `__init__` re-exports its whole surface. So a module that
   every subpackage imports must sit in a package whose `__init__` pulls in
   nothing: put it anywhere else and the first leaf to import it loads a
   pipeline that imports that leaf back, half-initialized. That is why
   `DispatchError` - the base every refusal before the run shares, and raised
   by nobody directly - lives in `types/` rather than `dispatch/`: there, the
   first `NotPermitted` to load pulled in `dispatch()`, which needs
   `authorize`, which needs `NotPermitted`. A function-local import would
   hide that cycle rather than remove it.
   `Affordance` sits there for the same reason, with the helpers its
   construction reads in `types/utils.py`: `ServiceSpec` imports it, and
   `affordances/`, which answers the conditions at the call and before it,
   imports `specs/`. `AffordanceDeclarer` sits there too: `ServiceSpec`
   inherits it, and `SelectorSpec`, which `service_spec` imports, names it to
   type and refuse its `affordances` values without importing `service_spec`
   back.

9. **No `if TYPE_CHECKING:` guard.** A guard hides an import cycle from the
   interpreter while the type checker still sees it, so every guard here is a
   cycle waiting to be broken, and types are imported like anything else. The
   ban is ruff's `TID251` (so `make lint` and CI run it) and
   `tests/test_package_graph.py`, which also holds the graph of every import
   acyclic. Break the cycle by structure: move the part that names the spec
   above the spec (`authorize*` and `Grant` are in `dispatch/` for that
   reason), reverse an edge, put the shared base in `types/`
   (`AffordanceDeclarer`), or keep a recursive pair or group in one file
   (rule 1). A function-local import hides the same ring and is no substitute
   (rule 4), so the test reads imports at every depth, and it allows no module
   ring at all.

## Naming the concepts

**No public name that Django, DRF or pydantic already uses for something else,
and Python's own vocabulary where it has one.** The package sits between all
three, so a borrowed name is read as theirs by everyone who knows them:

| Name | Not | Because |
| --- | --- | --- |
| `DispatchError` | a subclass of any service error | The pair with a service's own refusals says who refused: dispatch, before the operation ran, or the operation itself |
| `InvalidArguments` | `InvalidInput` | Parameters are declared, arguments are supplied, and this refuses the arguments |
| `NotPermitted` | `PermissionDenied` | Django and DRF both own that name |
| `PermissionCheck` | `Permission` | Django owns `Permission`: the auth model |
| `Output`, `OutputField` | `Result` | A dispatch result is a *value*; this is the declaration of what comes out, paired with `Parameters` for what goes in |

**One spelling each, so a rename is a replace.** No aliases, no
backwards-compatible second name, no re-export under an old spelling. The same
holds for the distribution and import names: `django-service-specs` and
`django_service_specs` appear verbatim and nowhere derived, so one search finds
every use of either.

## Constraints that look like tidy-ups

Each of these reads as an oversight and is not.

- **Dispatch errors are siblings of a service's own refusals, never
  subclasses.** Every consumer's exception ladder reads a service refusal as
  something the caller adapts to: an agent reads it and routes around it while
  the run continues. A denial declared as one becomes a tool result the model
  retries. And `InvalidArguments` is not a service validation error, because
  an MCP server tells a malformed argument shape from a business rule on
  well-shaped arguments by exactly that type difference.
- **Dispatch enforces the permission check by default.** A transport that has
  already authorized says so with a `Grant`, bound to one operation and one
  principal and not serializable, so it cannot cross a queue. Enforcement by
  omission is how an off-HTTP runner skips authorization with nothing warning.
- **A deactivated principal is refused by dispatch.** One rule,
  `authorization/is_deactivated.py`'s `is_deactivated`, read by `dispatch` (first, grant
  or no grant), by `resolve_principal`, and from the root by the transports, which
  refuse one before they read a request (django-spec-html's HTTP entry points do). The stock
  permission classes of the frameworks this adapts both pass one, so the
  refusal cannot wait for a permission check. Never fall back to an anonymous
  user.
- **An operation with no declared permission check is refused at
  registration.** Off HTTP there is no view to inherit a policy from, so an
  explicit allow exists for an operation that means it.
- **An adapter over an optional library is not exported from the root.** The
  root re-exports every other subpackage's `__all__`, adapters included, and
  `tests/test_init.py` enforces it. The pydantic adapter is the exception
  because re-exporting it would import pydantic for every consumer and fail
  for each one who never installed the extra. The exemption is one named set
  in that test, which also proves in a fresh interpreter that the root
  imports no such library; the reference test reads the same set. The filters
  adapter is exported and reads django-filter only inside the function that
  needs it, and a second named set in the same test holds that: neither the
  root nor importing the adapter's module may load the library.
- **Target resolution runs before validation.** The validator's context
  carries the resolved row, because an update's uniqueness check has to
  exclude the row being updated. Class-level authorization runs before either,
  so a refused principal learns nothing about which rows exist. Affordances
  run after both and before the run's transaction: a refusal describes the
  row's state, so a principal who may not see the row is refused first.

## Adding a feature

Branch first, always. Three touchpoints per change: the source file, the
`__init__.py` re-export, and the mirrored test file.

## Tests

`tests/` mirrors the source tree, one file per source file with the same name.
`pytest-asyncio` runs in auto mode. The coverage gate is **100% line and
branch**.

Never `# pragma: no cover`. If a branch cannot be reached, that is a signal to
restructure the code, not to exempt it.

Rules specific to this package:

- **No DRF in any environment the suite runs in.** Not in the dependencies, not
  in a dependency group, not as a test double. A suite that could import it
  could not notice the kernel reaching for it, and the `floor` job's
  install-alone step asserts the same thing from outside.
- **A transport's behaviour is tested against the transport's real producer.**
  Where a test double stands in for a protocol - a DRF serializer, a pydantic
  model, a `django.tasks` backend - check its shape against the real one, or
  every test using it agrees with the bug.
- **Where several checks can answer one input, size the test so the one it
  names is the one that answers**, and assert which message came back. The
  shape check runs before the Validator by design, so a Validator test fed a
  malformed argument passes without exercising the Validator.

## Type checking

`ty`, scoped to `django_service_specs` via `[tool.ty.environment]`. The
package ships `py.typed`, so consumers get the annotations.

Never a mypy-style `# type: ignore` in the package - a pre-commit hook rejects
it, because nothing here reads that pragma and leaving one implies a checker
that is not running.

## Comment budget

`#` comments and docstrings both count, in the package and in the tests:

- A class: at most three lines (its docstring plus comments in its body outside its methods).
- A function or method: at most one line (docstring plus comments inside it, or directly
  above it).
- A module: nothing before the first import (no module docstring, no header comment); a
  package `__init__.py` with nothing to export is empty.
- Exempt: directives (`# noqa`, `# ty:`, `# vX.Y.Z` pins), migrations, and a docstring
  the code or a test reads through `__doc__`, which is data.

A docstring a `:::` page renders (the object, and its public members unless `members:`
narrows them) is exempt too: it is the API reference. Comments around it still count.
Condense rather than move: a reason that does not fit is cut, not relocated to prose
elsewhere. The exception is a walkthrough comment inside a `--8<--` snippet section of a
`docs/` example: its prose moves onto the page beside the include. A body left empty by a removed docstring takes `...`. Ruff's E501 is on at 100
columns and `ruff format` never wraps a comment, so a line that does not fit is
condensed, not wrapped; an unbreakable string such as a URL takes `# noqa: E501`. The workbench's
`bin/comment-budget.py` lists the violations.

## Linting and formatting

`ruff` is the source of truth for both. Use `...` rather than `pass` for empty
bodies.

`make lint` does **not** run `ruff format --check`, and CI does. Run
`uv run ruff format --check` before pushing.

## Imports inside the package

Absolute and fully qualified, never relative - `ban-relative-imports = "all"` is
configured and enforced. isort order is stdlib, third party, first party.

`from __future__ import annotations` goes at the top of every annotated file.
`required-imports` in the isort config is what enforces it rather than leaving
it to memory, and the two exemptions are re-export `__init__.py` files and
Django's generated migrations.

## Compatibility floor

| | Minimum | Tested against |
| --- | --- | --- |
| Python | 3.10 | 3.10 through 3.14 |
| Django | 4.2 | 4.2, 5.0, 5.1, 5.2, 6.0, 6.1 |

Both floors match `djangorestframework-services`, which depends on this
package. Raising either here raises it there, so a floor change is a decision
about both packages rather than a tidy-up of one.

The suite runs on SQLite. Nothing the kernel owns is backend-specific.

## CI and pre-commit

Seven jobs in `tests.yml`: `lint`, `docs`, `floor` (resolves every declared
dependency at the bottom of its window and runs the suite there), `test` (the
Python x Django matrix), `coverage-badge`, `secrets`, and the `tests-passed`
gate that branch protection points at.

Releases are **main-triggered**: `make release-bump`, edit the changelog, open a
PR, and merging to `main` runs the release. There is no tag to push - the
workflow creates the tag after PyPI accepts the upload, which is also why
`make release-publish-finalize` exists for the case where it does not.

Pre-commit runs gitleaks, the standard hygiene hooks, ruff, ty, four convention
guards (no local filesystem paths, no internal plan-step labels, no mypy-style
type-ignore, no emoji or marker glyphs in any committed file) and
`check-changelog`, which refuses a changelog a merge or rebase has silently
rearranged.

## Releasing

```
make release-bump VERSION=X.Y.Z   # rewrites version.py, promotes the changelog
# edit CHANGELOG.md to fill in the new section, review the diff
# open a PR, get it reviewed, merge to main
```

The release job on `main` short-circuits to a no-op when a `vX.Y.Z` tag for the
version in source already exists on origin, so an ordinary merge costs nothing.

A PR from `release/X.Y.Z` (a suffix, `release/X.Y.Z-anything`, is allowed) runs
`make release-check-branch` in CI (the `release branch version` job): it fails until
`version.py` reads X.Y.Z, CHANGELOG.md has a `## [X.Y.Z]` section and `vX.Y.Z` is not yet
tagged, since a merge without the bump releases nothing.

That guard is why the tag list starts at `v0.0.0`, a version never published. A
repository with no tags reads its version as unreleased on the first push to
`main` and runs a real release attempt, so the scaffold sat at `0.0.0` with a
matching tag. `0.1.0` is the first version on PyPI.

Publishing goes through a PyPI Trusted Publisher that names this repo, the
workflow `release.yml` and the environment `pypi`. It lives on PyPI rather than
in a checkout, so renaming that workflow file or that environment breaks the
next release and nothing here fails first.

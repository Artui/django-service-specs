# django-service-specs

A service contract for Django. An operation is declared once (what it takes, who may run it,
how its arguments are validated, what it returns) and any transport dispatches it: an HTTP
view, an MCP tool, an agent tool, a management command, a background task.

Two positions shape the rest, and both can look like limitations:

- **Django is the base, and the only one.** No subpackage is Django-free. A principal is a
  Django user, a target is a model row, a transaction is Django's.
- **DRF is never a dependency**, here or in any environment the suite runs in. A project with
  no API framework must be able to use the package, and a suite that could import DRF would not
  notice the package reaching for it. The transports are packages of their own.

## Commands

- What CI checks, except the version matrix, the lowest declared versions and the scan of the
  history for secrets:
  `make lint format-check test docs-build messages-check && uv run pre-commit run --all-files`
- One test file: `uv run pytest tests/dispatch/test_dispatch.py --no-cov`. Without `--no-cov`
  it fails the 100% coverage gate, which counts the whole package.
- After adding, changing or removing a translated string: `make messages`, and commit the
  catalog. It needs GNU gettext.

Style, layering, comment length and the like are checks, in `pyproject.toml` and
`.pre-commit-config.yaml`; their messages say what to do.

## Where code goes

- A subpackage is named for a concern (`parameters/`, `dispatch/`), never for a kind of thing
  (`helpers/`, `core/`). The package root holds only what Django looks for there, the version
  and the settings.
- `types/` holds value types, and imports nothing else in the package. Importing a leaf runs its
  subpackage's `__init__`, which loads that whole subpackage, so what every subpackage imports
  has to sit where that loads nothing more. This is why `DispatchError` and `Affordance` are
  there, and not in `dispatch/` and `affordances/`.
- An exception lives with the concern it reports, which is not always where it is raised:
  `ActionUnavailable` is in `services/`. There is no `exceptions/`.
- To break an import ring, move the part that names the spec above the spec (`authorize` and
  `Grant` are in `dispatch/` for this), move the shared base into `types/`, or keep the
  recursive group in one file (`Parameters` with `Parameter`, `mutations/nested_writes.py`). A
  function-local import or a `TYPE_CHECKING` guard only hides the ring.
- An exported name is in its subpackage's `__all__` and in the root's. The pydantic adapter is
  the exception, because the root would then import pydantic for everyone. The filters adapter
  is exported, and imports django-filter only inside the function that needs it.

## Names

- No public name that Django, DRF or pydantic uses for something else: `NotPermitted`, not
  `PermissionDenied`; `PermissionCheck`, not `Permission`.
- Parameters are declared and arguments are supplied, so the refusal is `InvalidArguments`.
  `Output` declares what comes out; a result is a value.
- One name for each thing: a rename replaces it everywhere and leaves no alias.

## Decisions that look like mistakes

- **A `DispatchError` is not a `ServiceError`**, and must not become one. The first says
  dispatch refused before the operation ran, the second that the operation did. An agent works
  around a service's refusal while its run continues, so a denial declared as one becomes a
  result the model retries. An MCP server also tells a malformed argument from a broken
  business rule by this difference.
- **Dispatch runs the class-level check unless it is handed a `Grant`**, which covers one spec
  and one principal by identity and refuses to be pickled, so it cannot cross a queue. The
  object and scope checks still run, unless the grant says `target_checked` and the caller
  passes that `target`. Do not add a flag that skips a check.
- **A spec with no declared permissions is refused**, at registration and at dispatch: outside
  HTTP there is no view to inherit a policy from. `permissions=[Unrestricted()]` says that
  anyone may run it.
- **A deactivated principal is refused first, with or without a `Grant`.** `is_deactivated` is
  the one rule, and the transports call it too. Never fall back to an anonymous user, whom a
  permission check may let in.
- **The order of a dispatch is a security boundary**; the docstring of `dispatch` numbers it.
  The class-level check runs before the target is resolved, so a refused principal learns
  nothing about which rows exist. The target is resolved before validation, because an
  update's uniqueness check has to exclude the row itself. Affordances come after the
  object-level check, because their refusal describes the row's state.
- **`gettext_noop` in `types/utils.py` is not Django's**, which needs configured settings when
  the module is imported. Keep the name: `makemessages` looks for it.
- **The public string enums are `(str, Enum)`, not `StrEnum`**, which would change what `str()` of a
  member returns.

## Tests

- Check a test double (a serializer, a pydantic model, a task backend) against what the real
  library produces, or every test that uses it agrees with the bug.
- When several checks can refuse the same input, choose an input that only the check under test
  refuses, and assert its message. The shape check runs before the Validator, so a malformed
  argument never reaches the Validator that the test names.
- Coverage sees `if a and b` as one branch. Have a test that fails without each condition.

## Types

- `Any` only where the value can be anything (a principal, a caller's argument), and for the
  spec handed to a `PermissionCheck`, which `authorization/` cannot name without an import ring.

## Releasing

- A merge to `main` publishes only when the version in `version.py` has no tag yet. A release
  is a PR from `release/X.Y.Z` that includes `make release-bump VERSION=X.Y.Z`.
- If a release job fails, re-run it. It finishes what is missing, so never push the tag by hand.
- PyPI trusts the workflow file `release.yml` and the environment `pypi` by name. Renaming
  either breaks the next release, and no check here notices the environment's name.

from __future__ import annotations

import re
import sys
import tomllib
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any

import django
from annotated_types import MaxLen, MinLen
from django.conf import settings
from django.core.management import call_command

from django_service_specs import (
    DataclassPresenter,
    DataclassValidator,
    InvalidArguments,
    Parameter,
    Parameters,
    SelectorKind,
    SelectorSpec,
    ServiceSpec,
    Unrestricted,
    dispatch,
    present,
)


def _check_the_floors() -> None:
    """Exit unless every dependency is at its declared floor, where ``4.2`` means ``4.2.0``."""
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    above = []
    for entry in tomllib.loads(pyproject.read_text())["project"]["dependencies"]:
        found = re.match(r"([\w.-]+)(?:\[[^\]]*\])?>=([\d.]+)", entry)
        assert found, f"no floor to read in {entry!r}"
        name, floor = found.groups()
        installed = version(name)
        print(f"{name} {installed}, declared floor {floor}")
        if re.sub(r"(\.0)+$", "", installed) != re.sub(r"(\.0)+$", "", floor):
            above.append(name)
    if above:
        sys.exit(f"FAILED: not installed at the declared floor: {', '.join(above)}")


@dataclass
class _Rename:
    name: Annotated[str, MinLen(3), MaxLen(20)]


@dataclass
class _GroupOut:
    id: int
    name: str


def _run_specs() -> None:
    from django.contrib.auth.models import Group, User  # noqa: PLC0415 - needs the app registry

    call_command("migrate", verbosity=0)
    user = User.objects.create(username="floor")
    group = Group.objects.create(name="drafts")

    def rename(*, instance: Group, name: str) -> Group:
        instance.name = name
        instance.save(update_fields=["name"])
        return instance

    read = SelectorSpec(
        kind=SelectorKind.RETRIEVE,
        selector=lambda *, pk: Group.objects.filter(pk=pk),
        reads=Parameters.of(Parameter("pk", "integer", required=True)),
        permissions=[Unrestricted()],
        presenter=DataclassPresenter(_GroupOut),
    )
    write = ServiceSpec(
        service=rename,
        permissions=[Unrestricted()],
        validator=DataclassValidator(_Rename),
        instance_selector_spec=read.derive(permissions=None, presenter=None),
        presenter=DataclassPresenter(_GroupOut),
    )

    result = dispatch(write, principal=user, arguments={"pk": group.pk, "name": "editors"})
    written = present(write, result)
    assert written == {"id": group.pk, "name": "editors"}, written
    assert Group.objects.get(pk=group.pk).name == "editors"
    print("RAN a ServiceSpec:", written)

    # ``ed`` is refused by the ``MinLen`` alone.
    try:
        dispatch(write, principal=user, arguments={"pk": group.pk, "name": "ed"})
    except InvalidArguments as refusal:
        assert list(refusal.detail) == ["name"], refusal.detail
        print("REFUSED a short name:", refusal.detail)
    else:
        sys.exit("FAILED: a name under its MinLen was accepted")
    assert Group.objects.get(pk=group.pk).name == "editors"

    found: Any = present(read, dispatch(read, principal=user, arguments={"pk": group.pk}))
    assert found == {"id": group.pk, "name": "editors"}, found
    print("RAN a SelectorSpec:", found)


def main() -> None:
    _check_the_floors()
    settings.configure(
        SECRET_KEY="x",
        USE_TZ=True,
        INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth"],
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    )
    django.setup()
    _run_specs()
    assert "rest_framework" not in sys.modules, "the kernel imported DRF"


if __name__ == "__main__":
    main()

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from django.contrib.auth import get_user_model
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404

from django_service_specs import (
    ContextArguments,
    Parameter,
    Parameters,
    SelectorKind,
    SelectorSpec,
    Unrestricted,
)


# --8<-- [start:spec]
def scope(*, view: Any) -> dict[str, Any]:
    return {"group_pk": view.kwargs["group"]}


def members(*, group_pk: int) -> QuerySet[Any]:
    return get_user_model().objects.filter(groups=group_pk).order_by("pk")


MEMBERS = SelectorSpec(
    kind=SelectorKind.LIST, selector=members, kwargs=scope, permissions=[Unrestricted()]
)
# --8<-- [end:spec]


# --8<-- [start:copy]
def group_view(*, user: Any, arguments: Any) -> dict[str, Any]:
    group = get_object_or_404(user.groups, pk=arguments["group"])
    return {"view": SimpleNamespace(kwargs={"group": group.pk})}


MEMBERS_OF_A_GROUP = MEMBERS.derive(
    context_arguments=ContextArguments(
        parameters=Parameters.of(Parameter("group", "integer", required=True)),
        build=group_view,
    )
)
# --8<-- [end:copy]

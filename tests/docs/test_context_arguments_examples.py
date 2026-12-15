from __future__ import annotations

from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser, Group

from django_service_specs import InvalidArguments, dispatch, spec_caller_input_schema
from docs.examples.context_arguments import MEMBERS, MEMBERS_OF_A_GROUP
from tests.dispatch.utils import make_user

pytestmark = pytest.mark.django_db


def test_the_copy_takes_as_an_argument_what_the_route_s_spec_reads_off_its_view() -> None:
    ada, group = make_user("ada"), Group.objects.create(name="editors")
    ada.groups.add(group)
    view = SimpleNamespace(kwargs={"group": group.pk})
    routed = dispatch(MEMBERS, principal=ada, arguments={}, call_context={"view": view})
    called = dispatch(MEMBERS_OF_A_GROUP, principal=ada, arguments={"group": group.pk})
    assert list(routed.value) == list(called.value) == [ada]
    assert spec_caller_input_schema(MEMBERS_OF_A_GROUP)["required"] == ["group"]
    with pytest.raises(InvalidArguments) as refused:
        dispatch(MEMBERS_OF_A_GROUP, principal=ada, arguments={})
    assert refused.value.detail == {"group": ["This field is required."]}


def test_a_caller_cannot_tell_a_group_it_is_not_in_from_one_that_does_not_exist() -> None:
    group = Group.objects.create(name="editors")
    for caller in (make_user("bob"), AnonymousUser()):
        for pk in (group.pk, group.pk + 1):
            answer = dispatch(MEMBERS_OF_A_GROUP, principal=caller, arguments={"group": pk})
            assert (answer.kind, answer.value) == ("not_found", None)

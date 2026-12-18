from __future__ import annotations

from typing import Final

from django_service_specs.sources.source_case import SourceCase

SOURCE_CASES: Final[tuple[SourceCase, ...]] = (
    SourceCase(rule="P4", name="route-alone", route={"club": 3}, sent={}, arguments={"club": 3}),
    SourceCase(
        rule="P4",
        name="sent-repeats-the-route",
        route={"club": 3},
        sent={"club": 3},
        arguments={"club": 3},
    ),
    SourceCase(
        rule="P4",
        name="flat-repeat-agrees",
        route={"club": 3},
        sent={"club": "3"},
        arguments={"club": 3},
    ),
    SourceCase(
        rule="P4", name="sent-contradicts", route={"club": 3}, sent={"club": 4}, conflict=("club",)
    ),
    SourceCase(
        rule="P4",
        name="malformed-repeat",
        route={"club": 3},
        sent={"club": "three"},
        conflict=("club",),
    ),
    SourceCase(
        rule="P5",
        name="undeclared-capture",
        route={"club": 3, "team": 7},
        sent={"note": "hi"},
        arguments={"club": 3, "note": "hi"},
    ),
    SourceCase(
        rule="P3",
        name="server-outranks-caller",
        route={"club": 3},
        sent={"owner": 9},
        arguments={"club": 3},
    ),
)
"""The calls every HTTP mount answers alike, one
[`SourceCase`][django_service_specs.sources.source_case.SourceCase] each: a mount parametrizes
its own endpoint test over them, so each mount proves the same answers. The kernel's own tests
run them through
[`merge_sources`][django_service_specs.sources.merge_sources.merge_sources]."""

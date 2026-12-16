from __future__ import annotations

import dataclasses

import pytest

from django_service_specs.output.audience_projection import AudienceProjection
from django_service_specs.output.field_marking import FieldMarking
from django_service_specs.output.project_payload import project_payload
from django_service_specs.types.field_audience import FieldAudience
from django_service_specs.types.value_formatter import ValueFormatter

MONEY = ValueFormatter(str, produces="string")


def test_a_default_projection_is_empty() -> None:
    assert AudienceProjection().is_empty()


# ``is_empty`` is one ``or``-chain, so each term is held by its own case.
@pytest.mark.parametrize(
    "projection",
    [
        pytest.param(AudienceProjection(fields={"id": FieldMarking.handle()}), id="fields"),
        pytest.param(AudienceProjection(label="title"), id="label"),
        pytest.param(AudienceProjection(choice_labels={"status": {"a": "A"}}), id="choice-labels"),
        pytest.param(
            AudienceProjection(
                nested={"author": AudienceProjection(fields={"pk": FieldMarking.hidden()})}
            ),
            id="nested",
        ),
    ],
)
def test_each_term_alone_makes_it_non_empty(projection: AudienceProjection) -> None:
    assert not projection.is_empty()


def test_an_empty_child_leaves_it_empty() -> None:
    assert AudienceProjection(nested={"author": AudienceProjection()}).is_empty()


def test_audience_defaults_to_content() -> None:
    projection = AudienceProjection(fields={"id": FieldMarking.handle()})

    assert projection.audience("id") is FieldAudience.HANDLE
    assert projection.audience("title") is FieldAudience.CONTENT


class TestFormatter:
    def test_an_unmarked_field_has_none(self) -> None:
        """The first condition of the suppression: no marking, no formatter."""
        projection = AudienceProjection(fields={"amount": FieldMarking.formatted(MONEY)})

        assert projection.formatter("other") is None

    def test_a_marked_field_has_its_markings(self) -> None:
        projection = AudienceProjection(
            fields={"amount": FieldMarking.formatted(MONEY), "id": FieldMarking.handle()}
        )

        assert projection.formatter("amount") is MONEY
        assert projection.formatter("id") is None

    def test_a_handle_has_none_however_it_was_declared(self) -> None:
        """The second condition of the suppression: a handle is another tool's input."""
        projection = AudienceProjection(
            fields={"id": FieldMarking(FieldAudience.HANDLE, formatter=MONEY)}
        )

        assert projection.formatter("id") is None


def test_a_projection_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        AudienceProjection().label = "title"  # type: ignore[misc]


def opted() -> ValueFormatter:
    return ValueFormatter(str, "string", raw_on_request=True)


class TestRaw:
    def test_an_opted_in_formatter_goes_and_the_rest_of_its_marking_stays(self) -> None:
        projection = AudienceProjection(
            fields={"net": FieldMarking(FieldAudience.LABEL, "The net.", opted())},
            label="net",
            choice_labels={"net": {"a": "A"}},
        )

        assert projection.raw() == AudienceProjection(
            fields={"net": FieldMarking(FieldAudience.LABEL, "The net.")},
            label="net",
            choice_labels={"net": {"a": "A"}},
        )

    def test_a_nested_opted_in_formatter_goes(self) -> None:
        child = AudienceProjection(fields={"net": FieldMarking.formatted(opted())})
        projection = AudienceProjection(nested={"lines": child})

        assert child.formatter("net") is not None
        assert projection.raw().nested["lines"].formatter("net") is None

    def test_a_masking_formatter_that_did_not_opt_in_stays(self) -> None:
        from tests.output.raw_values import MASK, ROW, invoice_projection

        raw = invoice_projection().raw()

        assert raw.formatter("iban") is MASK
        assert raw.nested["total"].formatter("iban") is MASK
        assert project_payload(ROW, raw)["iban"] == "****5678"
        assert project_payload(ROW, raw)["payer"] == "****'n'}"

    def test_a_hidden_field_stays_absent(self) -> None:
        from tests.output.raw_values import ROW, invoice_projection

        payload = project_payload(ROW, invoice_projection().raw())

        assert payload.keys() == ROW.keys() - {"token", "vault"}
        assert "token" not in payload["total"]

    def test_a_handle_is_unchanged(self) -> None:
        from tests.output.raw_values import ROW, invoice_projection

        projection = invoice_projection()

        assert projection.raw().fields["ref"] is projection.fields["ref"]
        assert project_payload(ROW, projection.raw())["ref"] == ROW["ref"]

    def test_the_payload_is_each_modes_own(self) -> None:
        from tests.output.raw_values import FORMATTED_ROW, RAW_ROW, ROW, invoice_projection

        projection = invoice_projection()

        assert project_payload(ROW, projection) == FORMATTED_ROW
        assert project_payload(ROW, projection.raw()) == RAW_ROW

    def test_it_offers_no_more_once_raw(self) -> None:
        from tests.output.raw_values import invoice_projection

        raw = invoice_projection().raw()

        assert not raw.offers_raw_values()
        assert raw.raw() is raw

    def test_nothing_opted_in_changes_nothing(self) -> None:
        projection = AudienceProjection(
            fields={"amount": FieldMarking.formatted(MONEY), "id": FieldMarking.handle()},
            nested={"lines": AudienceProjection(fields={"at": FieldMarking.timestamp()})},
        )

        assert projection.raw() is projection


class TestOffersRawValues:
    def test_a_field_that_opted_in_is_offered(self) -> None:
        assert AudienceProjection(
            fields={"net": FieldMarking.formatted(opted())}
        ).offers_raw_values()

    def test_a_nested_field_that_opted_in_is_offered(self) -> None:
        child = AudienceProjection(fields={"net": FieldMarking.formatted(opted())})

        assert AudienceProjection(nested={"lines": child}).offers_raw_values()

    def test_a_formatter_that_did_not_opt_in_is_not(self) -> None:
        projection = AudienceProjection(fields={"amount": FieldMarking.formatted(MONEY)})

        assert not projection.offers_raw_values()

    @pytest.mark.parametrize("audience", [FieldAudience.HIDDEN, FieldAudience.HANDLE])
    def test_a_field_whose_formatter_never_shows_is_not(self, audience: FieldAudience) -> None:
        projection = AudienceProjection(fields={"net": FieldMarking(audience, formatter=opted())})

        assert not projection.offers_raw_values()

    def test_a_field_under_a_hidden_field_is_not(self) -> None:
        child = AudienceProjection(fields={"net": FieldMarking.formatted(opted())})
        projection = AudienceProjection(
            fields={"vault": FieldMarking.hidden()}, nested={"vault": child}
        )

        assert child.offers_raw_values()
        assert not projection.offers_raw_values()

    def test_a_field_under_a_formatter_that_did_not_opt_in_is_not(self) -> None:
        child = AudienceProjection(fields={"net": FieldMarking.formatted(opted())})
        projection = AudienceProjection(
            fields={"payer": FieldMarking.formatted(MONEY)}, nested={"payer": child}
        )

        assert child.offers_raw_values()
        assert not projection.offers_raw_values()

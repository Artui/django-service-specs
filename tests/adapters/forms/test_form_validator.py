from __future__ import annotations

import datetime as dt
import re
import tempfile
from collections.abc import Callable, Iterator, Mapping
from decimal import Decimal
from types import MappingProxyType
from typing import Any

import django
import pytest
from asgiref.sync import async_to_sync, sync_to_async
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.contrib.postgres.validators import ArrayMaxLengthValidator, ArrayMinLengthValidator
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.validators import MaxLengthValidator, MinLengthValidator
from django.db import models
from django.db.models import QuerySet
from django.http import QueryDict
from django.test import override_settings
from django.utils import translation
from django.utils.translation import gettext_lazy

from django_service_specs.adapters.forms import form_validator as form_validator_module
from django_service_specs.adapters.forms.form_validator import FormValidator
from django_service_specs.authorization.unrestricted import Unrestricted
from django_service_specs.dispatch.adispatch import adispatch
from django_service_specs.dispatch.bind_arguments import bind_arguments
from django_service_specs.dispatch.dispatch import dispatch
from django_service_specs.mutations.update_from_input import update_from_input
from django_service_specs.parameters.check_arguments import check_arguments
from django_service_specs.parameters.coerce_flat import coerce_flat
from django_service_specs.parameters.invalid_arguments import InvalidArguments
from django_service_specs.parameters.parameters import Parameter, Parameters
from django_service_specs.pool.null_progress import null_progress
from django_service_specs.pool.pool_seeds import PoolSeeds
from django_service_specs.schema.parameters_schema import parameters_schema
from django_service_specs.specs.selector_spec import SelectorSpec
from django_service_specs.specs.service_spec import ServiceSpec
from django_service_specs.types.json_schema_registry import JsonSchemaRegistry
from django_service_specs.types.selector_kind import SelectorKind
from django_service_specs.types.unset import UNSET
from django_service_specs.validation.validation_context import ValidationContext
from tests.adapter_app.models import Author, Book, Document, Edition
from tests.parameters.utils import coded
from tests.relations_app.models import Post, Timestamped
from tests.schema.utils import LooseIntegerField, Point

User = get_user_model()

CONTEXT = ValidationContext(principal=None)

REQUIRED = "This field is required."


class Everything(forms.Form):
    """One field of every kind the adapter maps, in an order no table sorts into."""

    flag = forms.BooleanField()
    maybe = forms.NullBooleanField()
    count = forms.IntegerField()
    ratio = forms.FloatField(required=False)
    price = forms.DecimalField()
    at = forms.DateTimeField()
    on = forms.DateField(required=False)
    starts = forms.TimeField(required=False)
    lasts = forms.DurationField(required=False)
    name = forms.CharField(help_text="What the order is called.")
    email = forms.EmailField(required=False)
    token = forms.UUIDField(required=False)
    colour = forms.ChoiceField(
        choices=[
            ("", "---------"),
            ("Warm", [("red", "Red"), ("amber", "Amber")]),
            ("blue", "Blue"),
        ]
    )
    size = forms.TypedChoiceField(choices=[(1, "Small"), (2, "Large")], coerce=int)
    tags = forms.MultipleChoiceField(choices=[("a", "A"), ("b", "B")], required=False)
    scores = forms.TypedMultipleChoiceField(
        choices=[(1, "One"), (2, "Two")], coerce=int, required=False
    )
    author = forms.ModelChoiceField(queryset=Author.objects.all())
    books = forms.ModelMultipleChoiceField(queryset=Book.objects.all(), required=False)


class Username(forms.ModelForm):
    class Meta:
        model = User
        fields = ["username"]


class BookForm(forms.ModelForm):
    class Meta:
        model = Book
        fields = ["author", "title", "price", "status"]


class _NoModel(forms.ModelForm):
    """A ModelForm Django accepts as a class and refuses only when one is built."""


_BEYOND_THE_COLUMN = 2**63
"""One past the largest key SQLite's integer column holds, and so past every backend's."""

_PAST_THE_COLUMN = [(f"Ensure this value is less than or equal to {2**63 - 1}.", "max_value")]
"""The refusal, with its code, of ``_BEYOND_THE_COLUMN`` for a value of an integer column."""


def _book() -> Book:
    return Book.objects.create(
        author=Author.objects.create(name="Ada"), title="Notes", price=Decimal("1.00")
    )


def _many_books() -> forms.ModelMultipleChoiceField:
    return forms.ModelMultipleChoiceField(queryset=Book.objects.all())


def _form(form_name: str, /, **fields: forms.Field) -> type[forms.Form]:
    return type(form_name, (forms.Form,), fields)


def _declared(form_class: type[forms.BaseForm]) -> list[tuple[Any, ...]]:
    return [
        (p.name, p.type, p.format, p.items, p.choices, p.required, p.nullable)
        for p in FormValidator(form_class).parameters()
    ]


def _refusal(
    form_class: type[forms.BaseForm], arguments: dict[str, Any], target: Any = None
) -> dict[Any, Any]:
    with pytest.raises(InvalidArguments) as caught:
        FormValidator(form_class).validate(arguments, ValidationContext(None, target))
    return caught.value.detail


class TestConstruction:
    @pytest.mark.parametrize(
        "given",
        [dict, Everything(), Username.Meta],
        ids=["another-class", "a-form-instance", "a-meta-class"],
    )
    def test_refuses_anything_but_a_form_class(self, given: Any) -> None:
        with pytest.raises(
            ImproperlyConfigured,
            match=re.escape(f"FormValidator takes a Django form class; got {given!r}."),
        ):
            FormValidator(given)

    def test_a_model_form_with_no_model_is_refused_where_it_is_declared(self) -> None:
        with pytest.raises(
            ImproperlyConfigured,
            match=re.escape("_NoModel: a ModelForm with no Meta.model cannot be bound;"),
        ):
            FormValidator(_NoModel)

    @pytest.mark.parametrize(
        ("field", "message"),
        [
            (
                forms.JSONField(),
                "Upload.field: a JSONField takes any JSON value, and a parameter declares "
                "one JSON type.",
            ),
            (
                forms.SplitDateTimeField(),
                "Upload.field: a SplitDateTimeField is cleaned from several widget values "
                "at once, which only an HTML form sends; declare a field per value.",
            ),
            (
                forms.ComboField(fields=[forms.CharField(), forms.EmailField()]),
                "Upload.field: a ComboField cleans one value through several fields, and "
                "has no JSON type of its own.",
            ),
            (
                forms.Field(),
                "Upload.field: a Field is not a field this adapter can declare. It declares "
                "BooleanField,",
            ),
        ],
    )
    def test_a_field_with_no_json_type_is_refused_at_construction(
        self, field: forms.Field, message: str
    ) -> None:
        with pytest.raises(ImproperlyConfigured, match=re.escape(message)):
            FormValidator(_form("Upload", field=field))

    def test_a_field_of_a_class_the_table_does_not_cover_is_refused(self) -> None:
        class Colour(forms.Field):
            """A field a project wrote, with no JSON type the adapter could know."""

        with pytest.raises(
            ImproperlyConfigured,
            match=re.escape("Palette.primary: a Colour is not a field this adapter can declare."),
        ):
            FormValidator(_form("Palette", primary=Colour()))


class TestParameters:
    def test_every_mapped_field_declares_its_json_type_in_declaration_order(self) -> None:
        assert _declared(Everything) == [
            ("flag", "boolean", None, None, None, True, False),
            ("maybe", "boolean", None, None, None, False, True),
            ("count", "integer", None, None, None, True, False),
            ("ratio", "number", None, None, None, False, True),
            ("price", "string", "decimal", None, None, True, False),
            ("at", "string", "date-time", None, None, True, False),
            ("on", "string", "date", None, None, False, True),
            ("starts", "string", None, None, None, False, True),
            ("lasts", "string", "duration", None, None, False, True),
            ("name", "string", None, None, None, True, False),
            ("email", "string", None, None, None, False, True),
            ("token", "string", None, None, None, False, True),
            ("colour", "string", None, None, ("red", "amber", "blue"), True, False),
            ("size", "integer", None, None, (1, 2), True, False),
            ("tags", "array", None, "string", ("a", "b"), False, True),
            ("scores", "array", None, "integer", (1, 2), False, True),
            ("author", "integer", None, None, None, True, False),
            ("books", "array", None, "integer", None, False, True),
        ]

    def test_no_parameter_declares_a_default_even_with_an_initial(self) -> None:
        form_class = _form("Greeting", text=forms.CharField(initial="Hello", required=False))
        (text,) = FormValidator(form_class).parameters()
        assert text.default is UNSET
        # And the form agrees: an absent optional field cleans to its empty value.
        assert FormValidator(form_class).validate({}, CONTEXT) == {"text": ""}

    def test_help_is_the_help_text_and_none_without_one(self) -> None:
        params = FormValidator(Everything).parameters()
        assert [(p.name, p.help) for p in params if p.help is not None] == [
            ("name", "What the order is called.")
        ]

    def test_help_is_read_on_each_call_in_the_active_language(self) -> None:
        form_class = _form("Lazy", text=forms.CharField(help_text=gettext_lazy(REQUIRED)))
        validator = FormValidator(form_class)
        with translation.override("de"):
            (text,) = validator.parameters()
        assert text.help == "Dieses Feld ist zwingend erforderlich."
        (text,) = validator.parameters()
        assert text.help == REQUIRED

    @pytest.mark.django_db
    def test_reading_a_declaration_never_queries(self, django_assert_num_queries: Any) -> None:
        with django_assert_num_queries(0):
            FormValidator(Everything).parameters()
            FormValidator(BookForm).parameters()

    def test_every_array_declares_its_items_as_a_type_name(self) -> None:
        # What coerce_flat reads an array's elements by.
        arrays = [p for p in FormValidator(Everything).parameters() if p.type == "array"]
        assert [(p.name, p.items) for p in arrays] == [
            ("tags", "string"),
            ("scores", "integer"),
            ("books", "integer"),
        ]

    def test_a_disabled_field_is_not_a_parameter_and_cleans_to_its_initial(self) -> None:
        form_class = _form(
            "Order",
            sku=forms.CharField(),
            channel=forms.CharField(disabled=True, initial="web"),
        )
        validator = FormValidator(form_class)
        assert [p.name for p in validator.parameters()] == ["sku"]
        assert validator.validate({"sku": "A-1", "channel": "phone"}, CONTEXT) == {
            "sku": "A-1",
            "channel": "web",
        }

    def test_a_field_added_in_init_is_not_described_and_the_closed_set_refuses_it(
        self,
    ) -> None:
        class Dynamic(forms.Form):
            name = forms.CharField()

            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self.fields["nickname"] = forms.CharField()

        params = FormValidator(Dynamic).parameters()
        assert [p.name for p in params] == ["name"]
        with pytest.raises(InvalidArguments) as refused:
            check_arguments(params, {"name": "Ada", "nickname": "A"})
        assert refused.value.detail == {"nickname": ["Unknown argument."]}


class _ArrayLikeField(forms.CharField):
    """``django.contrib.postgres.forms.SimpleArrayField``'s shape, which needs psycopg to import."""

    def __init__(
        self, *, max_length: int | None = None, min_length: int | None = None, **kwargs: Any
    ) -> None:
        super().__init__(**kwargs)
        if min_length is not None:
            self.min_length = min_length
            self.validators.append(ArrayMinLengthValidator(int(min_length)))
        if max_length is not None:
            self.max_length = max_length
            self.validators.append(ArrayMaxLengthValidator(int(max_length)))

    def to_python(self, value: Any) -> Any:
        return [item for item in super().to_python(value).split(",") if item]


def _node(form_class: type[forms.BaseForm], name: str) -> dict[str, Any]:
    """The schema node a transport advertises for one of the form's fields."""
    return parameters_schema(FormValidator(form_class).parameters())["properties"][name]


def _checked_then_validated(form_class: type[forms.BaseForm], arguments: dict[str, Any]) -> Any:
    """A transport's call: the shape check, then the form, refused by whichever answers."""
    validator = FormValidator(form_class)
    try:
        checked = check_arguments(validator.parameters(), arguments)
    except InvalidArguments as refused:
        return ("shape check", coded(refused.detail))
    try:
        return ("validated", validator.validate(checked, CONTEXT))
    except InvalidArguments as refused:
        return ("form", coded(refused.detail))


class TestLengths:
    """A ``CharField``'s lengths, advertised as JSON Schema's and enforced by the form alone."""

    def test_a_max_length_is_advertised_as_the_string_s_max_length(self) -> None:
        form_class = _form("Code", code=forms.CharField(max_length=32))
        assert _node(form_class, "code") == {"type": "string", "maxLength": 32}

    def test_a_required_field_s_min_length_is_advertised_as_its_min_length(self) -> None:
        form_class = _form("Code", code=forms.CharField(min_length=3))
        assert _node(form_class, "code") == {"type": "string", "minLength": 3}

    def test_both_are_advertised_together(self) -> None:
        form_class = _form("Code", code=forms.CharField(min_length=3, max_length=32))
        assert _node(form_class, "code") == {"type": "string", "minLength": 3, "maxLength": 32}

    def test_an_optional_field_s_min_length_is_not_advertised_since_the_form_takes_an_empty_string(
        self,
    ) -> None:
        # Django runs no validator on an empty value.
        form_class = _form("Code", code=forms.CharField(min_length=3, max_length=8, required=False))
        assert _node(form_class, "code") == {"type": ["string", "null"], "maxLength": 8}
        assert _checked_then_validated(form_class, {"code": ""}) == ("validated", {"code": ""})

    @pytest.mark.parametrize(
        ("field", "minimum"),
        [
            (forms.EmailField(max_length=40, min_length=6), 6),
            # Its minimum is left out.
            (forms.URLField(max_length=40, min_length=6), None),
            (forms.SlugField(max_length=40, min_length=6), 6),
            (forms.RegexField(r"^[a-z]+$", max_length=40, min_length=6), 6),
        ],
        ids=["email", "url", "slug", "regex"],
    )
    def test_every_char_field_subclass_carries_its_lengths(
        self, field: forms.Field, minimum: int | None
    ) -> None:
        node = _node(_form("Contact", value=field), "value")
        assert (node.get("minLength"), node.get("maxLength")) == (minimum, 40)

    def test_a_length_is_counted_after_the_form_strips_whitespace(self) -> None:
        # Which a schema cannot say: the padded value is past ``maxLength`` and taken.
        form_class = _form("Code", code=forms.CharField(max_length=4))
        assert _node(form_class, "code")["maxLength"] == 4
        assert _checked_then_validated(form_class, {"code": "  abcd  "}) == (
            "validated",
            {"code": "abcd"},
        )

    def test_an_item_count_is_not_a_string_s_length(self) -> None:
        # The double holds the claim: 16 characters in three items are taken.
        form_class = _form("Tags", tags=_ArrayLikeField(min_length=2, max_length=3))
        assert _node(form_class, "tags") == {"type": "string"}
        assert _checked_then_validated(form_class, {"tags": "aaaaa,bbbbb,cccc"}) == (
            "validated",
            {"tags": ["aaaaa", "bbbbb", "cccc"]},
        )
        assert _checked_then_validated(form_class, {"tags": "a,b,c,d"}) == (
            "form",
            {"tags": [("List contains 4 items, it should contain no more than 3.", "max_length")]},
        )

    def test_a_length_validator_a_project_appends_is_advertised(self) -> None:
        # The form enforces it as it enforces ``max_length``'s own.
        form_class = _form(
            "Code",
            code=forms.CharField(validators=[MinLengthValidator(2), MaxLengthValidator(10)]),
        )
        assert _node(form_class, "code") == {"type": "string", "minLength": 2, "maxLength": 10}
        assert _checked_then_validated(form_class, {"code": "x" * 11}) == (
            "form",
            {"code": [("Ensure this value has at most 10 characters (it has 11).", "max_length")]},
        )

    def test_the_tightest_of_several_lengths_is_advertised(self) -> None:
        # Every one is enforced, so the narrowest is the one that holds.
        form_class = _form(
            "Code",
            code=forms.CharField(
                min_length=2,
                max_length=20,
                validators=[MinLengthValidator(4), MaxLengthValidator(10)],
            ),
        )
        assert _node(form_class, "code") == {"type": "string", "minLength": 4, "maxLength": 10}

    @pytest.mark.parametrize(
        "limit",
        [lambda: 10, -1, True],
        ids=["a-callable", "negative", "a-bool"],
    )
    def test_a_limit_no_schema_can_state_is_not_advertised(self, limit: Any) -> None:
        form_class = _form(
            "Code",
            code=forms.CharField(validators=[MinLengthValidator(limit), MaxLengthValidator(limit)]),
        )
        assert _node(form_class, "code") == {"type": "string"}

    def test_whitespace_is_counted_where_the_field_keeps_it(self) -> None:
        form_class = _form("Code", code=forms.CharField(max_length=4, strip=False))
        assert _checked_then_validated(form_class, {"code": " abcd "}) == (
            "form",
            {"code": [("Ensure this value has at most 4 characters (it has 6).", "max_length")]},
        )

    # Django 5.x warns that its default scheme changes in 6.0.
    @pytest.mark.filterwarnings("ignore:The default scheme will be changed")
    def test_a_url_is_counted_with_the_scheme_the_field_adds(self) -> None:
        form_class = _form("Site", site=forms.URLField(max_length=20))
        assert _node(form_class, "site") == {"type": "string", "maxLength": 20}
        verdict, detail = _checked_then_validated(form_class, {"site": "abcdefghijklmnop.com"})
        ((message, code),) = detail["site"]
        assert (verdict, code) == ("form", "max_length")
        assert re.fullmatch(
            r"Ensure this value has at most 20 characters \(it has 2[78]\)\.", message
        )

    @pytest.mark.filterwarnings("ignore:The default scheme will be changed")
    def test_a_url_s_min_length_is_not_advertised_since_the_form_counts_the_scheme(self) -> None:
        form_class = _form("Site", site=forms.URLField(min_length=12, max_length=40))
        assert _node(form_class, "site") == {"type": "string", "maxLength": 40}
        # Five characters sent, at least twelve counted once the scheme is added.
        verdict, cleaned = _checked_then_validated(form_class, {"site": "ab.co"})
        assert verdict == "validated"
        assert cleaned["site"].endswith("://ab.co")

    def test_a_limit_of_zero_is_advertised(self) -> None:
        form_class = _form(
            "Code",
            code=forms.CharField(validators=[MinLengthValidator(0), MaxLengthValidator(0)]),
        )
        assert _node(form_class, "code") == {"type": "string", "minLength": 0, "maxLength": 0}

    def test_a_length_validator_on_a_field_that_is_no_string_is_not_advertised(self) -> None:
        form_class = _form("Count", count=forms.IntegerField(validators=[MaxLengthValidator(3)]))
        assert _node(form_class, "count") == {"type": "integer"}

    def test_a_field_with_no_length_carries_no_extra(self) -> None:
        (code,) = FormValidator(_form("Code", code=forms.CharField())).parameters()
        assert code.json_schema_extra is None
        assert code == Parameter("code", "string", required=True)

    def test_a_length_is_carried_as_the_int_django_enforces(self) -> None:
        # Django keeps ``max_length`` as given and validates against ``int()`` of it.
        form_class = _form("Code", code=forms.CharField(max_length="32", min_length="3"))
        assert _node(form_class, "code") == {"type": "string", "minLength": 3, "maxLength": 32}

    def test_a_model_form_carries_its_column_s_max_length(self) -> None:
        # Django puts the column's ``max_length`` on the form field it builds.
        assert (
            _node(Username, "username")["maxLength"] == User._meta.get_field("username").max_length
        )

    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            pytest.param(
                forms.CharField(max_length=3),
                [("Ensure this value has at most 3 characters (it has 4).", "max_length")],
                id="django-s-words",
            ),
            pytest.param(
                forms.CharField(max_length=3, error_messages={"max_length": "Too long."}),
                [("Too long.", "max_length")],
                id="the-form-s-own-words",
            ),
        ],
    )
    def test_an_over_long_value_is_refused_by_the_form_in_its_own_words(
        self, field: forms.Field, expected: list[tuple[str, str]]
    ) -> None:
        # Advertised, not enforced by the shape check: the form answers, beside its other refusals.
        form_class = _form("Code", code=field, email=forms.EmailField())
        assert _checked_then_validated(form_class, {"code": "long", "email": "no"}) == (
            "form",
            {"code": expected, "email": [("Enter a valid email address.", "invalid")]},
        )


class TestANumberSBoundsStayTheForms:
    """An ``IntegerField``'s and a ``FloatField``'s bounds are not declared."""

    def test_no_bound_is_declared(self) -> None:
        form_class = _form(
            "Measure",
            count=forms.IntegerField(min_value=0, max_value=9),
            ratio=forms.FloatField(min_value=0.5, max_value=1.5),
        )
        assert [(p.minimum, p.maximum) for p in FormValidator(form_class).parameters()] == [
            (None, None),
            (None, None),
        ]

    def test_a_bound_is_refused_in_the_field_s_own_error_message(self) -> None:
        form_class = _form(
            "Count",
            count=forms.IntegerField(min_value=0, error_messages={"min_value": "Not below zero."}),
        )
        assert _checked_then_validated(form_class, {"count": -5}) == (
            "form",
            {"count": [("Not below zero.", "min_value")]},
        )

    def test_a_bound_is_refused_beside_the_form_s_other_refusals(self) -> None:
        form_class = _form("Count", count=forms.IntegerField(min_value=0), email=forms.EmailField())
        assert _checked_then_validated(form_class, {"count": -5, "email": "no"}) == (
            "form",
            {
                "count": [("Ensure this value is greater than or equal to 0.", "min_value")],
                "email": [("Enter a valid email address.", "invalid")],
            },
        )


class _BlankWrapped:
    """Django 5's ``BlankChoiceIterator`` in shape, which 4.2 lacks, so every version runs it."""

    def __init__(self, choices: Any, blank_choice: list[tuple[str, str]]) -> None:
        self.choices = choices
        self.blank_choice = blank_choice

    def __iter__(self) -> Iterator[tuple[Any, Any]]:
        yield from self.blank_choice
        yield from self.choices


class TestAModelFieldSChoices:
    def test_a_model_field_s_choices_with_no_default_are_declared(self) -> None:
        # Django 5 wraps them with the blank choice; 4.2 hands a list with it first.
        field = models.CharField(max_length=1, choices=[("r", "Red")]).formfield()
        form_class = _form("Colour", col=field)
        assert _declared(form_class) == [("col", "string", None, None, ("r",), True, False)]

    @pytest.mark.skipif(django.VERSION < (5, 0), reason="callable choices are Django 5's")
    def test_a_model_field_s_callable_choices_are_not_declared(self) -> None:
        field = models.CharField(max_length=1, choices=lambda: [("r", "Red")]).formfield()
        assert _declared(_form("Colour", col=field))[0][4] is None

    def test_wrapped_static_choices_are_read_through_the_blank_one(self) -> None:
        # A field's setter would normalise the stand-in to a list, so it is read directly.
        wrapped = _BlankWrapped(_BlankWrapped([("r", "Red")], []), [("", "---------")])
        assert form_validator_module._static(wrapped) == [("r", "Red")]
        callable_choices = _BlankWrapped(iter(()), [("", "---------")])
        assert form_validator_module._static(callable_choices) is callable_choices.choices

    @pytest.mark.skipif(django.VERSION < (5, 0), reason="BlankChoiceIterator is Django 5's")
    def test_the_stand_in_has_the_real_iterator_s_shape(self) -> None:
        field = models.CharField(max_length=1, choices=[("r", "Red")]).formfield()
        real = field.choices
        assert type(real).__name__ == "BlankChoiceIterator"
        assert isinstance(real.choices, list) and hasattr(real, "blank_choice")


class TestChoices:
    def test_a_plain_choice_field_declares_its_choices_as_the_strings_it_compares(
        self,
    ) -> None:
        form_class = _form("Rating", stars=forms.ChoiceField(choices=[(1, "One"), (2, "Two")]))
        assert _declared(form_class) == [("stars", "string", None, None, ("1", "2"), True, False)]
        # The form cleans with ``str``: the string is what it takes and returns.
        assert FormValidator(form_class).validate({"stars": "2"}, CONTEXT) == {"stars": "2"}

    @pytest.mark.parametrize(
        ("field", "declared"),
        [
            # Django 5.0 and later normalise every group to a list.
            pytest.param(
                forms.ChoiceField(choices=(("Warm", (("red", "Red"), ("amber", "Amber"))),)),
                ("string", None, None, ("red", "amber"), True, False),
                id="an-option-group-given-as-a-tuple-is-flattened",
            ),
            pytest.param(
                forms.TypedChoiceField(choices=[(None, "Unknown"), (1, "Low")], coerce=int),
                ("integer", None, None, (1,), True, False),
                id="none-is-dropped-as-the-empty-choice",
            ),
            pytest.param(
                forms.TypedChoiceField(choices=[("", "---------")]),
                ("string", None, None, (), True, False),
                id="only-the-empty-choice-takes-a-string",
            ),
        ],
    )
    def test_a_choice_field_s_choices_are_read_as_the_form_reads_them(
        self, field: forms.Field, declared: tuple[Any, ...]
    ) -> None:
        assert _declared(_form("Pick", value=field)) == [("value", *declared)]

    @pytest.mark.parametrize(
        ("choices", "json_type"),
        [
            ([(True, "Yes"), (False, "No")], "boolean"),
            ([(1, "One"), (2, "Two")], "integer"),
            ([(0.5, "Half"), (1.5, "More")], "number"),
            ([("s", "Small"), ("l", "Large")], "string"),
        ],
    )
    def test_a_typed_choice_fields_values_decide_its_json_type(
        self, choices: list[tuple[Any, str]], json_type: str
    ) -> None:
        form_class = _form("Pick", value=forms.TypedChoiceField(choices=choices))
        (value,) = FormValidator(form_class).parameters()
        assert (value.type, value.choices) == (json_type, tuple(v for v, _ in choices))

    @pytest.mark.parametrize(
        "choices",
        [
            [(1, "One"), ("two", "Two")],
            [(Decimal("1.5"), "One and a half")],
        ],
    )
    def test_typed_choices_sharing_no_json_type_are_refused(
        self, choices: list[tuple[Any, str]]
    ) -> None:
        values = [v for v, _ in choices]
        with pytest.raises(
            ImproperlyConfigured,
            match=re.escape(
                f"Pick.value: a TypedChoiceField whose values {values!r} share no JSON type "
                "cannot be declared;"
            ),
        ):
            FormValidator(_form("Pick", value=forms.TypedChoiceField(choices=choices)))

    @pytest.mark.parametrize("field_class", [forms.ChoiceField, forms.TypedChoiceField])
    def test_a_callable_choice_set_is_not_read(self, field_class: type[forms.Field]) -> None:
        calls: list[int] = []

        def colours() -> list[tuple[str, str]]:
            calls.append(1)
            return [("red", "Red")]

        form_class = _form("Paint", colour=field_class(choices=colours))
        validator = FormValidator(form_class)
        assert _declared(form_class) == [("colour", "string", None, None, None, True, False)]
        assert calls == []
        # The form still checks the choice, reading the set when it is built.
        assert validator.validate({"colour": "red"}, CONTEXT) == {"colour": "red"}
        assert _refusal(form_class, {"colour": "blue"}) == {
            "colour": ["Select a valid choice. blue is not one of the available choices."]
        }


class TestModelChoices:
    @pytest.mark.parametrize(
        ("queryset", "to_field_name", "json_type", "fmt"),
        [
            (Book.objects.all(), None, "integer", None),
            (Book.objects.all(), "title", "string", None),
            (Book.objects.all(), "price", "string", "decimal"),
            (Book.objects.all(), "published_on", "string", "date"),
            (Timestamped.objects.all(), "created_at", "string", "date-time"),
            (Post.objects.all(), "body", "string", None),
            # A foreign key is matched on what it holds: the related row's key.
            (Book.objects.all(), "author", "integer", None),
        ],
    )
    def test_the_type_is_that_of_the_model_field_rows_are_matched_on(
        self, queryset: Any, to_field_name: str | None, json_type: str, fmt: str | None
    ) -> None:
        field = forms.ModelChoiceField(queryset=queryset, to_field_name=to_field_name)
        assert _declared(_form("Pick", row=field)) == [
            ("row", json_type, fmt, None, None, True, False)
        ]

    @pytest.mark.parametrize(
        ("to_field_name", "json_type", "fmt"),
        [
            (None, "integer", None),
            ("price", "string", "decimal"),
            # A date takes no format on an array, so a list of them stays an array of strings.
            ("published_on", "string", None),
        ],
    )
    def test_a_list_of_keys_declares_each_element_a_decimal_as_one_key_does(
        self, to_field_name: str | None, json_type: str, fmt: str | None
    ) -> None:
        field = forms.ModelMultipleChoiceField(
            queryset=Book.objects.all(), to_field_name=to_field_name
        )
        (rows,) = FormValidator(_form("Pick", rows=field)).parameters()
        assert (rows.type, rows.items, rows.format) == ("array", json_type, fmt)

    @pytest.mark.django_db
    def test_a_list_of_decimal_keys_is_matched_on_the_column_s_own_spelling(self) -> None:
        # The shape check reads each element as a decimal, a JSON number included.
        author = Author.objects.create(name="Ursula")
        book = Book.objects.create(author=author, title="Lathe", price=Decimal("12.50"))
        field = forms.ModelMultipleChoiceField(queryset=Book.objects.all(), to_field_name="price")
        validator = FormValidator(_form("Pick", rows=field))
        arguments = check_arguments(validator.parameters(), {"rows": ["12.50"]})
        assert list(validator.validate(arguments, CONTEXT)["rows"]) == [book]
        arguments = check_arguments(validator.parameters(), {"rows": [12.5]})
        assert coded(_refusal(validator.form_class, arguments)) == {
            "rows": [
                (
                    "Select a valid choice. 12.5 is not one of the available choices.",
                    "invalid_choice",
                )
            ]
        }

    @pytest.mark.django_db
    @pytest.mark.parametrize("key", [_BEYOND_THE_COLUMN, -_BEYOND_THE_COLUMN - 1])
    def test_a_list_naming_a_key_past_the_column_s_range_is_no_choice(self, key: int) -> None:
        # Django's ``ModelMultipleChoiceField`` matches the list with an ``__in`` lookup.
        validator = FormValidator(_form("Pick", rows=_many_books(), title=forms.CharField()))
        arguments = check_arguments(validator.parameters(), {"rows": [key], "title": "Lathe"})
        assert coded(_refusal(validator.form_class, {**arguments, "title": ""})) == {
            "title": [("This field is required.", "required")],
            "rows": [
                (
                    f"Select a valid choice. {key} is not one of the available choices.",
                    "invalid_choice",
                )
            ],
        }

    @pytest.mark.django_db
    def test_django_s_own_list_field_hands_such_a_key_to_the_driver(self) -> None:
        # Why the adapter answers first: the field alone raises.
        with pytest.raises(OverflowError):
            _many_books().clean([_BEYOND_THE_COLUMN])

    @pytest.mark.django_db
    @pytest.mark.parametrize("key", [_BEYOND_THE_COLUMN, -_BEYOND_THE_COLUMN - 1])
    def test_a_key_past_the_column_s_range_is_no_choice(self, key: int) -> None:
        # Django 5.0 answers an exact lookup past the range with no rows.
        field = forms.ModelChoiceField(queryset=Book.objects.all())
        validator = FormValidator(_form("Pick", row=field))
        arguments = check_arguments(validator.parameters(), {"row": key})
        assert coded(_refusal(validator.form_class, arguments)) == {
            "row": [
                (
                    "Select a valid choice. That choice is not one of the available choices.",
                    "invalid_choice",
                )
            ]
        }

    @pytest.mark.django_db
    def test_the_keys_at_either_end_of_the_column_s_range_are_matched(self) -> None:
        author = Author.objects.create(name="Ursula")
        ends = [
            Book.objects.create(pk=key, author=author, title="End", price=Decimal("1.00"))
            for key in (-_BEYOND_THE_COLUMN, _BEYOND_THE_COLUMN - 1)
        ]
        validator = FormValidator(
            _form(
                "Pick", rows=_many_books(), row=forms.ModelChoiceField(queryset=Book.objects.all())
            )
        )
        cleaned = validator.validate(
            {"rows": [book.pk for book in ends], "row": ends[1].pk}, CONTEXT
        )
        assert (sorted(book.pk for book in cleaned["rows"]), cleaned["row"]) == (
            [book.pk for book in ends],
            ends[1],
        )

    @pytest.mark.django_db
    def test_a_key_past_an_integer_range_on_a_text_column_is_matched(self) -> None:
        # Only an integer column has a range: a title is matched as the text the integer spells.
        author = Author.objects.create(name="Ursula")
        book = Book.objects.create(
            author=author, title=str(_BEYOND_THE_COLUMN), price=Decimal("1.00")
        )
        field = forms.ModelMultipleChoiceField(queryset=Book.objects.all(), to_field_name="title")
        validator = FormValidator(_form("Pick", rows=field))
        assert list(validator.validate({"rows": [_BEYOND_THE_COLUMN]}, CONTEXT)["rows"]) == [book]

    @pytest.mark.django_db
    @pytest.mark.usefixtures("unstated_ranges")
    @pytest.mark.parametrize("many", [False, True], ids=["one", "a-list"])
    def test_a_key_spelled_as_digits_past_the_column_s_range_is_no_choice(self, many: bool) -> None:
        # A caller handing ``validate`` the string.
        key = str(_BEYOND_THE_COLUMN)
        if many:
            form_class = _form("Pick", rows=_many_books())
            arguments: dict[str, Any] = {"rows": [key]}
            message = f"Select a valid choice. {key} is not one of the available choices."
        else:
            form_class = _form("Pick", rows=forms.ModelChoiceField(queryset=Book.objects.all()))
            arguments = {"rows": key}
            message = "Select a valid choice. That choice is not one of the available choices."
        assert coded(_refusal(form_class, arguments)) == {"rows": [(message, "invalid_choice")]}

    @pytest.mark.django_db
    @pytest.mark.usefixtures("unstated_ranges")
    def test_a_key_that_spells_no_number_is_the_field_s(self) -> None:
        # The column's lookup refuses ``"abc"`` with a ValueError.
        form_class = _form("Pick", rows=_many_books())
        assert coded(_refusal(form_class, {"rows": ["abc"]})) == {
            "rows": [("\u201cabc\u201d is not a valid value.", "invalid_pk_value")]
        }

    @pytest.mark.django_db
    @pytest.mark.usefixtures("unstated_ranges")
    def test_an_optional_key_sent_as_null_is_the_field_s(self) -> None:
        # ``None`` names no number, so no range is compared with it.
        field = forms.ModelChoiceField(queryset=Book.objects.all(), required=False)
        assert FormValidator(_form("Pick", row=field)).validate({"row": None}, CONTEXT) == {
            "row": None
        }

    @pytest.mark.django_db
    def test_a_key_sent_as_a_string_is_left_to_the_field(self) -> None:
        # Dispatch's shape check hands an integer key on as an ``int``.
        author = Author.objects.create(name="Ursula")
        book = Book.objects.create(author=author, title="Lathe", price=Decimal("1.00"))
        validator = FormValidator(_form("Pick", rows=_many_books()))
        assert list(validator.validate({"rows": [str(book.pk)]}, CONTEXT)["rows"]) == [book]

    def test_a_list_of_rows_declares_no_length_and_the_setting_bounds_it(self) -> None:
        field = forms.ModelMultipleChoiceField(queryset=Book.objects.all())
        (rows,) = FormValidator(_form("Pick", rows=field)).parameters()
        assert (rows.min_length, rows.max_length) == (None, None)
        with (
            override_settings(SERVICE_SPECS_MAX_ARRAY_LENGTH=2),
            pytest.raises(InvalidArguments) as caught,
        ):
            check_arguments(Parameters.of(rows), {"rows": [1, 2, 3]})
        assert coded(caught.value.detail) == {
            "rows": [("Ensure this field has no more than 2 elements.", "max_length")]
        }

    @pytest.mark.parametrize(
        ("field", "message"),
        [
            pytest.param(
                forms.ModelChoiceField(queryset=Post.objects.all(), to_field_name="published"),
                "Pick.post: matches rows on relations_app.Post.published, a BooleanField, "
                "which has no JSON type this adapter can declare.",
                id="a-key-with-no-json-type",
            ),
            pytest.param(
                forms.ModelMultipleChoiceField(queryset=None),
                "Pick.post: a ModelMultipleChoiceField with no queryset has no model to "
                "read its key from;",
                id="no-queryset",
            ),
        ],
    )
    def test_a_model_choice_field_with_no_key_to_declare_is_refused(
        self, field: forms.Field, message: str
    ) -> None:
        with pytest.raises(ImproperlyConfigured, match=re.escape(message)):
            FormValidator(_form("Pick", post=field))


class TestPresence:
    def test_a_required_boolean_field_refuses_absent_and_false_alike(self) -> None:
        form_class = _form("Terms", accepted=forms.BooleanField())
        (accepted,) = FormValidator(form_class).parameters()
        assert (accepted.required, accepted.nullable) == (True, False)
        assert _refusal(form_class, {}) == {"accepted": [REQUIRED]}
        assert _refusal(form_class, {"accepted": False}) == {"accepted": [REQUIRED]}
        # And the shape check, reading the declaration, refuses the absent one first.
        with pytest.raises(InvalidArguments) as refused:
            check_arguments(FormValidator(form_class).parameters(), {})
        assert refused.value.detail == {"accepted": [REQUIRED]}

    def test_an_optional_boolean_field_cleans_absent_and_null_to_false(self) -> None:
        validator = FormValidator(_form("News", subscribe=forms.BooleanField(required=False)))
        assert validator.validate({}, CONTEXT) == {"subscribe": False}
        assert validator.validate({"subscribe": None}, CONTEXT) == {"subscribe": False}

    def test_a_null_boolean_field_is_never_required_whatever_it_says(self) -> None:
        form_class = _form("Survey", answer=forms.NullBooleanField(required=True))
        assert _declared(form_class) == [("answer", "boolean", None, None, None, False, True)]
        validator = FormValidator(form_class)
        assert validator.validate({}, CONTEXT) == {"answer": None}
        assert validator.validate({"answer": None}, CONTEXT) == {"answer": None}
        assert validator.validate({"answer": False}, CONTEXT) == {"answer": False}

    @pytest.mark.parametrize(
        ("make", "empty"),
        [
            (forms.CharField, ""),
            (forms.IntegerField, None),
            (forms.DateTimeField, None),
            (lambda **kw: forms.ChoiceField(choices=[("a", "A")], **kw), ""),
            (lambda **kw: forms.MultipleChoiceField(choices=[("a", "A")], **kw), []),
            (lambda **kw: forms.ModelChoiceField(queryset=Author.objects.all(), **kw), None),
            (forms.BooleanField, False),
        ],
    )
    def test_the_shape_check_and_the_form_agree_on_null(
        self, make: Callable[..., forms.Field], empty: Any
    ) -> None:
        required = FormValidator(_form("Strict", value=make()))
        with pytest.raises(InvalidArguments) as refused:
            check_arguments(required.parameters(), {"value": None})
        assert refused.value.detail == {"value": ["This field cannot be null."]}
        assert _refusal(required.form_class, {"value": None}) == {"value": [REQUIRED]}

        optional = FormValidator(_form("Lenient", value=make(required=False)))
        assert check_arguments(optional.parameters(), {"value": None}) == {"value": None}
        assert optional.validate({"value": None}, CONTEXT) == {"value": empty}

    def test_the_empty_choice_is_sent_as_null_not_as_an_empty_string(self) -> None:
        form_class = _form(
            "Paint", colour=forms.ChoiceField(choices=[("red", "Red")], required=False)
        )
        params = FormValidator(form_class).parameters()
        with pytest.raises(InvalidArguments) as refused:
            check_arguments(params, {"colour": ""})
        assert refused.value.detail == {
            "colour": ["Select a valid choice.  is not one of the available choices."]
        }
        assert check_arguments(params, {"colour": None}) == {"colour": None}
        assert FormValidator(form_class).validate({"colour": None}, CONTEXT) == {"colour": ""}


@pytest.mark.django_db
class TestValidate:
    def _arguments(self, author: Author, **overrides: Any) -> dict[str, Any]:
        """Arguments for ``Everything`` as a JSON wire would carry them."""
        return {
            "flag": True,
            "count": 3,
            "price": 12.5,
            "at": "2024-06-01T12:00:00+02:00",
            "name": "Order",
            "colour": "amber",
            "size": 2,
            "tags": ["a", "b"],
            "scores": [2],
            "author": author.pk,
            **overrides,
        }

    def test_json_typed_values_validate_to_what_the_form_cleans(self) -> None:
        author = Author.objects.create(name="Ada")
        book = Book.objects.create(author=author, title="Notes", price=Decimal("1.00"))
        arguments = self._arguments(author, books=[book.pk], ratio=1)
        # Exactly what the kernel's own check lets through, so nothing is lost there.
        assert check_arguments(FormValidator(Everything).parameters(), arguments) == arguments
        cleaned = FormValidator(Everything).validate(arguments, CONTEXT)
        assert {k: v for k, v in cleaned.items() if k != "books"} == {
            "flag": True,
            "maybe": None,
            "count": 3,
            "ratio": 1.0,
            "price": Decimal("12.5"),
            "at": dt.datetime(2024, 6, 1, 10, 0, tzinfo=dt.timezone.utc),
            "on": None,
            "starts": None,
            "lasts": None,
            "name": "Order",
            "email": "",
            "token": None,
            "colour": "amber",
            "size": 2,
            "tags": ["a", "b"],
            "scores": [2],
            "author": author,
        }
        assert isinstance(cleaned["books"], QuerySet)
        assert list(cleaned["books"]) == [book]

    @pytest.mark.parametrize(
        ("spelled", "expected"),
        [("PT1H30M", dt.timedelta(hours=1, minutes=30)), ("-P1DT2H", -dt.timedelta(hours=26))],
    )
    def test_an_iso_duration_passes_the_shape_check_and_cleans_to_a_timedelta(
        self, spelled: str, expected: dt.timedelta
    ) -> None:
        author = Author.objects.create(name="Ada")
        arguments = self._arguments(author, lasts=spelled)
        assert check_arguments(FormValidator(Everything).parameters(), arguments) == arguments
        assert FormValidator(Everything).validate(arguments, CONTEXT)["lasts"] == expected

    @pytest.mark.skipif(django.VERSION >= (6, 1), reason="Django 6.1 parses ISO weeks")
    def test_a_form_duration_field_refuses_iso_weeks_the_shape_check_passes(self) -> None:
        author = Author.objects.create(name="Ada")
        arguments = self._arguments(author, lasts="P1W")
        assert check_arguments(FormValidator(Everything).parameters(), arguments) == arguments
        assert _refusal(Everything, arguments) == {"lasts": ["Enter a valid duration."]}

    @pytest.mark.skipif(django.VERSION < (6, 1), reason="Django 6.1 parses ISO weeks")
    def test_a_form_duration_field_reads_iso_weeks_from_django_6_1(self) -> None:
        author = Author.objects.create(name="Ada")
        arguments = self._arguments(author, lasts="P1W")
        assert check_arguments(FormValidator(Everything).parameters(), arguments) == arguments
        cleaned = FormValidator(Everything).validate(arguments, CONTEXT)
        assert cleaned["lasts"] == dt.timedelta(days=7)

    def test_a_form_duration_field_refuses_iso_years_the_shape_check_passes(self) -> None:
        author = Author.objects.create(name="Ada")
        arguments = self._arguments(author, lasts="P1Y")
        assert check_arguments(FormValidator(Everything).parameters(), arguments) == arguments
        assert _refusal(Everything, arguments) == {"lasts": ["Enter a valid duration."]}

    def test_flat_strings_reach_the_form_through_coerce_flat_and_the_shape_check(self) -> None:
        author = Author.objects.create(name="Ada")
        params = FormValidator(Everything).parameters()
        raw = {
            "flag": "true",
            "count": "3",
            "price": "12.50",
            "at": "2024-06-01T12:00:00+00:00",
            "name": "Order",
            "colour": "red",
            "size": "1",
            "tags": "a",
            "author": str(author.pk),
        }
        checked = check_arguments(params, coerce_flat(params, raw))
        cleaned = FormValidator(Everything).validate(checked, CONTEXT)
        assert (cleaned["flag"], cleaned["count"], cleaned["size"], cleaned["tags"]) == (
            True,
            3,
            1,
            ["a"],
        )
        assert cleaned["author"] == author

    def test_a_refusal_carries_the_forms_own_messages_by_field(self) -> None:
        form_class = _form("Contact", code=forms.CharField(max_length=3), email=forms.EmailField())
        arguments = {"code": "ABCD", "email": "not-an-address"}
        # Nothing the declaration can see is wrong, so each message is the form's.
        assert check_arguments(FormValidator(form_class).parameters(), arguments) == arguments
        assert _refusal(form_class, arguments) == {
            "code": ["Ensure this value has at most 3 characters (it has 4)."],
            "email": ["Enter a valid email address."],
        }

    def test_a_form_wide_error_is_moved_to_non_field_errors(self) -> None:
        class Window(forms.Form):
            opens = forms.IntegerField()
            closes = forms.IntegerField()

            def clean(self) -> dict[str, Any]:
                cleaned = super().clean() or {}
                if cleaned["closes"] <= cleaned["opens"]:
                    raise forms.ValidationError("A window closes after it opens.")
                return cleaned

        detail = _refusal(Window, {"opens": 9, "closes": 5})
        assert detail == {"non_field_errors": ["A window closes after it opens."]}
        assert "__all__" not in detail

    def test_every_leaf_is_a_list_of_str(self) -> None:
        detail = _refusal(_form("Pair", a=forms.IntegerField(max_value=1)), {"a": 2})
        assert detail == {"a": ["Ensure this value is less than or equal to 1."]}
        # A ``str`` each, never a lazy translation or Django's error object.
        assert all(isinstance(m, str) for messages in detail.values() for m in messages)
        assert coded(detail) == {
            "a": [("Ensure this value is less than or equal to 1.", "max_value")]
        }

    def test_the_form_is_built_from_the_arguments_alone(self) -> None:
        class ForUser(forms.Form):
            name = forms.CharField()

            def __init__(self, *args: Any, user: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)

        with pytest.raises(TypeError, match="user"):
            FormValidator(ForUser).validate({"name": "Ada"}, ValidationContext(principal=object()))

    def test_an_argument_no_field_declares_is_ignored_by_the_form(self) -> None:
        validator = FormValidator(_form("Named", name=forms.CharField()))
        assert validator.validate({"name": "Ada", "colour": "red"}, CONTEXT) == {"name": "Ada"}


class TestTheWireFormIsNotLocalized:
    """An argument is in its wire form, and a localized field must not read it as the locale's."""

    @pytest.fixture
    def german(self, settings: Any) -> Any:
        # A locale whose thousands separator is a dot, with separators read.
        settings.USE_THOUSAND_SEPARATOR = True
        with translation.override("de"):
            yield

    def test_a_decimal_with_three_places_is_not_read_as_thousands(self, german: Any) -> None:
        # Bound as the string, the field read "1.500" as fifteen hundred.
        form_class = _form("Priced", price=forms.DecimalField(localize=True, decimal_places=3))
        cleaned = FormValidator(form_class).validate({"price": "1.500"}, CONTEXT)
        assert cleaned == {"price": Decimal("1.500")}

    @pytest.mark.parametrize(
        ("field", "value", "cleaned"),
        [
            (forms.IntegerField(localize=True), 1500, 1500),
            (forms.IntegerField(localize=True), "1500", 1500),
            (forms.FloatField(localize=True), 1500.5, 1500.5),
            (forms.DecimalField(localize=True), Decimal("1500.5"), Decimal("1500.5")),
            (forms.DecimalField(localize=True), 10**5000, Decimal(10**5000)),
            (forms.IntegerField(localize=True), 10**250, 10**250),
            (forms.DecimalField(localize=True, decimal_places=2), 0.1, Decimal("0.1")),
            (forms.DecimalField(), Decimal("1500.5"), Decimal("1500.5")),
        ],
        ids=[
            "int",
            "digits",
            "float",
            "decimal",
            "past-str-s-digits",
            "past-scientific-digits",
            "float-for-decimal",
            "not-localized",
        ],
    )
    def test_a_typed_number_is_posted_as_the_locale_spells_it(
        self, german: Any, field: forms.Field, value: Any, cleaned: Any
    ) -> None:
        form_class = _form("Priced", price=field)
        assert FormValidator(form_class).validate({"price": value}, CONTEXT) == {"price": cleaned}

    @pytest.mark.parametrize("value", ["cheap", "NaN", "Infinity", {"n": 1}, [[1, 2]]])
    def test_a_localized_string_that_is_no_finite_number_is_refused_by_the_field(
        self, german: Any, value: str
    ) -> None:
        form_class = _form("Priced", price=forms.DecimalField(localize=True))
        assert coded(_refusal(form_class, {"price": value})) == {
            "price": [("Bitte eine Zahl eingeben.", "invalid")]
        }

    def test_a_field_that_is_not_a_number_is_bound_as_it_came(self, german: Any) -> None:
        # A postcode spells a number and is not one: made a Decimal, it lost its leading zero.
        form_class = _form("Addressed", postcode=forms.CharField(localize=True))
        cleaned = FormValidator(form_class).validate({"postcode": "01234"}, CONTEXT)
        assert cleaned == {"postcode": "01234"}

    def test_a_json_number_for_a_decimal_is_bound_as_it_came(self) -> None:
        # The shape check accepts a JSON number for a decimal.
        form_class = _form("Priced", price=forms.DecimalField(decimal_places=2))
        cleaned = FormValidator(form_class).validate({"price": 0.1}, CONTEXT)
        assert cleaned == {"price": Decimal("0.1")}

    def test_a_string_that_is_no_number_is_refused_by_the_field(self) -> None:
        form_class = _form("Priced", price=forms.DecimalField())
        with pytest.raises(InvalidArguments) as refused:
            FormValidator(form_class).validate({"price": "cheap"}, CONTEXT)
        assert refused.value.detail == {"price": ["Enter a number."]}


class _Teams(forms.Form):
    """A form written for HTML: its ``__init__`` reads the post as ``request.POST``."""

    teams = forms.TypedMultipleChoiceField(choices=[(1, "One"), (2, "Two")], coerce=int)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.picked = [t for t in self.data.getlist(self.add_prefix("teams")) if t.isdigit()]


class _Kept(forms.Form):
    """A form that keeps the instance it was built with, to read back."""

    teams = forms.TypedMultipleChoiceField(choices=[(1, "One"), (2, "Two")], coerce=int)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        _BUILT.append(self)


_BUILT: list[forms.BaseForm] = []


def _bound_data(form_class: type[forms.BaseForm], arguments: dict[str, Any]) -> Any:
    """The data the form was bound with, for ``_Kept`` subclasses."""
    _BUILT.clear()
    FormValidator(form_class).validate(arguments, CONTEXT)
    return _BUILT[-1].data


class TestTheFormIsBoundToAPost:
    """The form reads its data as a ``QueryDict`` of the strings a browser would post."""

    def test_a_form_reading_the_post_s_lists_validates(self) -> None:
        cleaned = FormValidator(_Teams).validate({"teams": [1, 2]}, CONTEXT)
        assert cleaned == {"teams": [1, 2]}

    def test_a_form_reading_the_post_s_lists_binds_through_bind_arguments(self) -> None:
        spec = ServiceSpec(
            service=lambda **kwargs: None,
            permissions=[Unrestricted()],
            validator=FormValidator(_Teams),
        )
        assert bind_arguments(spec, {"teams": [2]}, principal=None) == {"teams": [2]}

    def test_the_data_is_an_immutable_query_dict(self) -> None:
        data = _bound_data(_Kept, {"teams": [1, 2]})
        assert isinstance(data, QueryDict)
        assert data.getlist("teams") == ["1", "2"]
        with pytest.raises(AttributeError):
            data["teams"] = "1"

    def test_a_none_argument_is_an_absent_key(self) -> None:
        form_class = type("Kept", (_Kept,), {"note": forms.CharField(required=False)})
        data = _bound_data(form_class, {"teams": [1], "note": None})
        assert "note" not in data

    def test_an_argument_no_field_declares_is_spelled_too(self) -> None:
        data = _bound_data(_Kept, {"teams": [1], "colour": 7})
        assert data.getlist("colour") == ["7"]

    def test_a_prefixed_form_is_keyed_by_its_prefix(self) -> None:
        form_class = type("Kept", (_Kept,), {"prefix": "p"})
        data = _bound_data(form_class, {"teams": [1, 2]})
        assert data.getlist("p-teams") == ["1", "2"]

    @pytest.mark.parametrize(
        ("field", "value", "spelled", "cleaned"),
        [
            (forms.BooleanField(required=False), True, "True", True),
            (forms.BooleanField(required=False), False, "False", False),
            (forms.NullBooleanField(), True, "True", True),
            (forms.NullBooleanField(), False, "False", False),
            (forms.IntegerField(), 3, "3", 3),
            (forms.FloatField(), 1.5, "1.5", 1.5),
            (forms.FloatField(), 2, "2", 2.0),
            (forms.DecimalField(), Decimal("12.50"), "12.50", Decimal("12.50")),
            (forms.DateField(), dt.date(2024, 6, 1), "2024-06-01", dt.date(2024, 6, 1)),
            (
                forms.DateTimeField(),
                dt.datetime(2024, 6, 1, 12, 30, tzinfo=dt.timezone.utc),
                "2024-06-01T12:30:00+00:00",
                dt.datetime(2024, 6, 1, 12, 30, tzinfo=dt.timezone.utc),
            ),
            (forms.TimeField(), dt.time(9, 15, 30), "09:15:30", dt.time(9, 15, 30)),
            (
                forms.DurationField(),
                dt.timedelta(days=1, seconds=5),
                "1 00:00:05",
                dt.timedelta(days=1, seconds=5),
            ),
            (forms.CharField(), "Ada", "Ada", "Ada"),
        ],
        ids=[
            "true",
            "false",
            "null-true",
            "null-false",
            "int",
            "float",
            "int-float",
            "decimal",
            "date",
            "datetime",
            "time",
            "duration",
            "str",
        ],
    )
    def test_each_value_is_spelled_as_posted_and_cleans_as_before(
        self, field: forms.Field, value: Any, spelled: str, cleaned: Any
    ) -> None:
        form_class = type("Kept", (_Kept,), {"value": field})
        validator = FormValidator(form_class)
        assert validator.validate({"teams": [1], "value": value}, CONTEXT)["value"] == cleaned
        assert _BUILT[-1].data.getlist("value") == [spelled]

    def test_a_boolean_choice_is_posted_as_its_option_renders(self) -> None:
        field = forms.TypedMultipleChoiceField(
            choices=[(True, "yes"), (False, "no")], coerce=lambda v: v == "True"
        )
        cleaned = FormValidator(_form("Marked", marks=field)).validate(
            {"marks": [True, False]}, CONTEXT
        )
        assert cleaned == {"marks": [True, False]}

    @pytest.mark.parametrize("value", [None, False], ids=["none", "false"])
    def test_a_null_boolean_left_unanswered_or_false_cleans_as_before(self, value: Any) -> None:
        form_class = _form("Asked", maybe=forms.NullBooleanField())
        expected = None if value is None else False
        assert FormValidator(form_class).validate({"maybe": value}, CONTEXT) == {"maybe": expected}


class _Edits(forms.Form):
    """A plain form that takes the object it edits as ``instance``."""

    name = forms.CharField()

    def __init__(self, *args: Any, instance: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.instance = instance
        _BUILT.append(self)


class _EditsPositionally(forms.Form):
    name = forms.CharField()

    def __init__(self, data: Any = None, files: Any = None, instance: Any = None) -> None:
        super().__init__(data, files)
        self.instance = instance
        _BUILT.append(self)


class _TakesAnything(forms.Form):
    name = forms.CharField()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        _BUILT.append(self)


class _CollectsKeywords(forms.Form):
    """Its keywords' catch-all is spelled ``instance``, which names no parameter."""

    name = forms.CharField()

    def __init__(self, *args: Any, **instance: Any) -> None:
        super().__init__(*args, **instance)
        self.keywords = instance
        _BUILT.append(self)


class TestAPlainFormTakingAnInstance:
    """A plain form whose ``__init__`` declares ``instance`` is handed the call's target."""

    @pytest.mark.parametrize("form_class", [_Edits, _EditsPositionally], ids=["kw", "positional"])
    def test_it_is_handed_the_target_itself(self, form_class: type[forms.Form]) -> None:
        target = object()
        _BUILT.clear()
        context = ValidationContext(principal=None, target=target)
        assert FormValidator(form_class).validate({"name": "Ada"}, context) == {"name": "Ada"}
        assert _BUILT[-1].instance is target  # ty: ignore[missing-attribute]

    @pytest.mark.django_db
    def test_a_collection_target_is_handed_as_it_is(self) -> None:
        _BUILT.clear()
        target = Author.objects.all()
        FormValidator(_Edits).validate({"name": "Ada"}, ValidationContext(None, target))
        assert _BUILT[-1].instance is target  # ty: ignore[missing-attribute]

    def test_with_no_target_it_is_handed_none(self) -> None:
        _BUILT.clear()
        FormValidator(_Edits).validate({"name": "Ada"}, CONTEXT)
        assert _BUILT[-1].instance is None  # ty: ignore[missing-attribute]

    @pytest.mark.parametrize("form_class", [_TakesAnything, _CollectsKeywords])
    def test_a_form_declaring_no_instance_is_built_as_before(
        self, form_class: type[forms.Form]
    ) -> None:
        _BUILT.clear()
        context = ValidationContext(principal=None, target=object())
        assert FormValidator(form_class).validate({"name": "Ada"}, context) == {"name": "Ada"}
        assert "instance" not in getattr(_BUILT[-1], "keywords", {})

    @pytest.mark.parametrize("form_class", [_Edits, BookForm], ids=["plain", "model"])
    def test_form_kwargs_returning_instance_is_still_refused(
        self, form_class: type[forms.BaseForm]
    ) -> None:
        validator = FormValidator(form_class, form_kwargs=lambda: {"instance": None})
        with pytest.raises(ImproperlyConfigured, match="returned 'instance', which only the bind"):
            validator.validate({"name": "Ada"}, CONTEXT)


class _Viewed(forms.ModelForm):
    class Meta:
        model = Post
        fields = ["title", "views"]


def _form_over_views(views: forms.Field) -> type[forms.ModelForm]:
    """A ``ModelForm`` over ``Post`` declaring its integer column ``views`` as ``views``."""
    return type("Viewed", (_Viewed,), {"views": views})


class TestANumberPastItsRange:
    """An integer no float, no ``str`` or no column holds is refused, never raised."""

    @pytest.mark.parametrize("value", [10**400, -(10**400)], ids=["above", "below"])
    def test_an_integer_past_a_float_s_range_is_the_field_s_invalid_number(
        self, value: int
    ) -> None:
        # JSON's number has no range, so the shape check hands the integer on.
        form_class = _form("Measured", ratio=forms.FloatField())
        assert coded(_refusal(form_class, {"ratio": value})) == {
            "ratio": [("Enter a number.", "invalid")]
        }

    def test_an_integer_past_a_float_s_range_is_refused_in_the_field_s_own_words(self) -> None:
        field = forms.FloatField(error_messages={"invalid": "Not a ratio."})
        assert coded(_refusal(_form("Measured", ratio=field), {"ratio": 10**400})) == {
            "ratio": [("Not a ratio.", "invalid")]
        }

    def test_a_float_field_still_reads_an_integer_as_its_float(self) -> None:
        form_class = _form("Measured", ratio=forms.FloatField())
        cleaned = FormValidator(form_class).validate({"ratio": 2**53 + 1}, CONTEXT)
        assert cleaned == {"ratio": float(2**53 + 1)}

    def test_a_decimal_sent_as_an_integer_is_read_whatever_its_digits(self) -> None:
        # The field reads a value through ``str``.
        form_class = _form("Priced", price=forms.DecimalField())
        cleaned = FormValidator(form_class).validate({"price": 10**5000}, CONTEXT)
        assert cleaned == {"price": Decimal(10**5000)}

    def test_true_is_still_no_decimal_to_the_field(self) -> None:
        # Python makes a bool an int, and ``Decimal(True)`` is one; bound as it came.
        form_class = _form("Priced", price=forms.DecimalField())
        assert _refusal(form_class, {"price": True}) == {"price": ["Enter a number."]}

    @pytest.mark.django_db
    @pytest.mark.usefixtures("unstated_ranges")
    @pytest.mark.parametrize(
        ("views", "refusal"),
        [
            (2**63, ("less than or equal to", 2**63 - 1, "max_value")),
            (-(2**63) - 1, ("greater than or equal to", -(2**63), "min_value")),
            (str(2**63), ("less than or equal to", 2**63 - 1, "max_value")),
        ],
        ids=["above", "below", "digits"],
    )
    def test_a_value_past_an_integer_column_s_range_is_refused_in_django_s_words(
        self, views: Any, refusal: tuple[str, int, str]
    ) -> None:
        # The words Django's model validators use from 5.0, where the backend states the range.
        words, limit, code = refusal
        detail = _refusal(_Viewed, {"title": "Hi", "views": views})
        assert coded(detail) == {"views": [(f"Ensure this value is {words} {limit}.", code)]}

    @pytest.mark.django_db
    def test_a_field_s_own_limit_answers_before_the_column_s(self) -> None:
        # As where Django validates the model: the field refuses first.
        form_class = _form_over_views(forms.IntegerField(max_value=100))
        assert coded(_refusal(form_class, {"title": "Hi", "views": 2**63})) == {
            "views": [("Ensure this value is less than or equal to 100.", "max_value")]
        }

    @pytest.mark.django_db
    def test_an_optional_integer_left_out_is_the_field_s(self) -> None:
        form_class = _form_over_views(forms.IntegerField(required=False))
        assert FormValidator(form_class).validate({"title": "Hi"}, CONTEXT) == {
            "title": "Hi",
            "views": None,
        }

    @pytest.mark.django_db
    def test_a_clean_method_handing_back_nothing_is_the_model_s(self) -> None:
        # Required, so Django validates the column with what the method hands
        # back, and ``None`` is no number to range: the model refuses it.
        class Emptied(_Viewed):
            def clean_views(self) -> None:
                return None

        assert coded(_refusal(Emptied, {"title": "Hi", "views": 5})) == {
            "views": [("This field cannot be null.", "null")]
        }

    @pytest.mark.django_db
    @pytest.mark.usefixtures("unstated_ranges")
    def test_a_value_past_a_unique_column_s_range_never_reaches_the_uniqueness_query(
        self,
    ) -> None:
        # The constraint's check queries with the value.
        book = _book()
        detail = _refusal(_EditionForm, {"book": book.pk, "number": 2**63})
        assert coded(detail) == {"number": _PAST_THE_COLUMN}

    @pytest.mark.django_db
    def test_a_value_past_the_column_s_stated_range_is_refused_in_the_same_words(self) -> None:
        # Where the backend states the range, the kernel reads that one.
        assert coded(_refusal(_Viewed, {"title": "Hi", "views": 2**63})) == {
            "views": _PAST_THE_COLUMN
        }

    @pytest.mark.django_db
    def test_an_integer_on_a_column_that_is_no_integer_s_is_the_field_s(self) -> None:
        # A text column holds any integer's digits, so it has no range.
        cleaned = FormValidator(_Viewed).validate({"title": 2**63, "views": 1}, CONTEXT)
        assert cleaned == {"title": str(2**63), "views": 1}

    @pytest.mark.django_db
    def test_an_integer_field_no_column_holds_is_the_field_s(self) -> None:
        # A form field the model has no column for is no column's to range.
        form_class = type("Paged", (_Viewed,), {"pages": forms.IntegerField()})
        cleaned = FormValidator(form_class).validate(
            {"title": "Hi", "views": 1, "pages": 2**63}, CONTEXT
        )
        assert cleaned == {"title": "Hi", "views": 1, "pages": 2**63}

    @pytest.mark.django_db
    @pytest.mark.usefixtures("ranges")
    def test_a_value_clean_sets_for_a_column_the_form_does_not_edit_is_never_judged(
        self,
    ) -> None:
        # Django writes onto the instance only the columns the form edits, and
        # validates only those, so a value ``clean()`` sets for another is the
        # form's to use: Django's own validation takes it, and so does this.
        class Doubled(forms.ModelForm):
            factor = forms.IntegerField()

            class Meta:
                model = Post
                fields = ["title"]

            def clean(self) -> dict[str, Any]:
                cleaned = super().clean()
                cleaned["views"] = cleaned["factor"] * 2**62
                return cleaned

        data = {"title": "Hi", "factor": 4}
        own = Doubled(data=data)
        assert own.is_valid()
        assert FormValidator(Doubled).validate(data, CONTEXT) == own.cleaned_data

    @pytest.mark.django_db
    @pytest.mark.usefixtures("ranges")
    @pytest.mark.parametrize(
        "meta",
        [
            {"fields": ["title"]},
            {"exclude": ["body", "published", "views", "author", "tags"]},
        ],
        ids=["fields", "exclude"],
    )
    def test_a_field_declared_over_a_column_meta_leaves_out_is_never_judged(
        self, meta: dict[str, Any]
    ) -> None:
        # Declared on the form but left out by ``Meta``.
        form_class = type(
            "Undeclared",
            (forms.ModelForm,),
            {"views": forms.IntegerField(), "Meta": type("Meta", (), {"model": Post, **meta})},
        )
        data = {"title": "Hi", "views": 2**63}
        own = form_class(data=data)
        assert own.is_valid()
        assert FormValidator(form_class).validate(data, CONTEXT) == own.cleaned_data

    @pytest.mark.django_db
    def test_a_value_that_is_no_integer_is_left_to_the_field(self) -> None:
        assert coded(_refusal(_Viewed, {"title": "Hi", "views": "many"})) == {
            "views": [("Enter a whole number.", "invalid")]
        }

    @pytest.fixture(params=["stated", "unstated"])
    def ranges(self, request: pytest.FixtureRequest) -> None:
        """The range the backend states, and none, as Django 4.2's SQLite states."""
        if request.param == "unstated":
            request.getfixturevalue("unstated_ranges")

    @pytest.mark.django_db
    @pytest.mark.usefixtures("ranges")
    def test_a_clean_method_bringing_a_value_inside_the_range_is_taken(self) -> None:
        # The method runs on the value the field cleaned, as Django runs it,
        # and the column holds what it hands back.
        class Clamped(_EditionForm):
            def clean_number(self) -> int:
                return min(self.cleaned_data["number"], 10)

        book = _book()
        cleaned = FormValidator(Clamped).validate({"book": book.pk, "number": 2**63}, CONTEXT)
        assert cleaned["number"] == 10

    @pytest.mark.django_db
    @pytest.mark.usefixtures("ranges")
    def test_a_clean_method_s_own_refusal_answers_for_a_value_past_the_range(self) -> None:
        class Capped(_EditionForm):
            def clean_number(self) -> int:
                raise forms.ValidationError("Too many editions.", code="too_many")

        book = _book()
        detail = _refusal(Capped, {"book": book.pk, "number": 2**63})
        assert coded(detail) == {"number": [("Too many editions.", "too_many")]}

    @pytest.mark.django_db
    @pytest.mark.usefixtures("unstated_ranges")
    def test_digits_a_text_field_cleans_to_are_held_to_the_column(self) -> None:
        # The model reads the digits as the integer they spell.
        form_class = type("Spelled", (_EditionForm,), {"number": forms.CharField()})
        book = _book()
        detail = _refusal(form_class, {"book": book.pk, "number": str(2**63)})
        assert coded(detail) == {"number": _PAST_THE_COLUMN}

    @pytest.mark.django_db
    @pytest.mark.usefixtures("unstated_ranges")
    def test_text_the_column_reads_as_no_number_is_the_model_s(self) -> None:
        # Never compared with the range: the model refuses it in its words.
        form_class = _form_over_views(forms.CharField())
        assert coded(_refusal(form_class, {"title": "Hi", "views": "abc"})) == {
            "views": [("\u201cabc\u201d value must be an integer.", "invalid")]
        }

    @pytest.mark.django_db
    @pytest.mark.usefixtures("unstated_ranges")
    def test_the_values_at_either_end_of_the_column_s_range_are_taken(self) -> None:
        validator = FormValidator(_Viewed)
        for views in (-(2**63), 2**63 - 1):
            assert validator.validate({"title": "Hi", "views": views}, CONTEXT)["views"] == views


@pytest.mark.django_db
class TestModelForm:
    def test_an_update_excludes_the_target_from_the_uniqueness_check(self) -> None:
        ada = User.objects.create_user(username="ada")
        bob = User.objects.create_user(username="bob")
        taken = {"username": ["A user with that username already exists."]}
        validator = FormValidator(Username)

        assert validator.validate({"username": "ada"}, ValidationContext(ada, ada)) == {
            "username": "ada"
        }
        assert _refusal(Username, {"username": "ada"}, target=bob) == taken
        assert _refusal(Username, {"username": "ada"}) == taken

    def test_validating_leaves_the_target_as_it_was(self) -> None:
        ada = User.objects.create_user(username="ada")
        User.objects.create_user(username="bob")
        validator = FormValidator(Username)

        validator.validate({"username": "ada2"}, ValidationContext(ada, ada))
        assert ada.username == "ada"
        _refusal(Username, {"username": "bob"}, target=ada)
        assert ada.username == "ada"

    def test_an_update_helper_saves_what_the_form_cleaned(self) -> None:
        # The case the copy exists for.
        ada = User.objects.create_user(username="ada")
        cleaned = FormValidator(Username).validate(
            {"username": "lovelace"}, ValidationContext(ada, ada)
        )

        result = update_from_input(ada, cleaned)

        assert [change.field for change in result.changes] == ["username"]
        ada.refresh_from_db()
        assert ada.username == "lovelace"

    def test_a_collection_target_binds_the_form_as_a_create(self) -> None:
        User.objects.create_user(username="ada")
        everyone = User.objects.all()
        validator = FormValidator(Username)

        assert validator.validate({"username": "carol"}, ValidationContext(None, everyone)) == {
            "username": "carol"
        }
        assert _refusal(Username, {"username": "ada"}, target=everyone) == {
            "username": ["A user with that username already exists."]
        }

    def test_a_model_forms_generated_fields_map_like_declared_ones(self) -> None:
        assert _declared(BookForm) == [
            ("author", "integer", None, None, None, True, False),
            ("title", "string", None, None, None, True, False),
            ("price", "string", "decimal", None, None, True, False),
            ("status", "string", None, None, ("draft", "published"), True, False),
        ]
        author = Author.objects.create(name="Ada")
        cleaned = FormValidator(BookForm).validate(
            {"author": author.pk, "title": "Notes", "price": "9.99", "status": "published"},
            CONTEXT,
        )
        assert cleaned == {
            "author": author,
            "title": "Notes",
            "price": Decimal("9.99"),
            "status": "published",
        }


def _labels(form_class: type[forms.BaseForm]) -> dict[str, Any]:
    return {p.name: p.choice_labels for p in FormValidator(form_class).parameters()}


class TestChoiceLabels:
    def test_every_choice_is_labelled_option_groups_flattened_and_the_empty_one_dropped(
        self,
    ) -> None:
        labels = _labels(Everything)
        assert labels["colour"] == (("red", "Red"), ("amber", "Amber"), ("blue", "Blue"))
        assert labels["size"] == ((1, "Small"), (2, "Large"))
        # An array's labels are its element's, beside its choices.
        assert labels["tags"] == (("a", "A"), ("b", "B"))
        assert labels["scores"] == ((1, "One"), (2, "Two"))
        assert labels["author"] is None
        assert labels["name"] is None

    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            pytest.param(
                forms.ChoiceField(choices=[(1, "One"), (2, "Two")]),
                (("1", "One"), ("2", "Two")),
                id="a-plain-choice-field-labels-the-strings-it-compares",
            ),
            pytest.param(
                forms.ChoiceField(choices=(("Warm", (("red", "Red"), ("amber", "Amber"))),)),
                (("red", "Red"), ("amber", "Amber")),
                id="an-option-group-given-as-a-tuple",
            ),
            pytest.param(
                forms.ChoiceField(choices=lambda: [("red", "Red")]),
                None,
                id="a-callable-choice-set-has-none",
            ),
        ],
    )
    def test_a_choice_field_s_labels(self, field: forms.Field, expected: Any) -> None:
        assert _labels(_form("Pick", value=field)) == {"value": expected}

    def test_a_label_stays_lazy_until_a_reader_renders_it(self) -> None:
        form_class = _form(
            "Poll",
            answer=forms.ChoiceField(choices=[("y", gettext_lazy("Yes")), ("n", "No")]),
        )
        ((_, label), _) = _labels(form_class)["answer"]
        with translation.override("fr"):
            assert str(label) == "Oui"
        assert str(label) == "Yes"

    def test_a_model_form_labels_the_model_field_s_choices(self) -> None:
        assert _labels(BookForm)["status"] == (("draft", "Draft"), ("published", "Published"))


class _Upload(forms.Form):
    title = forms.CharField()
    attachment = forms.FileField()
    cover = forms.ImageField(required=False)


class TestFiles:
    def test_a_file_field_declares_a_file(self) -> None:
        assert list(FormValidator(_Upload).parameters()) == [
            Parameter("title", "string", required=True),
            Parameter("attachment", "file", required=True),
            Parameter("cover", "file", nullable=True),
            # Its clear checkbox, which only an optional file offers.
            Parameter("cover-clear", "boolean"),
        ]

    def test_the_upload_is_read_from_the_call_s_arguments(self) -> None:
        upload = SimpleUploadedFile("notes.txt", b"hello")
        cleaned = FormValidator(_Upload).validate({"title": "Notes", "attachment": upload}, CONTEXT)
        assert cleaned == {"title": "Notes", "attachment": upload, "cover": None}

    def test_a_missing_required_upload_is_refused_in_the_form_s_words(self) -> None:
        assert _refusal(_Upload, {"title": "Notes"}) == {"attachment": [REQUIRED]}

    def test_a_file_with_no_name_is_the_form_s_to_refuse(self) -> None:
        # A ContentFile a Python caller builds without a name.
        detail = _refusal(_Upload, {"title": "Notes", "attachment": ContentFile(b"hello")})
        assert detail == {"attachment": [forms.FileField.default_error_messages["invalid"]]}

    def test_the_shape_check_passes_the_upload_the_form_takes(self) -> None:
        upload = SimpleUploadedFile("notes.txt", b"hello")
        validator = FormValidator(_Upload)
        checked = check_arguments(validator.parameters(), {"title": "Notes", "attachment": upload})
        assert validator.validate(checked, CONTEXT)["attachment"] is upload


class _DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["title", "attachment", "scan"]


class _BareUpload(forms.Form):
    # An optional file whose widget offers no clear checkbox.
    cover = forms.FileField(required=False, widget=forms.FileInput)


def _clashing(*, disabled: bool) -> type[forms.BaseForm]:
    """A form whose field is named as another field's clear checkbox."""
    return type(
        "_Clashing",
        (forms.BaseForm,),
        {
            "base_fields": {
                "cover": forms.FileField(required=False),
                "cover-clear": forms.BooleanField(required=False, disabled=disabled),
            }
        },
    )


@pytest.fixture
def media(settings: Any) -> Iterator[str]:
    """Default storage in a directory removed after the test, so no upload outlives it."""
    with tempfile.TemporaryDirectory() as root:
        settings.MEDIA_ROOT = root
        yield root


def _stored(title: str = "Notes") -> Document:
    """A saved row holding both files, in the test's media directory."""
    row = Document(title=title)
    row.attachment.save("notes.txt", ContentFile(b"notes"), save=False)
    row.scan.save("scan.txt", ContentFile(b"scan"), save=False)
    row.save()
    return row


def _row(target: Document) -> ValidationContext:
    return ValidationContext(None, target)


class TestClearingAFile:
    def test_a_custom_widget_with_no_clear_checkbox_offers_none(self) -> None:
        assert list(FormValidator(_BareUpload).parameters()) == [
            Parameter("cover", "file", nullable=True)
        ]

    def test_a_model_form_s_optional_file_offers_one_and_its_required_one_none(self) -> None:
        names = [parameter.name for parameter in FormValidator(_DocumentForm).parameters()]
        assert names == ["title", "attachment", "attachment-clear", "scan"]

    @pytest.mark.parametrize("disabled", [False, True], ids=["a-field", "a-disabled-field"])
    def test_a_field_named_as_a_clear_checkbox_is_refused(self, disabled: bool) -> None:
        # A disabled field is no parameter, and still reads the same data key.
        with pytest.raises(ImproperlyConfigured) as refused:
            FormValidator(_clashing(disabled=disabled))
        message = str(refused.value)
        assert "_Clashing.cover: its clear checkbox, 'cover-clear', is also the name" in message
        assert "rename the field" in message

    @pytest.mark.django_db
    def test_without_it_null_keeps_the_file_and_false_is_no_file(self, media: str) -> None:
        # Why the checkbox is declared: neither JSON value clears a file.
        row = _stored()
        validator = FormValidator(_DocumentForm)
        cleaned = validator.validate({"title": "Notes", "attachment": None}, _row(row))
        assert cleaned["attachment"] == row.attachment
        with pytest.raises(InvalidArguments) as refused:
            check_arguments(validator.parameters(), {"title": "Notes", "attachment": False})
        assert refused.value.detail["attachment"] == ["Expected a file."]

    @pytest.mark.django_db
    def test_the_checkbox_clears_the_file_as_the_form_cleans_it(self, media: str) -> None:
        row = _stored()
        cleaned = FormValidator(_DocumentForm).validate(
            {"title": "Notes", "attachment-clear": True}, _row(row)
        )
        # The form's own value for a cleared file: False, under the field's name.
        assert cleaned["attachment"] is False
        assert "attachment-clear" not in cleaned
        assert cleaned["scan"] == row.scan

    @pytest.mark.django_db
    def test_an_unchecked_box_keeps_the_file(self, media: str) -> None:
        row = _stored()
        cleaned = FormValidator(_DocumentForm).validate(
            {"title": "Notes", "attachment-clear": False}, _row(row)
        )
        assert cleaned["attachment"] == row.attachment

    @pytest.mark.django_db
    def test_an_upload_and_a_checked_box_together_are_refused_in_the_form_s_words(
        self, media: str
    ) -> None:
        upload = SimpleUploadedFile("new.txt", b"new")
        with pytest.raises(InvalidArguments) as refused:
            FormValidator(_DocumentForm).validate(
                {"title": "Notes", "attachment": upload, "attachment-clear": True}, _row(_stored())
            )
        contradiction = forms.FileField.default_error_messages["contradiction"]
        assert refused.value.detail == {"attachment": [contradiction]}

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        ("checked", "expected"),
        [
            pytest.param(True, {"attachment": False}, id="checked-clears-the-file"),
            # Unchecked is what absent is on a whole call, so it is on a partial one too.
            pytest.param(False, {}, id="unchecked-leaves-the-file-out"),
        ],
    )
    def test_a_partial_call_sending_only_the_checkbox(
        self, media: str, checked: bool, expected: dict[str, Any]
    ) -> None:
        cleaned = FormValidator(_DocumentForm).validate(
            {"attachment-clear": checked}, _partial(_stored())
        )
        assert cleaned == expected

    @pytest.mark.django_db
    def test_dispatch_takes_the_checkbox_and_the_service_clears_the_row(self, media: str) -> None:
        def clear(instance: Document, attachment: Any) -> Document:
            # A ModelForm's own write: ``save_form_data`` stores a cleared file as the empty name.
            Document._meta.get_field("attachment").save_form_data(instance, attachment)
            instance.save()
            return instance

        spec = ServiceSpec(
            service=clear,
            permissions=[Unrestricted()],
            validator=FormValidator(_DocumentForm),
            instance_selector_spec=SelectorSpec(
                kind=SelectorKind.RETRIEVE,
                selector=lambda pk: Document.objects.get(pk=pk),
                reads=Parameters.of(Parameter("pk", "integer", required=True)),
            ),
            partial=True,
        )
        row = _stored()
        dispatch(spec, principal=None, arguments={"pk": row.pk, "attachment-clear": True})
        row.refresh_from_db()
        assert row.attachment.name == ""
        assert row.scan.name.startswith("scans/")


class _Profile(forms.Form):
    title = forms.CharField()
    subscribed = forms.BooleanField(required=False)
    age = forms.IntegerField(required=False)
    nickname = forms.CharField(required=False)

    def clean_nickname(self) -> str:
        nickname = self.cleaned_data["nickname"]
        if nickname != nickname.lower():
            raise ValidationError("Lower case only.")
        return nickname

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean()
        assert cleaned is not None
        # ``get``, as Django advises: a field that failed, or was not sent on a partial call.
        if cleaned.get("title") == "admin":
            raise ValidationError("Reserved.")
        return cleaned


class _PermissionForm(forms.ModelForm):
    class Meta:
        model = Permission
        fields = ["name", "content_type", "codename"]


class _PermissionName(forms.ModelForm):
    class Meta:
        model = Permission
        fields = ["name", "codename"]


class _EditionForm(forms.ModelForm):
    class Meta:
        model = Edition
        fields = ["book", "number"]


def _a_pair_and_its_collision(pair: str) -> tuple[Any, Any, dict[str, Any]]:
    """A row holding a value, another row beside it, and the whole call that collides."""
    if pair == "permission":
        kind = ContentType.objects.get_for_model(Book)
        Permission.objects.create(name="Taken", content_type=kind, codename="taken")
        target = Permission.objects.create(name="Mine", content_type=kind, codename="mine")
        whole = {"name": "Mine", "content_type": str(kind.pk), "codename": "taken"}
        return "taken", target, whole
    book = _book()
    Edition.objects.create(book=book, number=1)
    target = Edition.objects.create(book=book, number=2)
    return 1, target, {"book": str(book.pk), "number": 1}


def _partial(target: Any = None) -> ValidationContext:
    """A partial call's context, built per test so the module imports on any version."""
    return ValidationContext(None, target, partial=True)


class TestPartial:
    def test_a_partial_call_returns_only_the_fields_the_caller_sent(self) -> None:
        validator = FormValidator(_Profile)
        assert validator.validate({"age": 3}, _partial()) == {"age": 3}
        # The same call made whole is refused, and an absent checkbox cleans to False there.
        assert _refusal(_Profile, {"age": 3}) == {"title": [REQUIRED]}
        assert validator.validate({"title": "Ada"}, CONTEXT) == {
            "title": "Ada",
            "subscribed": False,
            "age": None,
            "nickname": "",
        }

    def test_a_boolean_left_out_has_no_key_and_one_sent_false_keeps_it(self) -> None:
        validator = FormValidator(_Profile)
        assert validator.validate({"title": "Ada"}, _partial()) == {"title": "Ada"}
        assert validator.validate({"subscribed": False}, _partial()) == {"subscribed": False}

    def test_a_value_sent_is_checked_as_on_a_whole_call(self) -> None:
        # Under partial a required field may be left out, never sent empty.
        assert _refusal_partial(_Profile, {"title": None}) == {"title": [REQUIRED]}
        assert _refusal_partial(_Profile, {"nickname": "Ada"}) == {"nickname": ["Lower case only."]}
        assert _refusal_partial(_Profile, {"title": "admin"}) == {"non_field_errors": ["Reserved."]}

    def test_a_field_left_out_is_not_cleaned_at_all(self) -> None:
        # Bound with every field and only made optional, the empty nickname
        # would pass through clean_nickname; one whose rule refuses a blank
        # would refuse a call that never named the field.
        class Strict(_Profile):
            def clean_title(self) -> str:
                title = self.cleaned_data["title"]
                if not title:
                    raise ValidationError("A title cannot be blank.")
                return title

        assert FormValidator(Strict).validate({"age": 1}, _partial()) == {"age": 1}

    def test_parameters_still_say_what_a_whole_call_needs(self) -> None:
        validator = FormValidator(_Profile)
        validator.validate({"age": 3}, _partial())
        required = {p.name: p.required for p in validator.parameters()}
        assert required == {"title": True, "subscribed": False, "age": False, "nickname": False}
        # And the next whole call still requires the title.
        assert _refusal(_Profile, {"age": 3}) == {"title": [REQUIRED]}

    @pytest.mark.django_db
    def test_a_partial_model_form_update_keeps_what_the_caller_left_out(self) -> None:
        author = Author.objects.create(name="Ada")
        book = Book.objects.create(author=author, title="Notes", price=Decimal("9.99"))
        validator = FormValidator(BookForm)

        cleaned = validator.validate({"price": "5.00"}, _partial(book))

        assert cleaned == {"price": Decimal("5.00")}
        result = update_from_input(book, cleaned)
        assert [change.field for change in result.changes] == ["price"]
        book.refresh_from_db()
        assert (book.title, book.price, book.author) == ("Notes", Decimal("5.00"), author)

    @pytest.mark.django_db
    def test_a_partial_model_form_update_checks_uniqueness_on_what_was_sent(self) -> None:
        ada = User.objects.create_user(username="ada")
        User.objects.create_user(username="bob")
        validator = FormValidator(Username)
        context = ValidationContext(ada, ada, partial=True)

        assert validator.validate({}, context) == {}
        with pytest.raises(InvalidArguments) as caught:
            validator.validate({"username": "bob"}, context)
        assert caught.value.detail == {"username": ["A user with that username already exists."]}

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        ("form_class", "pair"),
        [
            # ``unique_together``, which a ModelForm checks with validate_unique.
            pytest.param(_PermissionForm, "permission", id="unique-together"),
            pytest.param(_EditionForm, "edition", id="unique-constraint"),
        ],
    )
    def test_a_partial_update_colliding_with_a_unique_pair_is_refused_as_a_whole_one_is(
        self, form_class: type[forms.ModelForm], pair: str
    ) -> None:
        taken, target, whole = _a_pair_and_its_collision(pair)
        sent = {"codename": taken} if pair == "permission" else {"number": taken}
        refused = _refusal(form_class, whole, target)
        assert list(refused) == ["non_field_errors"]
        with pytest.raises(InvalidArguments) as caught:
            FormValidator(form_class).validate(sent, _partial(target))
        assert caught.value.detail == refused

    @pytest.mark.django_db
    def test_a_whole_model_form_call_checks_uniqueness_once(
        self, django_assert_num_queries: Any
    ) -> None:
        ada = User.objects.create_user(username="ada")
        with django_assert_num_queries(1):
            FormValidator(Username).validate({"username": "carol"}, ValidationContext(ada, ada))

    @pytest.mark.django_db
    def test_a_partial_call_with_no_target_row_checks_nothing_it_was_not_sent(self) -> None:
        # Bound as a create.
        User.objects.create(username="")
        context = _partial()
        assert FormValidator(Username).validate({}, context) == {}

    @pytest.mark.django_db
    def test_a_partial_update_checks_no_pair_the_form_does_not_declare(self) -> None:
        # The whole call of a form without ``content_type`` excludes the pair.
        taken, target, _ = _a_pair_and_its_collision("permission")
        context = _partial(target)
        assert FormValidator(_PermissionName).validate({"codename": taken}, context) == {
            "codename": taken
        }

    @pytest.mark.django_db
    def test_a_partial_update_that_collides_with_nothing_passes(self) -> None:
        _, target, _ = _a_pair_and_its_collision("permission")
        context = _partial(target)
        assert FormValidator(_PermissionForm).validate({"codename": "free"}, context) == {
            "codename": "free"
        }

    def test_the_whole_and_validated_paths_agree(self) -> None:
        validated = FormValidator(_Profile).validated({"age": 3}, _partial())
        assert (validated.values, validated.data, dict(validated.pool)) == (
            {"age": 3},
            {"age": 3},
            {},
        )


def _refusal_partial(form_class: type[forms.BaseForm], arguments: dict[str, Any]) -> dict[Any, Any]:
    with pytest.raises(InvalidArguments) as caught:
        FormValidator(form_class).validate(arguments, _partial())
    return caught.value.detail


class _CodedForm(forms.Form):
    title = forms.CharField(max_length=3)
    count = forms.IntegerField(required=False)

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean()
        # One message with a code of its own and one with none, which DRF reports as ``invalid``.
        if cleaned.get("count") == 13:
            raise ValidationError(["Unlucky.", ValidationError("Taken.", code="taken")])
        return cleaned


class TestRefusalCodes:
    """Django's own code on each message, which ``form.errors`` read as strings drops."""

    @pytest.mark.parametrize(
        ("arguments", "expected"),
        [
            pytest.param(
                {"count": "x"},
                {
                    "title": [("This field is required.", "required")],
                    "count": [("Enter a whole number.", "invalid")],
                },
                id="a-field-s-refusal",
            ),
            # ``max_length``'s message is rendered from its params, as Django renders it.
            pytest.param(
                {"title": "long"},
                {
                    "title": [
                        ("Ensure this value has at most 3 characters (it has 4).", "max_length")
                    ]
                },
                id="a-rendered-message",
            ),
            pytest.param(
                {"title": "ok", "count": 13},
                {"non_field_errors": [("Unlucky.", "invalid"), ("Taken.", "taken")]},
                id="a-form-wide-refusal-or-invalid",
            ),
        ],
    )
    def test_a_refusal_keeps_its_code(
        self, arguments: dict[str, Any], expected: dict[str, Any]
    ) -> None:
        assert coded(_refusal(_CodedForm, arguments)) == expected

    @pytest.mark.django_db
    def test_a_unique_pair_s_refusal_keeps_django_s_code_whole_and_partial(self) -> None:
        taken, target, whole = _a_pair_and_its_collision("edition")
        refused = coded(_refusal(_EditionForm, whole, target))
        with pytest.raises(InvalidArguments) as caught:
            FormValidator(_EditionForm).validate({"number": taken}, _partial(target))
        assert coded(caught.value.detail) == refused
        assert [code for _, code in refused["non_field_errors"]] == ["unique_together"]


class _TenantBooks(forms.Form):
    """A form scoping its choices in ``__init__``, by a keyword only ``form_kwargs`` supplies."""

    # Any queryset of the model will do here: the class-level field is what
    # ``parameters()`` reads, and the form narrows it per instance.
    book = forms.ModelChoiceField(queryset=Book.objects.none())

    def __init__(self, *args: Any, tenant: Author, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["book"].queryset = Book.objects.filter(author=tenant)


def _tenant_kwargs(tenant: Author) -> dict[str, Any]:
    return {"tenant": tenant}


_TENANT_SEEDS = PoolSeeds().extend(tenant=lambda *, user: Author.objects.get(name=user.username))
"""Each principal's tenant: the author named as they are."""


def _tenant_spec(form_kwargs: Callable[..., Mapping[str, Any]] = _tenant_kwargs) -> ServiceSpec:
    return ServiceSpec(
        service=lambda *, book: book,
        permissions=[Unrestricted()],
        validator=FormValidator(_TenantBooks, form_kwargs=form_kwargs),
    )


def _tenants() -> tuple[Any, Book, Book]:
    """A principal, a book of their tenant's, and one of another tenant's."""
    ada = User.objects.create_user(username="ada")
    own = Book.objects.create(
        author=Author.objects.create(name="ada"), title="Own", price=Decimal("1.00")
    )
    other = Book.objects.create(
        author=Author.objects.create(name="bob"), title="Other", price=Decimal("1.00")
    )
    return ada, own, other


class _Retitle(forms.ModelForm):
    """A ModelForm refusing a title the row already has, told it by ``form_kwargs``."""

    class Meta:
        model = Book
        fields = ["title"]

    def __init__(self, *args: Any, was: str, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.was = was

    def clean_title(self) -> str:
        title = self.cleaned_data["title"]
        if title == self.was:
            raise ValidationError("Unchanged.", code="unchanged")
        return title


class _Greeted(forms.Form):
    """A form recording the keywords it was built with."""

    name = forms.CharField()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.extra = {key: kwargs.pop(key) for key in list(kwargs) if key not in {"data", "files"}}
        super().__init__(*args, **kwargs)

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean() or {}
        cleaned["extra"] = self.extra
        return cleaned


def _retrieve_spec(validator: FormValidator, *, allow_none: bool = False) -> ServiceSpec:
    """An update of the book its ``pk`` names, returning what its service is handed."""
    return ServiceSpec(
        service=lambda **kwargs: kwargs,
        permissions=[Unrestricted()],
        validator=validator,
        instance_selector_spec=SelectorSpec(
            kind=SelectorKind.RETRIEVE,
            selector=lambda *, pk: Book.objects.get(pk=pk),
            reads=Parameters.of(Parameter("pk", "integer", required=True)),
            allow_none=allow_none,
        ),
    )


class TestFormKwargs:
    @pytest.mark.django_db
    def test_a_queryset_scoped_by_a_seeded_tenant_takes_its_own_row_and_refuses_another_s(
        self,
    ) -> None:
        ada, own, other = _tenants()
        spec = _tenant_spec()
        result = dispatch(spec, principal=ada, arguments={"book": own.pk}, pool_seeds=_TENANT_SEEDS)
        assert result.value == own
        # The other tenant's row exists and the shape check takes its key.
        with pytest.raises(InvalidArguments) as caught:
            dispatch(spec, principal=ada, arguments={"book": other.pk}, pool_seeds=_TENANT_SEEDS)
        assert [code for _, code in coded(caught.value.detail)["book"]] == ["invalid_choice"]

    @pytest.mark.django_db(transaction=True)
    async def test_adispatch_calls_it_where_it_may_query(self) -> None:
        ada, own, other = await sync_to_async(_tenants)()

        # Queries: from the event loop itself Django would refuse it with SynchronousOnlyOperation.
        def from_the_database(user: Any) -> dict[str, Any]:
            return {"tenant": Author.objects.get(name=user.username)}

        spec = _tenant_spec(from_the_database)
        result = await adispatch(spec, principal=ada, arguments={"book": own.pk})
        assert result.value == own
        with pytest.raises(InvalidArguments):
            await adispatch(spec, principal=ada, arguments={"book": other.pk})

    @pytest.mark.django_db
    def test_an_update_hands_it_the_row_itself_and_the_form_a_copy(self) -> None:
        book = _book()
        seen: list[Any] = []

        def was(instance: Book) -> dict[str, Any]:
            seen.append(instance)
            return {"was": instance.title}

        spec = _retrieve_spec(FormValidator(_Retitle, form_kwargs=was))
        with pytest.raises(InvalidArguments) as caught:
            dispatch(spec, principal=None, arguments={"pk": book.pk, "title": "Notes"})
        assert coded(caught.value.detail) == {"title": [("Unchanged.", "unchanged")]}
        result = dispatch(spec, principal=None, arguments={"pk": book.pk, "title": "Sequel"})
        assert (result.value["instance"], result.value["title"]) == (book, "Sequel")
        # The row the service received itself, not the form's copy.
        assert len(seen) == 2
        assert seen[1] is result.value["instance"]
        assert result.value["instance"].title == "Notes"

    @pytest.mark.django_db
    def test_a_missing_row_an_instance_selector_allows_is_instance_none(self) -> None:
        def kwargs(instance: Any) -> dict[str, Any]:
            return {"extra_instance": instance}

        spec = _retrieve_spec(FormValidator(_Greeted, form_kwargs=kwargs), allow_none=True)
        result = dispatch(spec, principal=None, arguments={"pk": 0, "name": "x"})
        # What the service is handed, the callable is handed.
        assert result.value["instance"] is None
        assert result.value["extra"] == {"extra_instance": None}

    @pytest.mark.django_db
    def test_a_collection_selector_s_rows_are_its_collection(self) -> None:
        book = _book()

        def kwargs(collection: Any) -> dict[str, Any]:
            return {"rows": list(collection)}

        spec = ServiceSpec(
            service=lambda **kwargs: kwargs,
            permissions=[Unrestricted()],
            validator=FormValidator(_Greeted, form_kwargs=kwargs),
            collection_selector_spec=SelectorSpec(
                kind=SelectorKind.LIST, selector=lambda: Book.objects.all()
            ),
        )
        result = dispatch(spec, principal=None, arguments={"name": "x"})
        assert result.value["extra"] == {"rows": [book]}

    @pytest.mark.django_db
    def test_a_create_has_neither_and_a_seed_named_target_is_only_a_seed(self) -> None:
        def kwargs(
            target: Any, instance: Any = "no instance", collection: Any = "no collection"
        ) -> dict[str, Any]:
            return {"target": target, "instance_": instance, "collection_": collection}

        spec = ServiceSpec(
            service=lambda **kwargs: kwargs["extra"],
            permissions=[Unrestricted()],
            validator=FormValidator(_Greeted, form_kwargs=kwargs),
        )
        seeds = PoolSeeds().extend(target=lambda: "a seed")
        result = dispatch(spec, principal=None, arguments={"name": "x"}, pool_seeds=seeds)
        assert result.value == {
            "target": "a seed",
            "instance_": "no instance",
            "collection_": "no collection",
        }

    @pytest.mark.django_db
    def test_bind_arguments_names_the_target_it_is_passed_as_dispatch_would(self) -> None:
        book = _book()

        def kwargs(instance: Book) -> dict[str, Any]:
            return {"was": instance.title}

        spec = _retrieve_spec(FormValidator(_Retitle, form_kwargs=kwargs))
        with pytest.raises(InvalidArguments):
            bind_arguments(spec, {"pk": book.pk, "title": "Notes"}, principal=None, target=book)
        bound = bind_arguments(
            spec, {"pk": book.pk, "title": "Sequel"}, principal=None, target=book
        )
        assert bound == {"title": "Sequel"}

    @pytest.mark.django_db
    def test_on_dispatch_it_meets_the_principal_the_progress_reporter_and_the_seeds(
        self,
    ) -> None:
        ada = User.objects.create_user(username="ada")
        Author.objects.create(name="ada")

        def report(*args: Any, **kwargs: Any) -> None: ...

        def kwargs(user: Any, progress: Any, tenant: Author) -> dict[str, Any]:
            return {"user": user, "progress": progress, "tenant": tenant.name}

        spec = ServiceSpec(
            service=lambda **kwargs: kwargs["extra"],
            permissions=[Unrestricted()],
            validator=FormValidator(_Greeted, form_kwargs=kwargs),
        )
        result = dispatch(
            spec, principal=ada, arguments={"name": "x"}, pool_seeds=_TENANT_SEEDS, progress=report
        )
        assert result.value == {"user": ada, "progress": report, "tenant": "ada"}

    @pytest.mark.django_db
    def test_off_dispatch_it_meets_the_principal_as_user_and_no_seed(self) -> None:
        ada = User.objects.create_user(username="ada")

        def kwargs(user: Any, progress: Any, tenant: str = "none registered") -> dict[str, Any]:
            return {"user": user, "progress": progress, "tenant": tenant}

        spec = ServiceSpec(
            service=lambda **kwargs: None,
            permissions=[Unrestricted()],
            validator=FormValidator(_Greeted, form_kwargs=kwargs),
        )
        bound = bind_arguments(spec, {"name": "x"}, principal=ada)
        assert bound["extra"] == {
            "user": ada,
            "progress": null_progress,
            "tenant": "none registered",
        }

    def test_a_hand_built_context_s_user_is_still_the_principal(self) -> None:
        context = ValidationContext("the principal", ambient=MappingProxyType({"user": "another"}))
        validator = FormValidator(_Greeted, form_kwargs=lambda user: {"user": user})
        assert validator.validate({"name": "x"}, context)["extra"] == {"user": "the principal"}

    @pytest.mark.django_db
    def test_a_many_call_calls_it_once_per_row(self) -> None:
        calls: list[Any] = []

        def kwargs(user: Any) -> dict[str, Any]:
            calls.append(user)
            return {}

        spec = ServiceSpec(
            service=lambda **kwargs: None,
            permissions=[Unrestricted()],
            many=True,
            validator=FormValidator(_Greeted, form_kwargs=kwargs),
        )
        dispatch(spec, principal=None, arguments={"items": [{"name": n} for n in "abc"]})
        assert calls == [None, None, None]

    def test_with_none_the_form_is_built_from_the_arguments_alone(self) -> None:
        validator = FormValidator(_Greeted)
        assert validator.form_kwargs is None
        assert validator.validate({"name": "x"}, CONTEXT)["extra"] == {}

    def test_it_is_the_callable_it_was_given(self) -> None:
        validator = FormValidator(_Greeted, form_kwargs=_tenant_kwargs)
        assert validator.form_kwargs is _tenant_kwargs

    @pytest.mark.django_db
    def test_a_field_the_form_adds_in_its_init_is_still_no_parameter(self) -> None:
        class Extended(forms.Form):
            name = forms.CharField()

            def __init__(self, *args: Any, extra: bool, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                if extra:
                    self.fields["nickname"] = forms.CharField()

        validator = FormValidator(Extended, form_kwargs=lambda: {"extra": True})
        assert validator.parameters().names() == {"name"}

    @pytest.mark.parametrize("given", [{"tenant": 1}, "tenant"], ids=["a-mapping", "a-string"])
    def test_refuses_anything_but_a_callable(self, given: Any) -> None:
        with pytest.raises(ImproperlyConfigured, match=r"form_kwargs takes a callable"):
            FormValidator(_Greeted, form_kwargs=given)

    def test_refuses_a_return_that_is_not_a_mapping(self) -> None:
        validator = FormValidator(_Greeted, form_kwargs=lambda: [("tenant", 1)])
        with pytest.raises(ImproperlyConfigured, match=r"returned \[\('tenant', 1\)\]"):
            validator.validate({"name": "x"}, CONTEXT)

    @pytest.mark.django_db
    @pytest.mark.parametrize("form_class", [_Greeted, _Retitle], ids=["a-form", "a-model-form"])
    @pytest.mark.parametrize("key", ["data", "files", "instance"])
    def test_refuses_a_key_the_bind_sets_itself(
        self, form_class: type[forms.BaseForm], key: str
    ) -> None:
        validator = FormValidator(form_class, form_kwargs=lambda: {"was": "", key: None})
        with pytest.raises(ImproperlyConfigured, match=rf"returned {key!r}"):
            validator.validate({"name": "x", "title": "x"}, ValidationContext(None, _book()))


class _Named(forms.Form):
    title = forms.CharField()


@pytest.mark.django_db
@pytest.mark.parametrize("entry", [dispatch, async_to_sync(adispatch)], ids=["sync", "async"])
def test_form_kwargs_naming_the_call_context_is_handed_the_very_dict(
    entry: Callable[..., Any],
) -> None:
    handed: list[Any] = []

    def form_kwargs(*, call_context: Any) -> dict[str, Any]:
        handed.append(call_context)
        return {}

    spec = ServiceSpec(
        service=lambda *, title: title,
        permissions=[Unrestricted()],
        validator=FormValidator(_Named, form_kwargs=form_kwargs),
    )
    call_context: dict[str, Any] = {}
    result = entry(
        spec,
        principal=User.objects.create_user(username="ada"),
        arguments={"title": "t"},
        call_context=call_context,
    )
    assert result.value == "t"
    assert len(handed) == 1
    assert handed[0] is call_context


_NOT_HANDED = object()


@pytest.mark.django_db
@pytest.mark.parametrize("entry", [dispatch, async_to_sync(adispatch)], ids=["sync", "async"])
def test_form_kwargs_naming_the_shapes_is_handed_no_seed(entry: Callable[..., Any]) -> None:
    """The shapes seed is the pool's."""
    handed: list[Any] = []

    def form_kwargs(*, shapes: Any = _NOT_HANDED) -> dict[str, Any]:
        handed.append(shapes)
        return {}

    spec = ServiceSpec(
        service=lambda *, title: title,
        permissions=[Unrestricted()],
        validator=FormValidator(_Named, form_kwargs=form_kwargs),
        shapes=Parameters.of(Parameter("query", "string")),
    )
    result = entry(
        spec,
        principal=User.objects.create_user(username="ada"),
        arguments={"title": "t", "query": "name"},
    )
    assert result.value == "t"
    assert dict(result.context.shapes) == {"query": "name"}
    assert handed == [_NOT_HANDED]


def test_unsendable_is_empty_since_every_required_field_is_a_parameter() -> None:
    validator = FormValidator(Everything)

    required = validator.parameters().get("count")
    assert required is not None
    assert required.required
    assert validator.unsendable == frozenset()


class _Entry(forms.Form):
    prefix = "entry"

    title = forms.CharField()


class _Underscored(_Entry):
    # An override Django invites, which the data keys must follow.
    def add_prefix(self, field_name: str) -> str:
        return f"{self.prefix}_{field_name}" if self.prefix else field_name


class _PrefixedBook(BookForm):
    prefix = "book"


class _PrefixedDocument(_DocumentForm):
    prefix = "doc"


class TestAPrefixedForm:
    """A form class that sets a ``prefix`` reads every field under the prefixed name."""

    def test_a_filled_prefixed_form_cleans_what_it_was_sent(self) -> None:
        assert FormValidator(_Entry).validate({"title": "Notes"}, CONTEXT) == {"title": "Notes"}

    def test_an_add_prefix_override_names_the_keys(self) -> None:
        assert FormValidator(_Underscored).validate({"title": "Notes"}, CONTEXT) == {
            "title": "Notes"
        }

    def test_a_prefix_handed_through_form_kwargs_is_read_too(self) -> None:
        validator = FormValidator(_Entry, form_kwargs=lambda: {"prefix": "other"})

        assert validator.validate({"title": "Notes"}, CONTEXT) == {"title": "Notes"}

    def test_an_empty_prefix_handed_through_form_kwargs_turns_it_off(self) -> None:
        validator = FormValidator(_Entry, form_kwargs=lambda: {"prefix": ""})

        assert validator.validate({"title": "Notes"}, CONTEXT) == {"title": "Notes"}

    def test_the_parameters_keep_the_field_names(self) -> None:
        assert [p.name for p in FormValidator(_Entry).parameters()] == ["title"]

    @pytest.mark.django_db
    def test_a_filled_prefixed_model_form_commits(self) -> None:
        author = Author.objects.create(name="Ada")
        spec = ServiceSpec(
            service=lambda *, author, title, price, status: Book.objects.create(
                author=author, title=title, price=price, status=status
            ),
            permissions=[Unrestricted()],
            validator=FormValidator(_PrefixedBook),
        )

        result = dispatch(
            spec,
            principal=None,
            arguments={"author": author.pk, "title": "Notes", "price": "9.50", "status": "draft"},
        )

        book = Book.objects.get()
        assert (result.value, book.title, book.author) == (book, "Notes", author)

    @pytest.mark.django_db
    def test_a_prefixed_form_reads_its_upload_and_its_clear_checkbox(self, media: str) -> None:
        row = _stored()
        validator = FormValidator(_PrefixedDocument)
        upload = SimpleUploadedFile("new.txt", b"new")

        uploaded = validator.validate({"title": "Notes", "attachment": upload}, _row(row))
        cleared = validator.validate({"title": "Notes", "attachment-clear": True}, _row(row))

        assert uploaded["attachment"] is upload
        assert cleared["attachment"] is False


class _Line(forms.Form):
    title = forms.CharField()
    count = forms.IntegerField(required=False, initial=1)


class _Lines(forms.BaseFormSet):
    def clean(self) -> None:
        titles = [form.cleaned_data.get("title") for form in self.forms]
        if len(titles) != len(set(titles)):
            raise ValidationError("Each title once.", code="repeated")


_LineSet = forms.formset_factory(_Line, formset=_Lines)
_DeletableLineSet = forms.formset_factory(_Line, can_delete=True)
_EditionSet = forms.modelformset_factory(Edition, fields=("book", "number"), can_delete=True)
_BookSet = forms.modelformset_factory(Book, fields=("title", "price", "author"))


def _many(
    validator: FormValidator, rows: list[dict[str, Any]], context: ValidationContext = CONTEXT
) -> Any:
    return validator.validated_many(dict(enumerate(rows)), context, many_argument="items")


def _many_refusal(
    validator: FormValidator, rows: Mapping[int, dict[str, Any]], context: ValidationContext
) -> Any:
    with pytest.raises(InvalidArguments) as caught:
        validator.validated_many(rows, context, many_argument="items")
    return caught.value.detail


_NOT_A_CHOICE = "Select a valid choice. That choice is not one of the available choices."


def _collection(queryset: QuerySet[Any]) -> ValidationContext:
    return ValidationContext(None, queryset, resolved={"collection": queryset})


class TestAFormsetConstruction:
    def test_a_formset_class_is_kept(self) -> None:
        assert FormValidator(_Line, formset_class=_LineSet).formset_class is _LineSet
        assert FormValidator(_Line).formset_class is None

    def test_anything_but_a_formset_class_is_refused(self) -> None:
        with pytest.raises(ImproperlyConfigured, match="takes a Django formset class"):
            FormValidator(_Line, formset_class=_Line)  # ty: ignore[invalid-argument-type]
        with pytest.raises(ImproperlyConfigured, match="takes a Django formset class"):
            FormValidator(_Line, formset_class=object())  # ty: ignore[invalid-argument-type]

    def test_a_formset_over_another_form_is_refused(self) -> None:
        with pytest.raises(
            ImproperlyConfigured, match=r"_LineFormSet\.form is _Line, not _Profile"
        ):
            FormValidator(_Profile, formset_class=_LineSet)

    def test_an_inline_formset_is_refused(self) -> None:
        inline = forms.inlineformset_factory(Book, Edition, fields=("number",))
        with pytest.raises(ImproperlyConfigured, match="an inline formset"):
            FormValidator(inline.form, formset_class=inline)

    def test_a_formset_that_orders_is_refused(self) -> None:
        ordered = forms.formset_factory(_Line, can_order=True)
        with pytest.raises(ImproperlyConfigured, match="can_order"):
            FormValidator(_Line, formset_class=ordered)

    def test_a_field_named_as_a_field_the_formset_adds_is_refused(self) -> None:
        class Deleting(forms.Form):
            DELETE = forms.CharField()

        deletable = forms.formset_factory(Deleting, can_delete=True)
        with pytest.raises(ImproperlyConfigured, match="'DELETE'"):
            FormValidator(Deleting, formset_class=deletable)
        keyed = forms.modelformset_factory(Book, fields=("title",))

        class Keyed(keyed.form):  # ty: ignore[unsupported-base]
            id = forms.IntegerField()

        keyed_set = forms.modelformset_factory(Book, form=Keyed)
        with pytest.raises(ImproperlyConfigured, match="'id'"):
            FormValidator(keyed_set.form, formset_class=keyed_set)

    def test_a_formset_takes_no_partial_call(self) -> None:
        assert FormValidator(_Line).supports_partial is True
        validator = FormValidator(_Line, formset_class=_LineSet)
        assert validator.supports_partial is False
        with pytest.raises(ImproperlyConfigured, match="partial"):
            _many(validator, [{"title": "a"}], ValidationContext(None, partial=True))
        with pytest.raises(ImproperlyConfigured, match="partial=True"):
            ServiceSpec(
                service=lambda **kwargs: None,
                permissions=[Unrestricted()],
                many=True,
                partial=True,
                validator=validator,
            )


class TestAFormsetParameters:
    def test_a_plain_formset_adds_nothing(self) -> None:
        names = [p.name for p in FormValidator(_Line, formset_class=_LineSet).parameters()]
        assert names == ["title", "count"]

    def test_no_marker_where_no_form_could_carry_it(self) -> None:
        # Every form of a plain formset is an extra one, and can_delete_extra=False gives none.
        kept = forms.formset_factory(_Line, can_delete=True, can_delete_extra=False)
        assert FormValidator(_Line, formset_class=kept).parameters().get("DELETE") is None
        existing = forms.modelformset_factory(
            Edition, fields=("number",), can_delete=True, can_delete_extra=False
        )
        validator = FormValidator(existing.form, formset_class=existing)
        assert validator.parameters().get("DELETE") == Parameter("DELETE", "boolean")

    def test_can_delete_declares_the_marker(self) -> None:
        declared = FormValidator(_Line, formset_class=_DeletableLineSet).parameters()
        assert [p.name for p in declared] == ["title", "count", "DELETE"]
        assert declared.get("DELETE") == Parameter("DELETE", "boolean")

    def test_a_model_formset_declares_the_key_then_the_marker(self) -> None:
        declared = FormValidator(_EditionSet.form, formset_class=_EditionSet).parameters()
        assert [p.name for p in declared] == ["book", "number", "id", "DELETE"]
        assert declared.get("id") == Parameter("id", "integer", required=False, nullable=True)
        assert [p.name for p in FormValidator(_BookSet.form, formset_class=_BookSet).parameters()][
            -1
        ] == "id"


class TestAFormset:
    def test_without_a_formset_class_each_row_is_its_own_form(self) -> None:
        # Two equal titles pass: only a formset's clean() sees the set.
        validated = _many(FormValidator(_Line), [{"title": "a"}, {"title": "a"}])
        assert validated.values == {"items": [{"title": "a", "count": None}] * 2}
        assert validated.pool == {}

    def test_every_row_is_bound_into_one_formset_put_in_the_pool(self) -> None:
        validated = _many(
            FormValidator(_Line, formset_class=_LineSet), [{"title": "a"}, {"title": "b"}]
        )
        rows = [{"title": "a", "count": None}, {"title": "b", "count": None}]
        assert validated.values == {"items": rows}
        assert validated.data == rows
        formset = validated.pool["formset"]
        assert isinstance(formset, _LineSet)
        assert formset.data.getlist("form-1-title") == ["b"]

    def test_the_formsets_clean_answers_as_the_lists_non_field_errors(self) -> None:
        validator = FormValidator(_Line, formset_class=_LineSet)
        detail = _many_refusal(validator, {0: {"title": "a"}, 1: {"title": "a"}}, CONTEXT)
        assert coded(detail) == {"non_field_errors": [("Each title once.", "repeated")]}

    def test_a_row_refusal_keeps_the_callers_index(self) -> None:
        validator = FormValidator(_Line, formset_class=_LineSet)
        detail = _many_refusal(validator, {2: {"title": "a"}, 5: {"count": "x"}}, CONTEXT)
        assert detail == {5: {"title": [REQUIRED], "count": ["Enter a whole number."]}}

    def test_a_row_equal_to_the_initials_is_still_validated(self) -> None:
        validator = FormValidator(_Line, formset_class=_LineSet)
        assert _many_refusal(validator, {0: {"count": 1}}, CONTEXT) == {0: {"title": [REQUIRED]}}

    def test_a_deleted_row_is_not_validated_and_keeps_its_marker(self) -> None:
        validator = FormValidator(_Line, formset_class=_DeletableLineSet)
        validated = _many(validator, [{"title": "a"}, {"count": "x", "DELETE": True}])
        assert validated.values["items"] == [
            {"title": "a", "count": None, "DELETE": False},
            {"DELETE": True},
        ]

    def test_form_kwargs_is_called_once_for_the_set(self) -> None:
        calls: list[None] = []

        def kwargs() -> dict[str, Any]:
            calls.append(None)
            return {"label_suffix": ";"}

        validator = FormValidator(_Line, form_kwargs=kwargs, formset_class=_LineSet)
        formset = _many(validator, [{"title": "a"}, {"title": "b"}]).pool["formset"]
        assert calls == [None]
        assert [form.label_suffix for form in formset.forms] == [";", ";"]

    @pytest.mark.parametrize("keyword", ["prefix", "empty_permitted"])
    def test_form_kwargs_returning_a_prefix_is_refused(self, keyword: str) -> None:
        validator = FormValidator(_Line, form_kwargs=lambda: {keyword: "p"}, formset_class=_LineSet)
        with pytest.raises(ImproperlyConfigured, match=f"'{keyword}'"):
            _many(validator, [{"title": "a"}])

    def test_a_formsets_own_prefix_spells_the_rows(self) -> None:
        class Prefixed(_Lines):
            @classmethod
            def get_default_prefix(cls) -> str:
                return "line"

        prefixed = forms.formset_factory(_Line, formset=Prefixed)
        formset = _many(FormValidator(_Line, formset_class=prefixed), [{"title": "a"}]).pool[
            "formset"
        ]
        assert formset.data.getlist("line-0-title") == ["a"]

    def test_a_file_and_its_clear_checkbox_are_keyed_per_row(self) -> None:
        uploads = forms.formset_factory(_DocumentForm)
        upload = SimpleUploadedFile("scan.txt", b"x")
        validated = _many(
            FormValidator(_DocumentForm, formset_class=uploads),
            [{"title": "t", "scan": upload, "attachment-clear": True}],
        )
        assert validated.values["items"][0]["scan"] is upload
        assert validated.values["items"][0]["attachment"] is False
        assert validated.pool["formset"].files.getlist("form-0-scan") == [upload]

    def test_a_too_long_set_is_refused_by_the_formset(self) -> None:
        capped = forms.formset_factory(_Line, max_num=1, validate_max=True)
        detail = _many_refusal(
            FormValidator(_Line, formset_class=capped),
            {0: {"title": "a"}, 1: {"title": "b"}},
            CONTEXT,
        )
        assert coded(detail) == {
            "non_field_errors": [("Please submit at most 1 form.", "too_many_forms")]
        }

    def test_a_formset_refusal_reaches_the_caller_through_dispatch(self) -> None:
        spec = ServiceSpec(
            service=lambda items: items,
            permissions=[Unrestricted()],
            many=True,
            validator=FormValidator(_Line, formset_class=_LineSet),
        )
        with pytest.raises(InvalidArguments) as caught:
            dispatch(spec, principal=None, arguments={"items": [{"title": "a"}, {"title": "a"}]})
        assert caught.value.detail == {"items": {"non_field_errors": ["Each title once."]}}


@pytest.mark.django_db
class TestAModelFormset:
    @pytest.fixture
    def book(self) -> Book:
        author = Author.objects.create(name="Ada")
        return Book.objects.create(author=author, title="Notes", price=Decimal("9.99"))

    def test_a_model_formset_needs_a_collection_target(self, book: Book) -> None:
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        for target in (None, book, Book.objects.all()):
            with pytest.raises(ImproperlyConfigured, match="collection of Edition rows"):
                _many(validator, [{"book": book.pk, "number": 1}], ValidationContext(None, target))

    def test_an_unchanged_unique_row_is_not_its_own_duplicate(self, book: Book) -> None:
        edition = Edition.objects.create(book=book, number=1)
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        rows = [{"id": edition.pk, "book": book.pk, "number": 1}]
        validated = _many(validator, rows, _collection(Edition.objects.all()))
        assert validated.values["items"] == [
            {"book": book, "number": 1, "id": edition, "DELETE": False}
        ]

    def test_a_new_row_colliding_with_an_existing_one_is_refused(self, book: Book) -> None:
        Edition.objects.create(book=book, number=1)
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        detail = _many_refusal(
            validator, {0: {"book": book.pk, "number": 1}}, _collection(Edition.objects.all())
        )
        assert list(detail) == [0]

    def test_rows_with_a_key_go_first_and_answer_under_the_callers_index(self, book: Book) -> None:
        first = Edition.objects.create(book=book, number=1)
        second = Edition.objects.create(book=book, number=2)
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        rows = {
            0: {"book": book.pk, "number": 3},
            1: {"id": second.pk, "book": book.pk, "number": "x"},
            3: {"id": first.pk, "book": book.pk, "number": 1},
            4: {"book": book.pk},
        }
        detail = _many_refusal(validator, rows, _collection(Edition.objects.all()))
        assert detail == {1: {"number": ["Enter a whole number."]}, 4: {"number": [REQUIRED]}}
        del rows[1], rows[4]
        validated = validator.validated_many(
            rows, _collection(Edition.objects.all()), many_argument="items"
        )
        assert [row["id"] for row in validated.values["items"]] == [None, first]
        formset = validated.pool["formset"]
        assert formset.initial_form_count() == 1
        assert formset.forms[0].instance.pk == first.pk

    def test_a_key_outside_the_collection_is_refused(self, book: Book) -> None:
        inside = Edition.objects.create(book=book, number=1)
        outside = Edition.objects.create(book=book, number=2)
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        context = _collection(Edition.objects.filter(pk=inside.pk))
        for marker in (False, True):
            row = {"id": outside.pk, "book": book.pk, "number": 5, "DELETE": marker}
            detail = _many_refusal(validator, {0: row}, context)
            assert coded(detail) == {0: {"id": [(_NOT_A_CHOICE, "invalid_choice")]}}
        assert Edition.objects.get(pk=outside.pk).number == 2

    def test_a_deleted_existing_row_comes_back_with_its_key(self, book: Book) -> None:
        edition = Edition.objects.create(book=book, number=1)
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        rows = [{"id": edition.pk, "book": book.pk, "number": "x", "DELETE": True}]
        validated = _many(validator, rows, _collection(Edition.objects.all()))
        assert validated.values["items"] == [{"book": book, "id": edition, "DELETE": True}]

    def test_one_key_sent_twice_is_refused(self, book: Book) -> None:
        edition = Edition.objects.create(book=book, number=1)
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        rows = {
            0: {"id": edition.pk, "book": book.pk, "number": 1},
            1: {"id": edition.pk, "book": book.pk, "number": 2},
        }
        detail = _many_refusal(validator, rows, _collection(Edition.objects.all()))
        assert coded(detail) == {
            "non_field_errors": [("Please correct the duplicate data for id.", "unique")]
        }

    def test_the_services_collection_is_left_as_it_was(self, book: Book) -> None:
        edition = Edition.objects.create(book=book, number=1)
        # Ordered, so Django's formset would read the very rows this cache holds.
        collection = Edition.objects.order_by("pk")
        rows = list(collection)
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        _many(
            validator, [{"id": edition.pk, "book": book.pk, "number": 7}], _collection(collection)
        )
        assert [row.number for row in collection] == [1]
        assert rows[0].number == 1

    @pytest.mark.usefixtures("unstated_ranges")
    def test_a_value_past_its_column_is_refused_before_a_constraint_queries(
        self, book: Book
    ) -> None:
        validator = FormValidator(_EditionSet.form, formset_class=_EditionSet)
        rows = {0: {"book": book.pk, "number": _BEYOND_THE_COLUMN}}
        detail = _many_refusal(validator, rows, _collection(Edition.objects.all()))
        assert coded(detail) == {0: {"number": _PAST_THE_COLUMN}}


@pytest.mark.django_db
class TestAModelFormsetThroughDispatch:
    @staticmethod
    def _spec(book: Book | None) -> ServiceSpec:
        listing = SelectorSpec(
            kind=SelectorKind.LIST, selector=lambda: Edition.objects.filter(book=book)
        )
        return ServiceSpec(
            service=lambda items, collection: (items, collection),
            permissions=[Unrestricted()],
            many=True,
            validator=FormValidator(_EditionSet.form, formset_class=_EditionSet),
            **({"collection_selector_spec": listing} if book is not None else {}),
        )

    def test_the_rows_edit_the_set_the_selector_resolves(self) -> None:
        author = Author.objects.create(name="Ada")
        book = Book.objects.create(author=author, title="Notes", price=Decimal("9.99"))
        other = Book.objects.create(author=author, title="Other", price=Decimal("1.00"))
        kept = Edition.objects.create(book=book, number=1)
        elsewhere = Edition.objects.create(book=other, number=1)
        spec = self._spec(book)
        with pytest.raises(InvalidArguments) as caught:
            dispatch(
                spec,
                principal=None,
                arguments={"items": [{"book": book.pk, "number": 2, "id": elsewhere.pk}]},
            )
        assert coded(caught.value.detail) == {
            "items": {0: {"id": [(_NOT_A_CHOICE, "invalid_choice")]}}
        }
        rows = [{"book": book.pk, "number": 2}, {"id": kept.pk, "book": book.pk, "number": 1}]
        items, collection = dispatch(spec, principal=None, arguments={"items": rows}).value
        assert items == [
            {"book": book, "number": 2, "id": None, "DELETE": False},
            {"book": book, "number": 1, "id": kept, "DELETE": False},
        ]
        assert list(collection) == [kept]

    def test_a_formset_on_a_spec_that_is_not_many_is_refused_at_the_call(self) -> None:
        book = Book.objects.create(author=Author.objects.create(name="Ada"), title="N", price=1)
        spec = ServiceSpec(
            service=lambda book, number: (book, number),
            permissions=[Unrestricted()],
            validator=FormValidator(_EditionSet.form, formset_class=_EditionSet),
        )
        with pytest.raises(ImproperlyConfigured, match="validates a many call's rows"):
            dispatch(spec, principal=None, arguments={"book": book.pk, "number": 3, "DELETE": True})

    def test_a_spec_with_no_collection_is_refused_at_the_call(self) -> None:
        book = Book.objects.create(author=Author.objects.create(name="Ada"), title="N", price=1)
        rows = [{"book": book.pk, "number": 1}]
        with pytest.raises(ImproperlyConfigured, match="collection of Edition rows"):
            dispatch(self._spec(None), principal=None, arguments={"items": rows})

    def test_the_service_may_ask_for_the_bound_formset(self) -> None:
        book = Book.objects.create(author=Author.objects.create(name="Ada"), title="N", price=1)
        spec = ServiceSpec(
            service=lambda formset: formset,
            permissions=[Unrestricted()],
            many=True,
            validator=FormValidator(_EditionSet.form, formset_class=_EditionSet),
            collection_selector_spec=SelectorSpec(
                kind=SelectorKind.LIST, selector=lambda: Edition.objects.filter(book=book)
            ),
        )
        rows = [{"book": book.pk, "number": 1}]
        formset = dispatch(spec, principal=None, arguments={"items": rows}).value
        assert isinstance(formset, _EditionSet)
        assert formset.is_bound


_PROJECT_RULES = "tests.schema.utils.PROJECT_RULES"


class _Order(forms.Form):
    code = LooseIntegerField()


def _rules(*fields: tuple[type, dict[str, Any]]) -> JsonSchemaRegistry:
    return JsonSchemaRegistry(fields=fields)


def _of(parameters: Parameters, name: str) -> Parameter:
    found = parameters.get(name)
    assert found is not None
    return found


def _order_spec(validator: FormValidator) -> ServiceSpec:
    return ServiceSpec(
        service=lambda **kwargs: None, permissions=[Unrestricted()], validator=validator
    )


class TestAFieldTypeCanBeDeclaredByARule:
    """A registered rule types a field before the adapter's own table does."""

    def test_with_no_rule_an_integer_subclass_is_an_integer(self) -> None:
        assert _of(FormValidator(_Order).parameters(), "code").type == "integer"

    def test_the_project_s_rule_types_the_field_of_a_seat_with_no_registry(self) -> None:
        validator = FormValidator(_Order)
        with override_settings(SERVICE_SPECS_FIELD_SCHEMA_REGISTRY=_PROJECT_RULES):
            parameters = validator.parameters()
        assert parameters_schema(parameters)["properties"]["code"] == {"type": "string"}

    def test_a_string_reaches_the_form_past_the_shape_check(self) -> None:
        spec = _order_spec(FormValidator(_Order))
        with override_settings(SERVICE_SPECS_FIELD_SCHEMA_REGISTRY=_PROJECT_RULES):
            assert bind_arguments(spec, {"code": "AB-12"}, principal=None) == {"code": "AB-12"}

    def test_override_settings_reaches_a_spec_built_before_it_and_leaves_with_it(self) -> None:
        spec = _order_spec(FormValidator(_Order))
        assert _of(spec.parameters(), "code").type == "integer"
        with override_settings(SERVICE_SPECS_FIELD_SCHEMA_REGISTRY=_PROJECT_RULES):
            assert _of(spec.parameters(), "code").type == "string"
        assert _of(spec.parameters(), "code").type == "integer"

    def test_the_seat_s_rule_wins_over_the_project_s_for_one_type(self) -> None:
        validator = FormValidator(
            _Order, json_schema_registry=_rules((LooseIntegerField, {"type": "number"}))
        )
        with override_settings(SERVICE_SPECS_FIELD_SCHEMA_REGISTRY=_PROJECT_RULES):
            assert _of(validator.parameters(), "code").type == "number"

    def test_the_project_answers_a_type_the_seat_names_no_rule_for(self) -> None:
        validator = FormValidator(
            _Order, json_schema_registry=_rules((forms.DateField, {"type": "number"}))
        )
        with override_settings(SERVICE_SPECS_FIELD_SCHEMA_REGISTRY=_PROJECT_RULES):
            assert _of(validator.parameters(), "code").type == "string"

    def test_a_seat_that_opts_out_sees_no_project_rule(self) -> None:
        validator = FormValidator(_Order, project_registry=False)
        with override_settings(SERVICE_SPECS_FIELD_SCHEMA_REGISTRY=_PROJECT_RULES):
            assert _of(validator.parameters(), "code").type == "integer"

    def test_a_seat_s_rule_overrides_the_adapter_s_table(self) -> None:
        validator = FormValidator(
            Everything, json_schema_registry=_rules((forms.DateField, {"type": "integer"}))
        )
        parameters = validator.parameters()
        assert (_of(parameters, "on").type, _of(parameters, "on").format) == ("integer", None)
        assert _of(parameters, "at").format == "date-time"

    def test_the_field_states_required_and_help_and_the_fragment_the_rest(self) -> None:
        form_class = type(
            "Coded",
            (forms.Form,),
            {
                "code": LooseIntegerField(required=False, help_text="The code."),
                "other": LooseIntegerField(),
            },
        )
        fragment = {"type": ["string", "null"], "description": "A code.", "pattern": "^A"}
        parameters = FormValidator(
            form_class, json_schema_registry=_rules((LooseIntegerField, fragment))
        ).parameters()
        code, other = _of(parameters, "code"), _of(parameters, "other")
        assert (code.type, code.required, code.nullable, code.help) == (
            "string",
            False,
            True,
            "The code.",
        )
        assert (other.required, other.nullable, other.help) == (True, True, "A code.")
        assert other.json_schema_extra == {"pattern": "^A"}

    def test_an_optional_field_a_rule_types_is_nullable(self) -> None:
        form_class = type("Coded", (forms.Form,), {"code": LooseIntegerField(required=False)})
        rules = _rules((LooseIntegerField, {"type": "string"}))
        code = _of(FormValidator(form_class, json_schema_registry=rules).parameters(), "code")
        assert (code.type, code.required, code.nullable) == ("string", False, True)

    def test_the_table_builds_a_field_s_parameter_once_not_per_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        built: list[str] = []
        real = form_validator_module._parameter

        def counting(name: str, field: forms.Field, *, where: str) -> Parameter:
            built.append(name)
            return real(name, field, where=where)

        monkeypatch.setattr(form_validator_module, "_parameter", counting)
        validator = FormValidator(_Order)
        for _ in range(3):
            validator.parameters()
        assert built == ["code"]

    def test_a_field_the_table_has_no_row_for_is_declared_by_a_rule(self) -> None:
        form_class = type("Located", (forms.Form,), {"at": Point()})
        with override_settings(SERVICE_SPECS_FIELD_SCHEMA_REGISTRY=_PROJECT_RULES):
            validator = FormValidator(form_class)
            assert _of(validator.parameters(), "at").type == "string"
        with pytest.raises(ImproperlyConfigured, match=r"Located\.at: a Point is not a field"):
            validator.parameters()

    def test_construction_reads_no_rule_for_a_field_the_table_declares(self) -> None:
        # A setting that would be refused where it is read: construction never reads it.
        with override_settings(SERVICE_SPECS_FIELD_SCHEMA_REGISTRY=7):
            validator = FormValidator(Everything)
            with pytest.raises(ImproperlyConfigured, match="SERVICE_SPECS_FIELD_SCHEMA_REGISTRY"):
                validator.parameters()

    def test_a_field_the_table_has_no_row_for_is_refused_with_no_rule(self) -> None:
        form_class = type("Located", (forms.Form,), {"at": Point()})
        with pytest.raises(ImproperlyConfigured, match=r"Located\.at: a Point is not a field"):
            FormValidator(form_class)

    def test_a_refused_field_stays_refused_whatever_the_rules_say(self) -> None:
        form_class = type("Loose", (forms.Form,), {"blob": forms.JSONField()})
        rules = _rules((forms.JSONField, {"type": "object"}))
        with pytest.raises(ImproperlyConfigured, match=r"Loose\.blob: a JSONField takes any"):
            FormValidator(form_class, json_schema_registry=rules)

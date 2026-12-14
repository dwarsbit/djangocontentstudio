"""
Fields of popular third-party packages: django-money's MoneyField,
django-countries' CountryField and django-taggit's TaggableManager.

None of the packages is a dependency: each one is imported on first use,
and every helper answers False (or None) when it is not installed.

- A MoneyField reaches the admin as {"amount": "12.50", "currency":
  "EUR"}, so its widget, format, history and conflicts treat the amount
  and its currency as one value. djmoney keeps the currency in a column
  of its own (price_currency), which the admin never shows apart.
- A CountryField is a choice of country codes; with multiple=True it is
  a list of them.
- A TaggableManager is a list of tag names, saved with the manager's
  set() after the object.
"""

from decimal import Decimal, InvalidOperation
from functools import cache
from typing import Any, Optional

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers


@cache
def _money():
    try:
        from djmoney.models.fields import MoneyField
        from djmoney.money import Money
    except ImportError:
        return None

    return MoneyField, Money


@cache
def _countries():
    try:
        from django_countries.fields import CountryField
    except ImportError:
        return None

    return CountryField


@cache
def _taggit():
    try:
        from taggit.managers import TaggableManager
    except ImportError:
        return None

    return TaggableManager


def is_money_field(field) -> bool:
    money = _money()
    return money is not None and isinstance(field, money[0])


def is_country_field(field) -> bool:
    country_field = _countries()
    return country_field is not None and isinstance(field, country_field)


def is_multiple_country_field(field) -> bool:
    return is_country_field(field) and bool(getattr(field, "multiple", False))


def is_taggable_manager(field) -> bool:
    manager = _taggit()
    return manager is not None and isinstance(field, manager)


def taggable_managers(model) -> list:
    """The model's TaggableManager fields."""
    if _taggit() is None:
        return []

    return [field for field in model._meta.many_to_many if is_taggable_manager(field)]


###
# django-money
###


def currency_field_name(field) -> str:
    """The name of the column a MoneyField keeps its currency in."""
    from djmoney.utils import get_currency_field_name

    return get_currency_field_name(field.name, field)


def currency_field_names(model) -> set[str]:
    """The currency columns of the model's MoneyFields."""
    if _money() is None:
        return set()

    return {
        currency_field_name(field)
        for field in model._meta.concrete_fields
        if is_money_field(field)
    }


def currency_codes(field) -> list[str]:
    """The currencies a MoneyField allows, as ISO codes, in its order."""
    return [str(code) for code, _label in field.currency_choices]


def default_currency(field) -> Optional[str]:
    currency = getattr(field, "default_currency", None)

    if currency is None:
        return None

    return str(getattr(currency, "code", currency))


def money_info(field) -> dict[str, Any]:
    """What the admin needs to edit a MoneyField: its currencies."""
    return {
        "currencies": [
            [str(code), str(label)] for code, label in field.currency_choices
        ],
        "default_currency": default_currency(field),
        "decimal_places": field.decimal_places,
    }


def parse_money_text(text: str) -> dict[str, Any]:
    """
    An import cell as {"amount", "currency"}: "12.50", "EUR 12.50" or
    "12.50 EUR". A currency sign (€ 12.50) is not read.
    """
    parts = text.replace(" ", " ").split()

    if len(parts) == 2:
        if parts[0].isalpha():
            return {"currency": parts[0].upper(), "amount": parts[1]}
        if parts[1].isalpha():
            return {"amount": parts[0], "currency": parts[1].upper()}

    return {"amount": text.strip()}


class MoneySerializerField(serializers.Field):
    """
    A django-money MoneyField as {"amount": "12.50", "currency": "EUR"},
    None without an amount. The currency must be one of the field's
    currency_choices; left out, it is the field's default currency.
    """

    default_error_messages = {
        "invalid": _("Enter an amount."),
        "invalid_currency": _("Choose a currency from the list."),
    }

    def __init__(self, model_field, **kwargs):
        self.model_field = model_field
        super().__init__(**kwargs)
        self.amount_field = serializers.DecimalField(
            max_digits=model_field.max_digits,
            decimal_places=model_field.decimal_places,
        )
        self.amount_field.bind(field_name="", parent=self)

    def to_representation(self, value):
        money = _money()

        if value is None or money is None:
            return None

        if isinstance(value, money[1]):
            amount, currency = value.amount, str(value.currency)
        else:
            amount, currency = value, default_currency(self.model_field)

        if amount is None:
            return None

        return {
            "amount": self.amount_field.to_representation(amount),
            "currency": currency,
        }

    def to_internal_value(self, data):
        if isinstance(data, str):
            data = parse_money_text(data) if data.strip() else None

        if data is None:
            if self.allow_null:
                return None
            self.fail("required")

        if not isinstance(data, dict):
            self.fail("invalid")

        amount = data.get("amount")

        if amount is None or amount == "":
            if self.allow_null:
                return None
            self.fail("required")

        try:
            amount = self.amount_field.run_validation(amount)
        except serializers.ValidationError as error:
            raise serializers.ValidationError(error.detail)

        currency = data.get("currency") or default_currency(self.model_field)

        if not isinstance(currency, str) or currency not in currency_codes(
            self.model_field
        ):
            self.fail("invalid_currency")

        return _money()[1](amount, currency)


def money_display(value) -> Optional[str]:
    """A Money value as "EUR 12.50", for exports."""
    money = _money()

    if value is None or money is None or not isinstance(value, money[1]):
        return None if value is None else str(value)

    return f"{value.currency} {value.amount}"


def money_amount(value) -> Optional[Decimal]:
    money = _money()

    if money is not None and isinstance(value, money[1]):
        return value.amount

    try:
        return None if value is None else Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return None


###
# django-countries
###


def country_codes(value) -> list[str]:
    """A CountryField's value as a list of codes (one, or none, without multiple)."""
    if value is None:
        return []

    # multiple=True gives a list of Country objects (its own list type).
    if not isinstance(value, str) and hasattr(value, "__iter__"):
        return [str(getattr(item, "code", item)) for item in value if item]

    code = str(getattr(value, "code", value) or "")

    return [code] if code else []


class CountrySerializerField(serializers.ChoiceField):
    """A django-countries CountryField as its country code ("" for none)."""

    def to_representation(self, value):
        codes = country_codes(value)
        return codes[0] if codes else ""


class MultipleCountrySerializerField(serializers.Field):
    """
    A CountryField(multiple=True) as a list of country codes. An import
    cell may hold the codes or the names, comma separated.
    """

    default_error_messages = {
        "invalid": _("Choose countries from the list."),
        "invalid_choice": _('"{input}" is not a country in the list.'),
        "empty": _("Choose at least one country."),
    }

    def __init__(self, model_field, **kwargs):
        self.model_field = model_field
        super().__init__(**kwargs)

    def choices(self) -> dict[str, str]:
        return {str(code): str(name) for code, name in self.model_field.choices}

    def to_representation(self, value):
        return country_codes(value)

    def to_internal_value(self, data):
        if isinstance(data, str):
            data = [part.strip() for part in data.split(",") if part.strip()]

        if not isinstance(data, (list, tuple)):
            self.fail("invalid")

        choices = self.choices()
        by_name = {name.casefold(): code for code, name in choices.items()}
        codes = []

        for item in data:
            if not isinstance(item, str):
                self.fail("invalid")

            code = item.strip().upper()

            if code not in choices:
                code = by_name.get(item.strip().casefold())

            if code is None:
                self.fail("invalid_choice", input=item)

            if code not in codes:
                codes.append(code)

        if not codes and self.required and not self.model_field.blank:
            self.fail("empty")

        return codes


###
# django-taggit
###


def clean_tags(names) -> list[str]:
    """Tag names trimmed, without empty ones and duplicates, in order."""
    tags: list[str] = []

    for name in names:
        name = str(name).strip()

        if name and name not in tags:
            tags.append(name)

    return tags


class TagListSerializerField(serializers.Field):
    """
    A django-taggit TaggableManager as a list of tag names, sorted. An
    import cell may hold them comma separated. The names are saved
    with the manager's set() once the object is saved.
    """

    default_error_messages = {
        "invalid": _("Enter tags as a list of names."),
        "empty": _("Add at least one tag."),
    }

    def __init__(self, model_field, **kwargs):
        self.model_field = model_field
        kwargs.setdefault("required", False)
        super().__init__(**kwargs)

    def get_attribute(self, instance):
        if instance.pk is None:
            return []

        return getattr(instance, self.source_attrs[0]).all()

    def to_representation(self, value):
        return sorted({tag.name for tag in value}, key=str.casefold)

    def to_internal_value(self, data):
        if isinstance(data, str):
            data = data.split(",")

        if not isinstance(data, (list, tuple)) or not all(
            isinstance(name, str) for name in data
        ):
            self.fail("invalid")

        tags = clean_tags(data)

        if not tags and not self.model_field.blank:
            self.fail("empty")

        return tags

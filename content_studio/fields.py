import datetime
import re

import jsonschema
from django.core.validators import RegexValidator
from django.db import models
from django.utils.module_loading import import_string
from django.utils.translation import gettext_lazy as _

from .colors import normalize_color
from .sanitizers import get_default_sanitizer
from .validators import (
    ChoiceOptionsValidator,
    ColorValidator,
    JSONSchemaValidator,
    check_color_options,
)

__all__ = [
    "ColorField",
    "FlexField",
    "HTMLField",
    "HashTagField",
    "MonthField",
    "MultipleChoiceField",
    "TagField",
    "URLPathField",
]


class HTMLField(models.TextField):
    description = "A field for HTML content, sanitized on save."

    def __init__(self, *args, sanitizer=None, **kwargs):
        """
        `sanitizer` is a callable (str -> str) or a dotted import path to
        one, and replaces the default sanitizer for this field. Use a
        module-level function so migrations can serialize it. `None`
        resolves lazily: the CONTENT_STUDIO["HTML_SANITIZER"] setting first,
        then the built-in allowlist sanitizer.
        """
        self.sanitizer = sanitizer

        super().__init__(*args, **kwargs)

    def get_sanitizer(self):
        if callable(self.sanitizer):
            return self.sanitizer

        if isinstance(self.sanitizer, str):
            return import_string(self.sanitizer)

        return get_default_sanitizer()

    def pre_save(self, model_instance, add):
        value = super().pre_save(model_instance, add)

        if value and isinstance(value, str):
            value = self.get_sanitizer()(value)

            setattr(model_instance, self.attname, value)

        return value

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()

        if self.sanitizer is not None:
            kwargs["sanitizer"] = self.sanitizer

        return name, path, args, kwargs


class FlexField(models.JSONField):
    description = "A JSON field with automatic validation against a schema."

    json_schema = None

    def __init__(self, schema, *args, **kwargs):
        if not schema:
            raise ValueError("The schema parameter is required.")

        try:
            jsonschema.validators.validator_for(schema).check_schema(schema)
        except jsonschema.SchemaError:
            raise ValueError("Not a valid JSON schema.")

        self.json_schema = schema

        # The schema validator is a default: caller-supplied validators are
        # appended to it instead of replacing it.
        self.default_validators = [JSONSchemaValidator(json_schema=self.json_schema)]

        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        kwargs["schema"] = self.json_schema
        return name, path, args, kwargs

    def cs_get_field_attributes(self):
        # The JSONSchemaWidget renders its inputs from the schema.
        return {"json_schema": self.json_schema}


class URLPathField(models.CharField):
    description = "A field for a unique URL path. Only accepts letters, numbers, underscores, hyphens and slashes."

    default_validators = [
        RegexValidator(
            r"\A[a-zA-Z0-9_/-]+\Z",
            message=_(
                "Only accepts letters, numbers, underscores, hyphens and slashes."
            ),
        ),
        RegexValidator(
            "//",
            inverse_match=True,
            message=_("Consecutive slashes are not allowed."),
        ),
    ]

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("unique", True)
        kwargs.setdefault("max_length", 200)

        super().__init__(*args, **kwargs)

    def pre_save(self, model_instance, add):
        """
        Make sure paths start with a slash and do not end with one.
        The root path "/" is kept as-is.
        """
        value: str = getattr(model_instance, self.attname, "")

        if value is None:
            return value

        if not value.startswith("/"):
            value = f"/{value}"

        if value.endswith("/") and len(value) > 1:
            value = value[:-1]

        setattr(model_instance, self.attname, value)

        return value


class ColorField(models.CharField):
    description = "A CSS color in hex, rgb() or hsl() notation."

    def __init__(self, *args, color_format="hex", alpha=False, **kwargs):
        """
        `color_format` ("hex", "rgb" or "hsl") is the notation the color
        is saved in; a color given in another notation is converted on
        save. `alpha` allows translucent colors and saves every color
        with its alpha.
        """
        check_color_options("ColorField", color_format, alpha)

        self.color_format = color_format
        self.alpha = alpha
        kwargs.setdefault("max_length", 40)

        # The color validator is a default: caller-supplied validators are
        # appended to it instead of replacing it.
        self.default_validators = [ColorValidator(alpha=alpha)]

        super().__init__(*args, **kwargs)

    def pre_save(self, model_instance, add):
        """
        Saves the color in the field's notation. A value that is not a
        color is left as it is (the validator reports it).
        """
        value = super().pre_save(model_instance, add)
        normalized = normalize_color(value, self.color_format, self.alpha)

        if normalized is not None:
            value = normalized
            setattr(model_instance, self.attname, value)

        return value

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()

        if self.color_format != "hex":
            kwargs["color_format"] = self.color_format

        if self.alpha:
            kwargs["alpha"] = True

        if kwargs.get("max_length") == 40:
            del kwargs["max_length"]

        return name, path, args, kwargs

    def cs_get_field_attributes(self):
        # The color picker writes colors in the field's notation.
        return {"color_format": self.color_format, "alpha": self.alpha}


# A month typed as text: "2026-03".
MONTH_TEXT = re.compile(r"(\d{4})-(\d{1,2})")


def first_of_month(value):
    """A date as the first day of its month; None stays None."""
    if isinstance(value, datetime.datetime):
        value = value.date()

    if isinstance(value, datetime.date) and value.day != 1:
        return value.replace(day=1)

    return value


class MonthField(models.DateField):
    """
    A month of a year, such as an expiry date or "published in". It is a
    DateField that always saves the first day of the month, so sorting,
    date filters and lookups such as __year work as on any date. Text
    may name the month alone: "2026-03".
    """

    description = "A month of a year, saved as its first day."

    def to_python(self, value):
        if isinstance(value, str):
            match = MONTH_TEXT.fullmatch(value.strip())

            if match:
                value = f"{match.group(1)}-{int(match.group(2)):02d}-01"

        return first_of_month(super().to_python(value))

    def pre_save(self, model_instance, add):
        value = first_of_month(super().pre_save(model_instance, add))
        setattr(model_instance, self.attname, value)

        return value


class MultipleChoiceField(models.JSONField):
    description = "A field for storing multiple choices as a JSON array."

    def __init__(self, *args, options=None, **kwargs):
        kwargs.setdefault("default", list)
        kwargs.setdefault("blank", True)

        if not options:
            options = []

        self.options = (
            list(options.items()) if isinstance(options, dict) else list(options)
        )

        # The options validator is a default: caller-supplied validators are
        # appended to it instead of replacing it.
        self.default_validators = [ChoiceOptionsValidator(options=self.options)]

        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        kwargs["options"] = self.options
        return name, path, args, kwargs

    def cs_get_field_attributes(self):
        # The options are the multi-select's choices in the admin.
        return {"choices": [(value, str(label)) for value, label in self.options]}


class TagField(models.JSONField):
    description = "A field for storing tags as a JSON array."

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("default", list)
        kwargs.setdefault("blank", True)

        super().__init__(*args, **kwargs)

    def pre_save(self, model_instance, add):
        """
        Trims surrounding whitespace from every tag and drops duplicates
        and tags that end up empty. Tags are otherwise kept exactly as
        given: any string is valid.
        """
        value = super().pre_save(model_instance, add)

        if value is None or not isinstance(value, list):
            return value

        trimmed = []
        for tag in value:
            tag = str(tag).strip()

            if tag and tag not in trimmed:
                trimmed.append(tag)

        setattr(model_instance, self.attname, trimmed)
        return trimmed


class HashTagField(TagField):
    description = (
        "A field for storing hashtags as a JSON array. "
        "Values are normalized to lowercase, without spaces or hash signs."
    )

    def pre_save(self, model_instance, add):
        """
        Normalizes every tag to a hashtag form: lowercase, without any
        whitespace or hash signs, and without duplicates.
        """
        value = super().pre_save(model_instance, add)

        if value is None or not isinstance(value, list):
            return value

        normalized = []
        for tag in value:
            tag = "".join(tag.split()).replace("#", "").lower()

            if tag and tag not in normalized:
                normalized.append(tag)

        setattr(model_instance, self.attname, normalized)
        return normalized

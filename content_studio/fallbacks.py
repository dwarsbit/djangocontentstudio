###
# Fallback values: a field that, while empty, takes its value from
# elsewhere. A task's assignee falls back to its project's lead, an
# article's SEO title to its title, a task's due date to the project's
# deadline.
#
# ModelStudio.fallbacks maps a field to a Fallback, which names where
# its value comes from as a path: relations to follow, then the field
# to read ("project.lead", "title", "project.deadline"). A rule (the
# default) is resolved whenever the value is shown: the field stays
# empty and follows the source, so the admin shows the source's value,
# greyed out, until the editor fills it in. With on_save=True the value
# is copied when the object is saved with the field empty, and is a
# value like any other from then on.
###
import datetime
from decimal import Decimal
from typing import Any, Iterable, Mapping, Optional, Sequence

from django import forms
from django.conf import settings
from django.core.exceptions import (
    FieldDoesNotExist,
    ObjectDoesNotExist,
    ValidationError,
)
from django.db import models
from django.utils import timezone
from django.utils.text import capfirst
from rest_framework import serializers

from ._types import StrOrPromise

__all__ = ["Fallback"]

# The kinds of fields a fallback fills, and the kinds each reads from.
RELATION = "relation"
MANY = "many"
TEXT = "text"
INTEGER = "integer"
DECIMAL = "decimal"
DATE = "date"
DATETIME = "datetime"
TIME = "time"
BOOLEAN = "boolean"

SOURCES = {
    RELATION: {RELATION},
    MANY: {MANY},
    TEXT: {TEXT},
    INTEGER: {INTEGER},
    DECIMAL: {INTEGER, DECIMAL},
    DATE: {DATE, DATETIME},
    DATETIME: {DATETIME, DATE},
    TIME: {TIME},
    BOOLEAN: {BOOLEAN},
}

KIND_NAMES = {
    RELATION: "a relation",
    MANY: "a many-to-many field",
    TEXT: "text",
    INTEGER: "a whole number",
    DECIMAL: "a number",
    DATE: "a date",
    DATETIME: "a date and time",
    TIME: "a time",
    BOOLEAN: "a boolean",
}

# Shortened text, cut to the field's max_length, ends in this.
ELLIPSIS = "…"


class Fallback:
    """
    Where an empty field takes its value from:

        @register(Task)
        class TaskStudio(ModelStudio):
            fallbacks = {
                "assignee": Fallback("project.lead", label=_("Project lead")),
                "reviewer": Fallback("project.lead", on_save=True),
                "due_date": Fallback("project.deadline"),
                "watchers": Fallback("project.members"),
            }

        @register(Article)
        class ArticleStudio(ModelStudio):
            fallbacks = {"seo_title": Fallback("title")}

    Each path follows foreign keys and one-to-one fields from the
    object, one field per dot, and ends in a field of the same kind as
    the field: a relation to the same model, a many-to-many field to
    the same model, text, a number, a date or time, or a boolean. A
    path of one field reads the object itself. With several paths, the
    first that leads to a value is used:
    Fallback("project.lead", "project.team.manager").

    A field is empty when it is null, an empty string or, for a
    many-to-many field, has no items. A choice field takes only values
    among its choices; a value it does not have is skipped. A date
    takes a date and time's day, and a date and time a date's midnight.

    A rule (the default) is resolved when the value is shown: the field
    stays empty in the database, and the admin shows the value it falls
    back to, greyed out, in the edit form and the list. It follows the
    path: when the project gets another lead, so do its tasks without
    an assignee of their own. The field must be blank, and null unless
    it is text (which stays an empty string).

    With on_save=True, an empty field gets the value when the object is
    saved in the admin, on every save while it is empty; text longer
    than the field's max_length is cut to fit, ending in an ellipsis.
    Before the save the edit form shows the value it will get, greyed
    out; after it, the value is stored like any other. The field must be
    blank, and may be non-nullable: the save is refused when the path
    leads nowhere.

    label is shown as a badge next to a rule's greyed-out value, such as
    "Project lead"; without one, only the value shows. Both tell where
    the value comes from in a tooltip.

    In a studio with translations, a translated field that falls back to
    another translated field of the object (a one-field path) does so in
    each language: the Dutch SEO title falls back to the Dutch title.
    """

    def __init__(
        self,
        *paths: str,
        label: Optional[StrOrPromise] = None,
        on_save: bool = False,
    ):
        if not paths:
            raise ValueError("Fallback() takes at least one path, like 'project.lead'.")

        for path in paths:
            if (
                not isinstance(path, str)
                or not path
                or any(not part for part in path.split("."))
            ):
                raise ValueError(
                    f"Fallback() takes paths of field names joined by dots, "
                    f"like 'project.lead', not {path!r}."
                )

        self.paths: tuple[str, ...] = tuple(paths)
        self.label = label
        self.on_save = bool(on_save)

    def __repr__(self) -> str:
        paths = ", ".join(repr(path) for path in self.paths)
        return f"Fallback({paths}, on_save={self.on_save})"

    @property
    def fields(self) -> list[str]:
        """The fields of the object the paths start from, in order."""
        names: list[str] = []

        for path in self.paths:
            name = path.split(".")[0]
            if name not in names:
                names.append(name)

        return names

    def resolve(self, obj: models.Model, field: Optional[models.Field] = None) -> Any:
        """
        The value the fallback leads to from obj, or None: an object
        for a relation, a list of objects for a many-to-many field, a
        value otherwise. With the field it fills, the value is made to
        fit it (a choice it has, a date for a date).
        """
        return self.resolve_with_path(obj, field)[0]

    def resolve_with_path(
        self, obj: models.Model, field: Optional[models.Field] = None
    ) -> tuple[Any, Optional[str]]:
        """The value the fallback leads to from obj, and its path."""
        for path in self.paths:
            value = follow(obj, path.split("."))

            if field is not None:
                value = convert(field, value)

            if not is_empty(value):
                return value, path

        return None, None


def is_empty(value) -> bool:
    """Whether a field's value leaves it to its fallback."""
    return value is None or value == "" or (isinstance(value, list) and not value)


def follow(obj: Any, names: Sequence[str]) -> Any:
    """
    The value at the end of names from obj; None where a relation on
    the way is empty. A many-to-many field gives a list of objects.
    """
    for name in names:
        if obj is None:
            return None

        try:
            obj = getattr(obj, name)
        except ObjectDoesNotExist:
            return None
        except ValueError:
            # The many-to-many field of an object not saved yet.
            return None

    if isinstance(obj, models.Manager):
        return list(obj.all())

    return obj


def field_kind(field) -> Optional[str]:
    """The kind of value a model field holds, for fallbacks; None when
    it takes no fallback (rich text, JSON, files, ranges, ...)."""
    from .fields import HTMLField

    if isinstance(field, models.ManyToManyField):
        return MANY

    if not getattr(field, "concrete", False):
        return None

    if isinstance(field, (models.ForeignKey, models.OneToOneField)):
        return RELATION

    if isinstance(field, HTMLField):
        return None

    if isinstance(field, models.BooleanField):
        return BOOLEAN

    if isinstance(field, models.DateTimeField):
        return DATETIME

    if isinstance(field, models.DateField):
        return DATE

    if isinstance(field, models.TimeField):
        return TIME

    if isinstance(field, models.AutoField) or getattr(field, "primary_key", False):
        return None

    if isinstance(field, models.IntegerField):
        return INTEGER

    if isinstance(field, (models.DecimalField, models.FloatField)):
        return DECIMAL

    if isinstance(field, (models.CharField, models.TextField)):
        return TEXT

    return None


def choice_values(field) -> Optional[list]:
    """The values a choice field takes; None without choices."""
    if not getattr(field, "choices", None):
        return None

    return [value for value, _ in field.flatchoices]


def convert(field, value) -> Any:
    """
    A source's value made to fit the field it falls back for, or None
    when it cannot: a choice the field does not have, a value of
    another kind.
    """
    if is_empty(value):
        return None

    kind = field_kind(field)

    if kind == RELATION:
        target = field.related_model
        return value if isinstance(value, target) else None

    if kind == MANY:
        target = field.related_model

        if not isinstance(value, (list, tuple)):
            return None

        return [item for item in value if isinstance(item, target)] or None

    if isinstance(value, models.Model) or isinstance(value, (list, tuple)):
        return None

    if kind == DATE and isinstance(value, datetime.datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)

        value = value.date()
    elif (
        kind == DATETIME
        and isinstance(value, datetime.date)
        and not isinstance(value, datetime.datetime)
    ):
        value = datetime.datetime.combine(value, datetime.time.min)

        if settings.USE_TZ:
            value = timezone.make_aware(value)
    elif kind == TEXT and not isinstance(value, str):
        return None
    elif kind == BOOLEAN and not isinstance(value, bool):
        return None
    elif kind in (INTEGER, DECIMAL) and (
        isinstance(value, bool) or not isinstance(value, (int, float, Decimal))
    ):
        return None
    elif kind == INTEGER and not isinstance(value, int):
        return None

    try:
        value = field.to_python(value)
    except (ValidationError, TypeError, ValueError):
        return None

    choices = choice_values(field)

    if choices is not None and value not in choices:
        return None

    return None if is_empty(value) else value


def cut_to_fit(field, value):
    """Text longer than the field's max_length, shortened to fit."""
    limit = getattr(field, "max_length", None)

    if isinstance(value, str) and limit and len(value) > limit:
        return value[: max(limit - len(ELLIPSIS), 0)].rstrip() + ELLIPSIS

    return value


def own_value(obj, field) -> Any:
    """A field's own value on obj; a list for a many-to-many field."""
    if field_kind(field) == MANY:
        if obj.pk is None:
            return []

        return list(getattr(obj, field.name).all())

    return getattr(obj, field.attname, None)


def get_fallbacks(studio) -> dict[str, Fallback]:
    """
    A studio's fallbacks, by field name; {} without any. With
    translations, a translated field that falls back to another
    translated field of the object has one per language, by the
    language's name in the editor (seo_title_nl from title_nl).
    """
    fallbacks = getattr(studio, "fallbacks", None)

    if not isinstance(fallbacks, Mapping):
        return {}

    found = {
        name: fallback
        for name, fallback in fallbacks.items()
        if isinstance(name, str) and isinstance(fallback, Fallback)
    }

    return {**found, **_translated(studio, found)}


def _translated(studio, fallbacks: dict[str, Fallback]) -> dict[str, Fallback]:
    """The per-language fallbacks of translated fields (see get_fallbacks)."""
    if not fallbacks or getattr(studio, "translations", None) in (None, False, []):
        return {}

    from .translations import build_translation_config

    try:
        config = build_translation_config(studio)
    except Exception:
        return {}

    # Translations outside the model (parler) are not model fields.
    if config is None or config.adapter.virtual:
        return {}

    columns = config.columns()
    found = {}

    for name, fallback in fallbacks.items():
        if name not in columns:
            continue

        for code, column in columns[name].items():
            if column == name:
                continue

            paths = [
                (
                    columns[path][code]
                    if "." not in path and code in columns.get(path, {})
                    else path
                )
                for path in fallback.paths
            ]

            if paths == list(fallback.paths):
                continue

            found[column] = Fallback(
                *paths, label=fallback.label, on_save=fallback.on_save
            )

    return found


def get_rules(studio) -> dict[str, Fallback]:
    """The fallbacks resolved when shown (not on_save)."""
    return {
        name: fallback
        for name, fallback in get_fallbacks(studio).items()
        if not fallback.on_save
    }


def path_fields(model, path: str) -> Optional[list]:
    """
    The fields a path follows from model: forward foreign keys or
    one-to-one fields, then the field it reads. None when a step is not
    a field, or a step before the last is not such a relation.
    """
    fields = []
    names = path.split(".")

    for index, name in enumerate(names):
        if model is None:
            return None

        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            return None

        last = index == len(names) - 1

        if not last and field_kind(field) != RELATION:
            return None

        if last and field_kind(field) is None:
            return None

        fields.append(field)
        model = field.related_model if field.is_relation else None

    return fields


def describe_path(model, path: str) -> str:
    """A path in words, from its fields' names: "Project › Lead"."""
    fields = path_fields(model, path) or []
    names = [str(capfirst(field.verbose_name)) for field in fields]

    return " › ".join(names) or path


def source_of(model, fallback: Fallback, path: Optional[str]) -> str:
    """Where a value comes from, for the tooltip: the label, or the path."""
    if fallback.label:
        return str(fallback.label)

    return describe_path(model, path or fallback.paths[0])


def related_lookups(studio, names: Iterable[str]) -> tuple[list[str], list[str]]:
    """
    The select_related() and prefetch_related() lookups that fetch what
    the rules of the named fields read, along with the rows.
    """
    model = getattr(studio, "model", None)
    selected: list[str] = []
    prefetched: list[str] = []

    for name, fallback in get_rules(studio).items():
        if name not in names:
            continue

        for path in fallback.paths:
            fields = path_fields(model, path)

            if fields is None:
                continue

            relations = [field for field in fields if field_kind(field) == RELATION]
            lookup = "__".join(field.name for field in relations)

            if field_kind(fields[-1]) == MANY:
                prefetched.append("__".join(field.name for field in fields))
            elif lookup:
                selected.append(lookup)

    return selected, prefetched


def _value_field(field) -> serializers.Field:
    """The API field that writes a model field's values."""
    if isinstance(field, models.DecimalField):
        return serializers.DecimalField(
            max_digits=field.max_digits, decimal_places=field.decimal_places
        )

    mapping = {
        models.DateTimeField: serializers.DateTimeField,
        models.DateField: serializers.DateField,
        models.TimeField: serializers.TimeField,
        models.FloatField: serializers.FloatField,
    }

    for model_field, api_field in mapping.items():
        if isinstance(field, model_field):
            return api_field()

    return serializers.ReadOnlyField()


def represent_value(field, value, request) -> Any:
    """A field's value as the API sends it."""
    from .serializers import represent_related

    kind = field_kind(field)

    if kind == RELATION:
        return represent_related(value, request)

    if kind == MANY:
        return [represent_related(item, request) for item in value]

    return _value_field(field).to_representation(value)


def represent(model, field, fallback: Fallback, value, path, request) -> Optional[dict]:
    """A resolved value as the admin shows it, with where it comes from."""
    if is_empty(value):
        return None

    return {
        "value": represent_value(field, value, request),
        "source": source_of(model, fallback, path),
    }


def represent_for(
    studio, obj, request, names: Optional[Iterable[str]] = None, rules_only=True
) -> dict:
    """
    The values obj's empty fields fall back to, by field name, as the
    admin shows them; fields with a value of their own are left out.
    """
    model = getattr(studio, "model", None) or obj.__class__
    fallbacks = get_rules(studio) if rules_only else get_fallbacks(studio)
    data = {}

    for name, fallback in fallbacks.items():
        if names is not None and name not in names:
            continue

        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            continue

        if field_kind(field) is None or not is_empty(own_value(obj, field)):
            continue

        value, path = fallback.resolve_with_path(obj, field)
        data[name] = represent(model, field, fallback, value, path, request)

    return data


def resolve_values(
    studio,
    values: Mapping[str, Any],
    request,
    instance: Optional[models.Model] = None,
    names: Optional[Iterable[str]] = None,
) -> dict:
    """
    The values the fallbacks lead to for the edit form's values (unsaved
    input), else the stored object's. A related object comes from what
    the editor may pick: the related studio's queryset, in the request's
    tenant, or the object's current one.
    """
    model = studio.model
    data = {}

    for name, fallback in get_fallbacks(studio).items():
        if names is not None and name not in names:
            continue

        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            continue

        resolved = None
        used = None

        for path in fallback.paths:
            first, *rest = path.split(".")
            start = _form_value(model, first, values, request, instance)
            value = convert(field, follow(start, rest) if rest else start)

            if not is_empty(value):
                resolved, used = value, path
                break

        data[name] = represent(model, field, fallback, resolved, used, request)

    return data


def _form_value(model, name, values, request, instance):
    """The value a field of the form holds, as the model has it: an
    object for a relation, a list of objects for a many-to-many field."""
    from .conditions import normalize

    try:
        field = model._meta.get_field(name)
    except FieldDoesNotExist:
        return None

    kind = field_kind(field)

    if kind is None:
        return None

    if name not in values:
        if instance is None:
            return None

        try:
            return follow(instance, [name])
        except Exception:
            return None

    value = normalize(values.get(name))

    if kind == RELATION:
        found = _form_objects(field, [value], request, instance)

        return found[0] if found else None

    if kind == MANY:
        if not isinstance(value, list):
            return None

        return _form_objects(field, value, request, instance)

    if isinstance(value, (list, dict)):
        return None

    try:
        return field.to_python(value)
    except (ValidationError, TypeError, ValueError):
        return None


def _form_objects(field, pks, request, instance) -> list:
    """The objects of the primary keys a relation field of the form holds."""
    from .serializers import studio_queryset
    from .utils import get_tenant_scoped_queryset

    related_model = field.related_model
    wanted = []

    for pk in pks:
        if pk is None or isinstance(pk, (list, dict)):
            continue

        try:
            wanted.append(related_model._meta.pk.to_python(pk))
        except Exception:
            continue

    if not wanted:
        return []

    # The object's own values, unchanged, even when the editor could not
    # pick them.
    current = {}

    if instance is not None:
        if field_kind(field) == RELATION:
            if getattr(instance, field.attname, None) in wanted:
                own = getattr(instance, field.name, None)
                current = {own.pk: own} if own is not None else {}
        else:
            current = {item.pk: item for item in own_value(instance, field)}

    missing = [pk for pk in wanted if pk not in current]

    if missing:
        queryset = get_tenant_scoped_queryset(
            request,
            related_model,
            studio_queryset(
                request, related_model, related_model._default_manager.all()
            ),
        )
        current.update({item.pk: item for item in queryset.filter(pk__in=missing)})

    return [current[pk] for pk in wanted if pk in current]


def apply_on_save(studio, obj: models.Model) -> None:
    """
    Fill obj's empty fields that take an on_save fallback, before it
    is validated and saved (many-to-many fields: apply_on_save_many()).
    A field that needs a value and has nowhere to fall back to refuses
    the save (a validation error on the field).
    """
    if studio is None:
        return

    model = obj.__class__
    errors: dict[str, list] = {}

    for name, fallback in get_fallbacks(studio).items():
        if not fallback.on_save:
            continue

        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            continue

        kind = field_kind(field)

        if kind in (None, MANY) or not is_empty(getattr(obj, field.attname, None)):
            continue

        value = fallback.resolve(obj, field)

        if value is not None:
            setattr(obj, name, cut_to_fit(field, value))
        elif kind == TEXT:
            # Text that needs no value stays an empty string.
            if getattr(obj, field.attname, None) is None and not field.null:
                setattr(obj, name, "")
        elif not field.null:
            # Nowhere to fall back to, for a field that needs a value.
            errors[name] = [forms.Field.default_error_messages["required"]]

    if errors:
        raise serializers.ValidationError(errors)


def apply_on_save_many(studio, obj: models.Model, data: dict) -> None:
    """
    Fill the empty many-to-many fields that take an on_save fallback,
    in the values a save writes (data, by field name): sent empty, or
    left out when the object is created.
    """
    if studio is None:
        return

    model = obj.__class__

    for name, fallback in get_fallbacks(studio).items():
        if not fallback.on_save:
            continue

        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            continue

        if field_kind(field) != MANY:
            continue

        if name in data:
            if not is_empty(list(data[name] or [])):
                continue
        elif obj.pk is not None:
            continue

        value = None

        for path in fallback.paths:
            first, *rest = path.split(".")
            many = first in data and first in {
                field.name for field in model._meta.many_to_many
            }
            start = list(data[first] or []) if many else follow(obj, [first])
            value = convert(field, follow(start, rest) if rest else start)

            if value:
                break

        if value:
            data[name] = value


def empty_value(model, name) -> Any:
    """The value that leaves a field to its fallback: [] for a
    many-to-many field, "" for text that is not nullable, else None."""
    try:
        field = model._meta.get_field(name)
    except (FieldDoesNotExist, AttributeError):
        return None

    kind = field_kind(field)

    if kind == MANY:
        return []

    if kind == TEXT and not field.null:
        return ""

    return None


def serialize_fallbacks(studio) -> dict[str, dict]:
    """The studio's fallbacks for the admin, by field name."""
    model = getattr(studio, "model", None)

    return {
        name: {
            "label": str(fallback.label) if fallback.label else None,
            "source": source_of(model, fallback, None),
            "on_save": fallback.on_save,
            "fields": fallback.fields,
            "empty": empty_value(model, name),
        }
        for name, fallback in get_fallbacks(studio).items()
    }


def fallback_errors(owner: str, model, name, fallback) -> list[str]:
    """What keeps a studio's fallback from working, for E072."""
    if not isinstance(name, str) or not isinstance(fallback, Fallback):
        return [
            f"{owner}.fallbacks must map field names to Fallback(...), "
            f"not {name!r}: {fallback!r}."
        ]

    try:
        field = model._meta.get_field(name)
    except FieldDoesNotExist:
        return [
            f"{owner}.fallbacks names {name!r}, which is not a field of {model.__name__}."
        ]

    kind = field_kind(field)

    if kind is None:
        return [
            f"{owner}.fallbacks[{name!r}] cannot take a fallback: only relations, "
            f"many-to-many fields, text, numbers, dates, times and booleans do."
        ]

    errors = []

    if not field.blank:
        errors.append(
            f"{owner}.fallbacks[{name!r}]: the field is not blank=True, so the "
            f"form never leaves it empty for the fallback."
        )

    if kind == BOOLEAN and not field.null:
        errors.append(
            f"{owner}.fallbacks[{name!r}]: a boolean is only empty when it is "
            f"null=True."
        )
    elif not fallback.on_save and not field.null and kind not in (TEXT, MANY):
        errors.append(
            f"{owner}.fallbacks[{name!r}]: a rule keeps the field empty, so it "
            f"must be null=True; or copy the value with on_save=True."
        )

    for path in fallback.paths:
        fields = path_fields(model, path)

        if fields is None:
            errors.append(
                f"{owner}.fallbacks[{name!r}]: {path!r} does not follow foreign "
                f"keys or one-to-one fields from {model.__name__} to a field "
                f"that takes a fallback."
            )
            continue

        if fields[0] is field:
            errors.append(
                f"{owner}.fallbacks[{name!r}]: {path!r} starts at the field itself."
            )
            continue

        source = fields[-1]
        source_kind = field_kind(source)

        if source_kind not in SOURCES[kind]:
            errors.append(
                f"{owner}.fallbacks[{name!r}]: {path!r} leads to "
                f"{KIND_NAMES.get(source_kind, 'another kind of value')}, not to "
                f"{KIND_NAMES[kind]}."
            )
            continue

        if kind in (RELATION, MANY):
            target = source.related_model

            if not (
                isinstance(target, type)
                and isinstance(field.related_model, type)
                and issubclass(target, field.related_model)
            ):
                errors.append(
                    f"{owner}.fallbacks[{name!r}]: {path!r} leads to "
                    f"{getattr(target, '__name__', target)}, not to "
                    f"{field.related_model.__name__}."
                )

    return errors

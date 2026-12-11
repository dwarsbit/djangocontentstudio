###
# Fallback values of relation fields: a task's assignee that falls back
# to its project's lead.
#
# ModelStudio.fallbacks maps a relation field to a Fallback, which names
# where its value comes from while the field is empty, as a path of
# relations ("project.lead"). A rule (the default) is resolved whenever
# the value is shown: the field stays empty and follows the project's
# lead, so the admin shows the lead, greyed out, until the editor picks
# someone. With on_save=True the value is copied when the object is
# saved with the field empty, and is a value like any other from then
# on.
###
from typing import Any, Iterable, Mapping, Optional, Sequence

from django import forms
from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist
from django.db import models
from django.utils.text import capfirst
from rest_framework import serializers

from ._types import StrOrPromise

__all__ = ["Fallback"]


class Fallback:
    """
    Where an empty relation field takes its value from:

        @register(Task)
        class TaskStudio(ModelStudio):
            fallbacks = {
                "assignee": Fallback("project.lead", label=_("Project lead")),
                "reviewer": Fallback("project.lead", on_save=True),
            }

    Each path follows relations from the object, one field per dot: a
    foreign key or one-to-one field of the model, then of the related
    model, ending in a relation to the same model as the field. With
    several paths, the first that leads to an object is used:
    Fallback("project.lead", "project.team.manager").

    A rule (the default) is resolved when the value is shown: the field
    stays empty in the database, and the admin shows the value it falls
    back to, greyed out, in the edit form and the list. It follows the
    path: when the project gets another lead, so do its tasks without
    an assignee of their own. The field must be nullable and blank.

    With on_save=True, an empty field gets the value when the object is
    saved in the admin, on every save while it is empty. Before the save
    the edit form shows the value it will get, greyed out; after it, the
    value is stored like any other. The field must be blank, and may be
    non-nullable: the save is refused when the path leads nowhere.

    label is shown as a badge next to a rule's greyed-out value, such as
    "Project lead"; without one, only the value shows. Both tell where
    the value comes from in a tooltip.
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

    def resolve(self, obj: models.Model) -> Optional[models.Model]:
        """The object the fallback leads to from obj, or None."""
        return self.resolve_with_path(obj)[0]

    def resolve_with_path(
        self, obj: models.Model
    ) -> tuple[Optional[models.Model], Optional[str]]:
        """The object the fallback leads to from obj, and its path."""
        for path in self.paths:
            value = follow(obj, path.split("."))

            if value is not None:
                return value, path

        return None, None


def follow(obj: Any, names: Sequence[str]) -> Optional[models.Model]:
    """The object at the end of names from obj; None where one is empty."""
    for name in names:
        if obj is None:
            return None

        try:
            obj = getattr(obj, name)
        except ObjectDoesNotExist:
            return None

    return obj


def get_fallbacks(studio) -> dict[str, Fallback]:
    """A studio's fallbacks, by field name; {} without any."""
    fallbacks = getattr(studio, "fallbacks", None)

    if not isinstance(fallbacks, Mapping):
        return {}

    return {
        name: fallback
        for name, fallback in fallbacks.items()
        if isinstance(name, str) and isinstance(fallback, Fallback)
    }


def get_rules(studio) -> dict[str, Fallback]:
    """The fallbacks resolved when shown (not on_save)."""
    return {
        name: fallback
        for name, fallback in get_fallbacks(studio).items()
        if not fallback.on_save
    }


def path_fields(model, path: str) -> Optional[list[models.Field]]:
    """
    The fields a path follows from model, or None when one of them is
    not a forward foreign key or one-to-one field.
    """
    fields = []

    for name in path.split("."):
        if model is None:
            return None

        try:
            field = model._meta.get_field(name)
        except FieldDoesNotExist:
            return None

        if not (
            isinstance(field, (models.ForeignKey, models.OneToOneField))
            and field.concrete
        ):
            return None

        fields.append(field)
        model = field.related_model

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


def select_related_paths(studio, names: Iterable[str]) -> list[str]:
    """
    The select_related() lookups that fetch the objects the rules of
    the named fields lead to, along with the rows.
    """
    model = getattr(studio, "model", None)
    lookups = []

    for name, fallback in get_rules(studio).items():
        if name not in names:
            continue

        for path in fallback.paths:
            if path_fields(model, path) is not None:
                lookups.append(path.replace(".", "__"))

    return lookups


def represent(model, fallback: Fallback, value, path, request) -> Optional[dict]:
    """A resolved value as the admin shows it, with where it comes from."""
    from .serializers import represent_related

    if value is None:
        return None

    return {
        "value": represent_related(value, request),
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

        if getattr(obj, field.attname, None) is not None:
            continue

        value, path = fallback.resolve_with_path(obj)
        data[name] = represent(model, fallback, value, path, request)

    return data


def resolve_values(
    studio,
    values: Mapping[str, Any],
    request,
    instance: Optional[models.Model] = None,
    names: Optional[Iterable[str]] = None,
) -> dict:
    """
    The values the fallbacks lead to for the edit form's values: the
    objects its relation fields hold as primary keys (unsaved input),
    else the stored object's. A related object comes from what the
    editor may pick: the related studio's queryset, in the request's
    tenant, or the object's current one.
    """
    from .conditions import normalize

    model = studio.model
    data = {}

    for name, fallback in get_fallbacks(studio).items():
        if names is not None and name not in names:
            continue

        resolved = None
        used = None

        for path in fallback.paths:
            first, *rest = path.split(".")
            start = _form_object(model, first, values, request, instance, normalize)
            value = follow(start, rest)

            if value is not None:
                resolved, used = value, path
                break

        data[name] = represent(model, fallback, resolved, used, request)

    return data


def _form_object(model, name, values, request, instance, normalize):
    """The object a relation field of the form holds."""
    from .serializers import studio_queryset
    from .utils import get_tenant_scoped_queryset

    try:
        field = model._meta.get_field(name)
    except FieldDoesNotExist:
        return None

    if not field.is_relation or field.related_model is None:
        return None

    if name not in values:
        return getattr(instance, name, None) if instance is not None else None

    pk = normalize(values.get(name))

    if pk is None or isinstance(pk, (list, dict)):
        return None

    related_model = field.related_model

    try:
        pk = related_model._meta.pk.to_python(pk)
    except Exception:
        return None

    # The object's own value, unchanged, even when the editor could not
    # pick it.
    if instance is not None and getattr(instance, field.attname, None) == pk:
        return getattr(instance, name, None)

    queryset = get_tenant_scoped_queryset(
        request,
        related_model,
        studio_queryset(request, related_model, related_model._default_manager.all()),
    )

    return queryset.filter(pk=pk).first()


def apply_on_save(studio, obj: models.Model) -> None:
    """
    Fill obj's empty fields that take an on_save fallback, before it
    is validated and saved. A field that needs a value and has nowhere
    to fall back to refuses the save (a validation error on the field).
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

        if getattr(obj, field.attname, None) is not None:
            continue

        value = fallback.resolve(obj)

        if value is not None:
            setattr(obj, name, value)
        elif not field.null:
            # Nowhere to fall back to, for a field that needs a value.
            errors[name] = [forms.Field.default_error_messages["required"]]

    if errors:
        raise serializers.ValidationError(errors)


def serialize_fallbacks(studio) -> dict[str, dict]:
    """The studio's fallbacks for the admin, by field name."""
    model = getattr(studio, "model", None)

    return {
        name: {
            "label": str(fallback.label) if fallback.label else None,
            "source": source_of(model, fallback, None),
            "on_save": fallback.on_save,
            "fields": fallback.fields,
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

    if not (
        isinstance(field, (models.ForeignKey, models.OneToOneField)) and field.concrete
    ):
        return [
            f"{owner}.fallbacks[{name!r}] is not a foreign key or one-to-one "
            f"field: only relation fields take a fallback."
        ]

    errors = []

    if not field.blank:
        errors.append(
            f"{owner}.fallbacks[{name!r}]: the field is not blank=True, so the "
            f"form never leaves it empty for the fallback."
        )

    if not fallback.on_save and not field.null:
        errors.append(
            f"{owner}.fallbacks[{name!r}]: a rule keeps the field empty, so it "
            f"must be null=True; or copy the value with on_save=True."
        )

    for path in fallback.paths:
        fields = path_fields(model, path)

        if fields is None:
            errors.append(
                f"{owner}.fallbacks[{name!r}]: {path!r} does not follow foreign "
                f"keys or one-to-one fields from {model.__name__}."
            )
            continue

        if fields[0] is field:
            errors.append(
                f"{owner}.fallbacks[{name!r}]: {path!r} starts at the field itself."
            )
            continue

        target = fields[-1].related_model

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

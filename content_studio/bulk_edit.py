"""
Bulk edit (ModelStudio.bulk_edit): the built-in Edit action of the bulk
bar, which sets one or more fields on every selected object.

The fields come from the studio's bulk_edit list, narrowed per request
by get_bulk_edit. The values are validated once, then every object
saves through the edit page's update path (save hooks, model
validation, the activity log, history, unpublished changes) inside one
transaction: when any object refuses the values, nothing is saved and
the response names each object that failed. Many-to-many fields add
the picked items, remove them or replace the object's items with them.
"""

from typing import Any, Optional

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models, router, transaction
from django.http import HttpRequest
from django.utils.translation import gettext as _
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.settings import api_settings

# How a many-to-many field changes: the picked items are added to each
# object's items, removed from them, or become them.
ADD = "add"
REMOVE = "remove"
REPLACE = "replace"
MODES = (ADD, REMOVE, REPLACE)


def declared_bulk_edit(studio) -> list[str]:
    """The names a studio offers in the Edit dialog (bulk_edit)."""
    names = getattr(studio, "bulk_edit", None)

    if not isinstance(names, (list, tuple)):
        return []

    return [name for name in names if isinstance(name, str)]


def bulk_edit_field_error(studio, name: str) -> Optional[str]:
    """Why the Edit dialog cannot set the named field, or None."""
    from .publishing import get_publishing

    try:
        field = studio.model._meta.get_field(name)
    except Exception:
        return "is not a field of the model"

    if getattr(field, "primary_key", False):
        return "is the primary key"

    if field.auto_created or not (field.concrete or field.many_to_many):
        return "is a reverse relation, which bulk edit cannot set"

    if not field.editable:
        return "is not editable"

    # One value on many objects would break the uniqueness.
    if getattr(field, "unique", False):
        return "is unique, so one value cannot be set on several objects"

    if isinstance(field, models.FileField):
        return "is a file field, which bulk edit cannot set"

    publishing = get_publishing(studio)

    if publishing is not None and name in (
        publishing.published_at,
        publishing.unpublish_at,
        publishing.status,
    ):
        return "is set by publishing; the Publish actions change it"

    return None


def get_default_bulk_edit(studio, request: HttpRequest) -> list[str]:
    """
    ModelStudio.get_bulk_edit's default: the declared names the editor
    can write, which leaves out read-only fields, fields the edit page
    does not write and everything for editors without change permission.
    """
    from .admin import get_form_field_names, get_readonly_field_names

    names = declared_bulk_edit(studio)

    if not names or not studio.has_change_permission(request):
        return []

    form_names = get_form_field_names(studio, request)
    readonly = get_readonly_field_names(studio, request)

    return [
        name
        for name in names
        if name in form_names
        and name not in readonly
        and bulk_edit_field_error(studio, name) is None
    ]


def get_value_keys(studio, request: HttpRequest) -> dict[str, str]:
    """
    {value key: field name} of what the Edit dialog may send: each
    field the request may bulk edit, and each language's column of a
    translated one (the dialog edits the list's content language).
    """
    from .translations import build_translation_config

    names = studio.get_bulk_edit(request)
    keys = {name: name for name in names}
    config = build_translation_config(studio)

    if config is not None:
        for name, per_language in config.columns().items():
            if name in keys:
                keys.update({column: name for column in per_language.values()})

    return keys


def _related_ids(value) -> list:
    """The ids of a many-to-many value as the pickers send it."""
    ids = []

    for item in value or []:
        pk = item.get("id") if isinstance(item, dict) else item

        if pk is not None:
            ids.append(pk)

    return ids


def parse(studio, request: HttpRequest, data) -> tuple[dict, dict]:
    """
    The values and many-to-many modes of the Edit dialog's data
    ({"values": {key: value}, "modes": {key: mode}}). Raises a
    ValidationError for keys the request may not bulk edit.
    """
    if not isinstance(data, dict):
        data = {}

    values = data.get("values")
    modes = data.get("modes") or {}

    if not isinstance(values, dict) or not values:
        raise ValidationError(
            {api_settings.NON_FIELD_ERRORS_KEY: [_("Pick a field to change.")]}
        )

    if not isinstance(modes, dict):
        modes = {}

    keys = get_value_keys(studio, request)
    unknown = sorted(key for key in values if key not in keys)

    if unknown:
        raise ValidationError(
            {key: [_("This field cannot be changed in bulk.")] for key in unknown}
        )

    m2m = {
        key for key in values if studio.model._meta.get_field(keys[key]).many_to_many
    }
    parsed_modes = {}

    for key in m2m:
        mode = modes.get(key) or ADD

        if mode not in MODES:
            raise ValidationError({key: [_("Unknown change.")]})

        parsed_modes[key] = mode

    return values, parsed_modes


def object_values(instance, values: dict, modes: dict) -> dict:
    """
    The values one object saves: many-to-many fields in add or remove
    mode become the object's own items with the picked ones added or
    taken out.
    """
    result = dict(values)

    for key, mode in modes.items():
        if mode == REPLACE:
            continue

        picked = [str(pk) for pk in _related_ids(values.get(key))]
        current = [
            str(pk) for pk in getattr(instance, key).values_list("pk", flat=True)
        ]

        if mode == ADD:
            ids = current + [pk for pk in picked if pk not in current]
        else:
            ids = [pk for pk in current if pk not in picked]

        result[key] = [{"id": pk} for pk in ids]

    return result


def unchanged(instance, validated: dict[str, Any]) -> bool:
    """Whether the object already holds the validated values."""
    opts = instance._meta

    for name, value in validated.items():
        try:
            field = opts.get_field(name)
        except Exception:
            return False

        if field.many_to_many:
            current = {
                str(pk) for pk in getattr(instance, name).values_list("pk", flat=True)
            }

            if current != {str(item.pk) for item in value or []}:
                return False
        elif field.is_relation:
            pk = value.pk if isinstance(value, models.Model) else value

            if _text(pk) != _text(getattr(instance, field.attname)):
                return False
        elif getattr(instance, name) != value:
            return False

    return True


def _text(value) -> Optional[str]:
    return None if value is None else str(value)


class BulkEditFailed(Exception):
    """Raised inside the transaction to roll back a bulk edit."""

    def __init__(self, failures):
        self.failures = failures


def run(viewset, request: HttpRequest, queryset, data) -> dict[str, Any]:
    """
    Set the dialog's values on every object of the queryset, through the
    viewset's update path, in one transaction. Answers with the count of
    changed objects; raises a ValidationError naming each object that
    refused the values (and saves nothing then).
    """
    from .pending import holds_changes
    from .pending import save as save_pending

    studio = viewset._admin_model
    values, modes = parse(studio, request, data)
    model = queryset.model
    using = router.db_for_write(model)
    count = 0

    try:
        with transaction.atomic(using=using):
            # Lock the rows before reading them, as a save from the edit
            # page does, in primary key order so two bulk edits never wait
            # on each other's rows. A plain query: the studio's queryset
            # may use DISTINCT or GROUP BY, which FOR UPDATE does not allow.
            pks = list(queryset.values_list("pk", flat=True))
            list(
                model._base_manager.using(using)
                .select_for_update()
                .filter(pk__in=pks)
                .order_by("pk")
                .values_list("pk", flat=True)
            )
            objects = list(queryset.all())
            failures = []

            for instance in objects:
                serializer = viewset.get_serializer(
                    instance, data=object_values(instance, values, modes), partial=True
                )

                if not serializer.is_valid():
                    failures.append(_failure(instance, serializer.errors))
                    continue

                if unchanged(instance, serializer.validated_data):
                    continue

                try:
                    # A savepoint per object: a refused save leaves the
                    # transaction usable to check the others.
                    with transaction.atomic(using=using):
                        if holds_changes(studio, instance):
                            save_pending(request, studio, serializer, instance)
                        else:
                            viewset.perform_update(serializer)
                except DjangoValidationError as error:
                    failures.append(_failure(instance, _django_errors(error)))
                    continue
                except serializers.ValidationError as error:
                    failures.append(_failure(instance, error.detail))
                    continue

                count += 1

            if failures:
                raise BulkEditFailed(failures)
    except BulkEditFailed as error:
        raise ValidationError(
            {
                api_settings.NON_FIELD_ERRORS_KEY: [
                    _("Nothing was saved: %(count)s items could not be changed.")
                    % {"count": len(error.failures)}
                ],
                "objects": error.failures,
            }
        )

    return {"count": count}


def _django_errors(error: DjangoValidationError) -> dict[str, list[str]]:
    if hasattr(error, "error_dict"):
        return {
            name: [str(message) for message in messages]
            for name, messages in error.message_dict.items()
        }

    return {api_settings.NON_FIELD_ERRORS_KEY: [str(m) for m in error.messages]}


def _failure(instance, errors) -> dict[str, Any]:
    """One object that refused the values, for the dialog's list."""
    messages = []

    if isinstance(errors, dict):
        for value in errors.values():
            if isinstance(value, (list, tuple)):
                messages.extend(str(message) for message in value)
            else:
                messages.append(str(value))
    elif isinstance(errors, (list, tuple)):
        messages.extend(str(message) for message in errors)
    else:
        messages.append(str(errors))

    return {"id": str(instance.pk), "__str__": str(instance), "errors": messages}

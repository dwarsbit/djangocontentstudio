"""
Edit conflicts: a save from the edit page that would undo someone
else's newer save.

The edit page sends every value of its form, so without a check the
last save wins, also for fields its editor never touched. The edit page
therefore sends, with each save, the values its fields had when they
were loaded (the base) and the names of the fields its editor changed.
Each field is then compared with the object as it is now:

- nobody else changed it: it is saved as usual;
- someone else changed it and this editor did not: their value is kept
  (the field is left out of the save) and the response says so;
- both changed it, to different values: nothing is saved, and the save
  answers 409 with the clashing fields and their current values.

A save without a base (an older client) is not checked. Saves made in
the admin also leave a marker in the presence cache, so an open edit
page learns from its presence heartbeat that someone else saved the
object while it was open.
"""

import json
import time
import uuid
from typing import Any, Optional

from django.core.serializers.json import DjangoJSONEncoder
from rest_framework.exceptions import APIException

from .settings import cs_settings

# The request body's keys the edit page sends next to the values.
BASE_KEY = "__base__"
CHANGED_KEY = "__changed__"

# The response's key naming the fields kept from someone else's save.
KEPT_KEY = "__kept__"

# The response's key holding the object's save marker (see mark_saved).
SAVED_KEY = "__saved__"

# Seconds a save marker lasts: an edit page open longer than this no
# longer learns about the save from its heartbeat (the save itself is
# still checked).
SAVED_TIMEOUT = 24 * 60 * 60


class EditConflict(APIException):
    """
    Both editors changed the same fields: nothing was saved. The body
    holds the clashing fields with their current values, and who saved
    them when that is known.
    """

    status_code = 409
    default_code = "edit_conflict"
    default_detail = "Someone else changed these fields since you opened the object."

    def __init__(self, conflicts: dict, saved: Optional[dict]):
        super().__init__()
        self.detail = {
            "detail": str(self.default_detail),
            "conflicts": conflicts,
            "saved": saved,
        }


def is_conflict_detection_enabled(studio) -> bool:
    """
    Whether saves of a studio's edit page are checked against newer
    saves: the DETECT_CONFLICTS setting and the studio's
    detect_conflicts both allow it.
    """
    return bool(cs_settings.DETECT_CONFLICTS) and bool(
        getattr(studio, "detect_conflicts", True)
    )


# --- Comparing values -------------------------------------------------


def _plain(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def _relation_id(value):
    if isinstance(value, dict):
        value = value.get("id")

    return None if value is None else str(value)


def comparable(field, value) -> Any:
    """
    A field's value as the check compares it: related objects by id
    (their display may change on its own), files by name (their URLs
    may be signed), the rest as plain JSON.
    """
    from rest_framework.relations import ManyRelatedField, RelatedField

    from .serializers import ContentFileField

    if isinstance(field, RelatedField):
        return _relation_id(value)

    if isinstance(field, ManyRelatedField):
        if not isinstance(value, list):
            return value

        return sorted(str(_relation_id(item)) for item in value)

    if isinstance(field, ContentFileField):
        return value.get("name") if isinstance(value, dict) else value

    return _plain(value)


def _loose(value) -> Any:
    """
    A sent value against a represented one: the form may send a number
    as text (or the other way around), so scalars compare as text.
    """
    if isinstance(value, (bool, type(None), list, dict)):
        return value

    return str(value)


def _checked_fields(serializer) -> dict:
    """The fields the check compares: writable ones with readable values."""
    from .serializers import WriteOnlyCharField

    return {
        name: field
        for name, field in serializer.fields.items()
        if not field.read_only
        and not field.write_only
        and not isinstance(field, WriteOnlyCharField)
    }


def split_request_data(data) -> tuple[dict, Optional[dict], set]:
    """
    The values of a save, and the base and changed fields the edit page
    sent with them (None and an empty set when it sent none).
    """
    values = dict(data.items()) if hasattr(data, "items") else {}
    base = values.pop(BASE_KEY, None)
    changed = values.pop(CHANGED_KEY, None)
    # What the edit page received with the object, sent back with it.
    values.pop(SAVED_KEY, None)
    values.pop(KEPT_KEY, None)

    if not isinstance(base, dict):
        base = None

    if not isinstance(changed, list):
        changed = []

    return values, base, {name for name in changed if isinstance(name, str)}


def merge(serializer, values: dict, base: dict, changed: set, current: dict):
    """
    Compare a save with the object as it is now (current, its edit
    page representation). Returns the values to save (without the
    fields kept from someone else's save) and the names of those kept
    fields, or raises EditConflict for fields both editors changed.
    """
    from .serializers import ContentFileField

    values = dict(values)
    kept = []
    conflicts = {}

    for name, field in _checked_fields(serializer).items():
        if name not in values or name not in base or name not in current:
            continue

        theirs = comparable(field, current[name])

        if comparable(field, base[name]) == theirs:
            continue

        if name not in changed:
            # Only someone else changed it: keep their value.
            values.pop(name)
            kept.append(name)
            continue

        if isinstance(field, ContentFileField):
            # A file is sent as an upload: the same change only when
            # both cleared it.
            same = values[name] is None and current[name] is None
        else:
            same = _loose(comparable(field, values[name])) == _loose(theirs)

        if same:
            continue

        conflicts[name] = {"current": current[name]}

    return values, kept, conflicts


# --- Save markers -----------------------------------------------------


def _marker_key(request, model, pk) -> str:
    from .presence import get_cache_key, get_tenant_key

    return get_cache_key(get_tenant_key(request, model), model, pk).replace(
        ":presence:", ":saved:", 1
    )


def _studio(model):
    site = cs_settings.ADMIN_SITE

    return site._registry.get(model) if site is not None else None


def mark_saved(request, instance, action: str) -> None:
    """
    Remember the latest change of an object made in the admin, for the
    edit pages that have it open (see get_saved). Only for studios with
    presence and conflict detection; a failing cache never fails a
    save.
    """
    from .presence import describe_user, get_presence_cache, is_presence_enabled

    model = type(instance)
    studio = _studio(model)

    if (
        studio is None
        or instance.pk is None
        or not is_presence_enabled(studio)
        or not is_conflict_detection_enabled(studio)
    ):
        return

    try:
        user = getattr(request, "user", None)
        marker = {
            "token": uuid.uuid4().hex,
            "action": action,
            "at": time.time(),
            "user": (
                describe_user(user, request)
                if user is not None and user.is_authenticated
                else None
            ),
        }
        get_presence_cache().set(
            _marker_key(request, model, instance.pk), marker, SAVED_TIMEOUT
        )
        saved_tokens = getattr(request, "_content_studio_saved", None)

        if saved_tokens is None:
            saved_tokens = {}
            setattr(request, "_content_studio_saved", saved_tokens)

        saved_tokens[(model._meta.label_lower, str(instance.pk))] = marker["token"]
    except Exception:  # noqa: BLE001 - the marker is a convenience
        import logging

        logging.getLogger("content_studio.conflicts").warning(
            "Could not remember the save of a %s.", model._meta.label, exc_info=True
        )


def get_saved(request, model, pk) -> Optional[dict]:
    """
    The latest change made in the admin to an object, as the edit page
    receives it: {"token", "action", "at" (ISO time), "user"}, or None
    when none is remembered.
    """
    from .presence import get_presence_cache

    try:
        marker = get_presence_cache().get(_marker_key(request, model, pk))
    except Exception:  # noqa: BLE001
        return None

    if not isinstance(marker, dict) or not marker.get("token"):
        return None

    return _serialize_marker(marker, request)


def _serialize_marker(marker: dict, request) -> dict:
    from datetime import datetime, timezone

    user = marker.get("user")
    at = marker.get("at")

    return {
        "token": marker["token"],
        "action": marker.get("action"),
        "at": (
            datetime.fromtimestamp(at, tz=timezone.utc).isoformat()
            if isinstance(at, (int, float))
            else None
        ),
        "user": user,
        "own": bool(
            user
            and getattr(request, "user", None) is not None
            and str(user.get("id")) == str(request.user.pk)
        ),
    }


def get_saved_token(request, model, pk) -> Optional[str]:
    """
    The token of the object's save marker: the one this request just
    set, else the remembered one.
    """
    tokens = getattr(request, "_content_studio_saved", None) or {}
    token = tokens.get((model._meta.label_lower, str(pk)))

    if token:
        return token

    saved = get_saved(request, model, pk)

    return saved["token"] if saved else None


def who_saved(request, instance) -> Optional[dict]:
    """
    Who made the latest change to an object and when: the save marker,
    else the latest entry of the activity log; None when neither knows.
    """
    from django.contrib.admin.models import LogEntry
    from django.contrib.contenttypes.models import ContentType

    from .presence import describe_user

    saved = get_saved(request, type(instance), instance.pk)

    if saved is not None:
        return saved

    entry = (
        LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(instance),
            object_id=str(instance.pk),
        )
        .select_related("user")
        .order_by("-action_time", "-pk")
        .first()
    )

    if entry is None:
        return None

    user = entry.user

    return {
        "token": None,
        "action": None,
        "at": entry.action_time.isoformat(),
        "user": describe_user(user, request) if user is not None else None,
        "own": user is not None and user.pk == request.user.pk,
    }

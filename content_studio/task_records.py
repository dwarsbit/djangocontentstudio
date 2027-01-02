"""
Removing finished Django task records from Huey's storage.

Huey's Django tasks backend keeps a record of every task under
djt.<task id>: its arguments, its result and when it ran. It never
removes one, so the records pile up, with whatever the tasks were given.

task_record_pruning, a periodic task on Huey's worker (daily at 04:50,
in Huey's time zone), removes the records that finished more than
TASK_RECORD_RETENTION days ago. Records that have not finished stay, and
so does every key that is not a djt. record. A finished record that
still holds a set-password link (enqueued before 1.45.0) is removed
right away, whatever its age.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Iterator, Optional

from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .settings import cs_settings

logger = logging.getLogger("content_studio.tasks")

__all__ = [
    "PRUNING_TASK",
    "prune_task_records",
    "register_periodic_task",
    "register_status",
    "task_record_pruning",
]

RECORD_PREFIX = "djt."

PRUNING_TASK = f"{__name__}.task_record_pruning"
PRUNING_HOUR, PRUNING_MINUTE = "4", "50"

# Records read per query from a SQL storage.
BATCH_SIZE = 500

# The task that took a complete set-password link before 1.45.0.
_LINK_TASK = "content_studio.password_links.send_link_mail"

_registered = None


def _text(key) -> str:
    return key.decode() if isinstance(key, bytes) else str(key)


def _items(storage) -> Iterator[tuple]:
    """The (key, raw value) pairs of the djt. records, in batches."""
    from huey.contrib.sql_huey import SqlStorage

    if not isinstance(storage, SqlStorage):
        for key, value in list(storage.result_items().items()):
            if _text(key).startswith(RECORD_PREFIX):
                yield key, value
        return

    from peewee import fn

    storage.check_conn()
    KV, after = storage.KV, None

    while True:
        # SUBSTR rather than LIKE or a range, which depend on the
        # database and its collation.
        query = storage.kv(KV.key, KV.value).where(
            fn.SUBSTR(KV.key, 1, len(RECORD_PREFIX)) == RECORD_PREFIX
        )
        if after is not None:
            query = query.where(KV.key > after)

        rows = list(query.order_by(KV.key).limit(BATCH_SIZE).tuples())

        yield from rows

        if len(rows) < BATCH_SIZE:
            return

        after = rows[-1][0]


def _finished_at(record) -> Optional[datetime]:
    value = record.get("finished_at")

    if not value:
        return None

    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None

    if timezone.is_naive(moment):
        moment = timezone.make_aware(moment, timezone.get_default_timezone())

    return moment


def _holds_link(record) -> bool:
    if record.get("task_path") != _LINK_TASK:
        return False

    values = [*(record.get("args") or []), *(record.get("kwargs") or {}).values()]
    return any(isinstance(value, str) and "token=" in value for value in values)


_SETTING = object()


def prune_task_records(huey=None, days=_SETTING, now: Optional[datetime] = None) -> int:
    """
    Remove the djt. records that finished more than `days` days ago
    (TASK_RECORD_RETENTION by default) and those holding a set-password
    link. With days None only the latter go. Returns how many went.
    """
    if huey is None:
        from .contrib.backups.huey import get_huey

        huey = get_huey()

    if huey is None:
        return 0

    if days is _SETTING:
        days = cs_settings.TASK_RECORD_RETENTION

    if days is not None and (
        isinstance(days, bool) or not isinstance(days, int) or days < 0
    ):
        logger.warning(
            "TASK_RECORD_RETENTION must be None or a whole number of days, "
            "not %r: keeping the finished task records.",
            days,
        )
        days = None

    now = now or timezone.now()
    cutoff = now - timedelta(days=days) if days is not None else None
    storage, removed = huey.storage, 0

    for key, value in _items(storage):
        try:
            record = huey.serializer.deserialize(value)
        except Exception:
            continue

        if not isinstance(record, dict):
            continue

        finished = _finished_at(record)

        if finished is None:
            continue

        if _holds_link(record) or (cutoff is not None and finished < cutoff):
            if storage.delete_data(key):
                removed += 1

    return removed


def task_record_pruning() -> int:
    """The periodic task: prune, and remember the run for the status page."""
    try:
        removed = prune_task_records()
    except Exception as error:
        record_run(error)
        raise

    record_run()
    return removed


def register_periodic_task(huey=None):
    """
    Prune the records daily in Huey's consumer when Huey is installed.
    The queue it runs on, or None without Huey. Registering twice does
    nothing.
    """
    global _registered

    if _registered is not None:
        return _registered

    from .contrib.backups.huey import close_db, get_huey

    huey = huey if huey is not None else get_huey()

    if huey is None:
        return None

    from huey import crontab

    locked = huey.lock_task(PRUNING_TASK)(task_record_pruning)
    huey.periodic_task(
        crontab(hour=PRUNING_HOUR, minute=PRUNING_MINUTE),
        name=task_record_pruning.__name__,
    )(close_db(locked))

    _registered = huey
    return huey


# The last run, for the system status page


def _cache_key() -> str:
    return f"content_studio:tasks:last_run:{PRUNING_TASK}"


def record_run(error: Optional[BaseException] = None) -> None:
    from django.core.cache import cache

    message = f"{type(error).__name__}: {error}" if error is not None else ""

    try:
        cache.set(_cache_key(), (timezone.now(), message), None)
    except Exception:  # pragma: no cover -- a cache that is down
        logger.warning("Could not store the last run of %s.", PRUNING_TASK)


def get_last_run():
    from django.core.cache import cache

    from .contrib.status import Run

    try:
        value = cache.get(_cache_key())
    except Exception:  # pragma: no cover
        return None

    if not value:
        return None

    at, message = value
    return Run(at=at, ok=not message, message=message)


def register_status(huey) -> None:
    """The task on the system status page (harmless without the app)."""
    from .contrib.status import register_recurring_task

    utc = bool(getattr(huey, "utc", True))

    register_recurring_task(
        PRUNING_TASK,
        _("Task record pruning"),
        schedule=_("Daily at 04:50 UTC") if utc else _("Daily at 04:50"),
        get_last_run=get_last_run,
        group=_("Content Studio"),
    )

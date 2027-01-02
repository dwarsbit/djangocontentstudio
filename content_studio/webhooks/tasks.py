"""
Webhook retries and pruning on Huey's worker: when Huey is installed
(huey.contrib.djhuey), two periodic tasks do what the
content_studio_deliver_webhooks command otherwise does from cron.

- webhook_retries, every minute, attempts the deliveries that are due
  (deliver_due), at most RETRY_LIMIT per run so a backlog with slow
  receivers does not hold a worker for long.
- webhook_pruning, daily at 04:40, removes the finished deliveries older
  than WEBHOOK_DELIVERY_RETENTION days (prune_deliveries).

Each runs under a Huey lock with fresh database connections. A cron job
next to them does no harm: deliver() claims each attempt with an atomic
update. The tasks and the command record their last run for the system
status page.
"""

from __future__ import annotations

import logging
from typing import Optional

from django.utils import timezone
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger("content_studio.webhooks")

# The tasks' dotted paths: Huey's names for them, the status page's keys
# and the last run records.
RETRIES_TASK = f"{__name__}.webhook_retries"
PRUNING_TASK = f"{__name__}.webhook_pruning"

RETRY_LIMIT = 50
PRUNING_HOUR, PRUNING_MINUTE = "4", "40"

# The Huey queue the tasks were registered on, once registered.
_registered = None


def webhook_retries() -> int:
    """Attempt the due deliveries; the number of attempts."""
    from .delivery import deliver_due

    try:
        attempted = deliver_due(limit=RETRY_LIMIT)
    except Exception as error:
        record_run(RETRIES_TASK, error)
        raise

    record_run(RETRIES_TASK)
    return attempted


def webhook_pruning() -> int:
    """Remove old finished deliveries; how many."""
    from .delivery import prune_deliveries

    try:
        pruned = prune_deliveries()
    except Exception as error:
        record_run(PRUNING_TASK, error)
        raise

    record_run(PRUNING_TASK)
    return pruned


def register_periodic_tasks(huey=None):
    """
    Run the retries and pruning in Huey's consumer when Huey is
    installed. The queue they run on, or None without Huey. Registering
    twice does nothing.
    """
    global _registered

    if _registered is not None:
        return _registered

    from ..contrib.backups.huey import close_db, get_huey

    huey = huey if huey is not None else get_huey()

    if huey is None:
        return None

    from huey import crontab

    for func, schedule in (
        (webhook_retries, crontab()),
        (webhook_pruning, crontab(hour=PRUNING_HOUR, minute=PRUNING_MINUTE)),
    ):
        locked = huey.lock_task(f"{func.__module__}.{func.__name__}")(func)
        huey.periodic_task(schedule, name=func.__name__)(close_db(locked))

    _registered = huey
    return huey


# The last runs, for the system status page


def _cache_key(task: str) -> str:
    return f"content_studio:webhooks:last_run:{task}"


def record_run(task: str, error: Optional[BaseException] = None) -> None:
    """Remember a run of a task (now), and how it ended."""
    from django.core.cache import cache

    message = f"{type(error).__name__}: {error}" if error is not None else ""

    try:
        cache.set(_cache_key(task), (timezone.now(), message), None)
    except Exception:  # pragma: no cover -- a cache that is down
        logger.warning("Could not store the last run of %s.", task)


def get_last_run(task: str):
    """The last run of a task as a status Run, or None."""
    from django.core.cache import cache

    from ..contrib.status import Run

    try:
        value = cache.get(_cache_key(task))
    except Exception:  # pragma: no cover
        return None

    if not value:
        return None

    at, message = value
    return Run(at=at, ok=not message, message=message)


def register_status(huey) -> None:
    """The two tasks on the system status page (harmless without the app)."""
    from functools import partial

    from ..contrib.status import register_recurring_task

    utc = bool(getattr(huey, "utc", True))

    register_recurring_task(
        RETRIES_TASK,
        _("Webhook retries"),
        schedule=_("Every minute"),
        get_last_run=partial(get_last_run, RETRIES_TASK),
        group=_("Content Studio"),
    )
    register_recurring_task(
        PRUNING_TASK,
        _("Webhook delivery pruning"),
        schedule=_("Daily at 04:40 UTC") if utc else _("Daily at 04:40"),
        get_last_run=partial(get_last_run, PRUNING_TASK),
        group=_("Content Studio"),
    )

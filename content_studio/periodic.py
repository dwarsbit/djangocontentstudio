"""
Periodic Huey tasks run once per minute, however many workers there are.

Each Huey consumer has a scheduler of its own, and each scheduler
enqueues every periodic task that is due: with two workers, or an old
and a new one during a deploy, scheduled backups were made twice and
scheduled publishing ran twice. Before they enqueue, the schedulers now
claim each task and minute in the shared cache, and only the one that
gets the claim enqueues the task.

This covers every periodic task on the queue, a project's own too, but
the worker heartbeat: each worker keeps beating. PERIODIC_TASK_CLAIMS =
False turns it off. The cache must be shared by the workers (database,
Redis); with a per-process cache such as locmem each scheduler claims
for itself, as before.
"""

from __future__ import annotations

import logging

from django.core.cache import cache
from django.db import close_old_connections, connection

logger = logging.getLogger("content_studio.tasks")

# Long enough for schedulers whose clocks differ by a few minutes.
CLAIM_TIMEOUT = 5 * 60
CLAIM_KEY_PREFIX = "content_studio:periodic"


def task_path(task) -> str:
    """A periodic task's full path, "module.name", as Huey registers it."""
    return f"{type(task).__module__}.{task.name}"


def claim(queue: str, path: str, minute: str) -> bool:
    """Whether this scheduler may enqueue the task at `path` for `minute`."""
    key = f"{CLAIM_KEY_PREFIX}:{queue}:{path}:{minute}"

    try:
        return bool(cache.add(key, True, CLAIM_TIMEOUT))
    except Exception:
        # Without the cache there is no telling: better twice than never.
        logger.warning("Could not claim the periodic task %s.", path, exc_info=True)
        return True
    finally:
        # The scheduler thread is not a request: let go of its
        # connection, as djhuey does around a task.
        if not connection.in_atomic_block:
            close_old_connections()


def claim_periodic_tasks(huey) -> bool:
    """
    Make the Huey queue's scheduler enqueue only the periodic tasks it
    claimed. Once per queue; True when it wrapped the queue now.
    """
    if getattr(huey, "_content_studio_claims", False):
        return False

    from .dashboard.tasks import hidden_tasks

    read_periodic = huey.read_periodic

    def read_claimed_periodic(timestamp=None):
        if timestamp is None:
            timestamp = huey._get_timestamp()

        minute = timestamp.strftime("%Y-%m-%dT%H:%M")
        # The hidden tasks, such as the heartbeat, run on every worker.
        unclaimed = hidden_tasks()

        return [
            task
            for task in read_periodic(timestamp)
            if task_path(task) in unclaimed or claim(huey.name, task_path(task), minute)
        ]

    huey.read_periodic = read_claimed_periodic
    huey._content_studio_claims = True
    return True


def register() -> None:
    """Claim the periodic tasks of djhuey's queue, unless turned off."""
    from .contrib.backups.huey import get_huey
    from .settings import cs_settings

    if not cs_settings.PERIODIC_TASK_CLAIMS:
        return

    huey = get_huey()

    if huey is None or getattr(huey, "immediate", False):
        return

    claim_periodic_tasks(huey)

"""
The worker heartbeat: a stamp of the time in the cache, every minute,
from the worker process. The worker check, the status page's Worker row
and content_studio_worker_alive read the stamp.

It runs through the task adapters (content_studio.dashboard.tasks). When
a worker starts (on_worker_startup), the process starts a background
thread that beats every minute, whether or not its workers are busy: a
task that runs for an hour doesn't make the worker look dead. A periodic
task (register_periodic_task) beats too, for adapters without startup
hooks. With a backend whose adapter can do neither, call beat() every
minute from the project's own scheduler.
"""

import logging
import threading
import time
from datetime import UTC, datetime
from typing import Any, Optional

from django.utils.translation import gettext_lazy as _

from .._types import StrOrPromise

logger = logging.getLogger(__name__)

# The task's key on the task backend, and the cache key of the stamp.
HEARTBEAT_TASK = "content_studio.health.heartbeat"
CACHE_KEY = "content_studio.health.worker"
INTERVAL_MINUTES = 1
INTERVAL_SECONDS = INTERVAL_MINUTES * 60

# The adapters the heartbeat is scheduled on.
_connected: list[Any] = []

# The worker process's beating thread, and the event that stops it.
_thread: Optional[threading.Thread] = None
_thread_lock = threading.Lock()
_stop: Optional[threading.Event] = None


def beat() -> None:
    """Record that a worker is alive, now."""
    from django.core.cache import cache

    cache.set(CACHE_KEY, time.time(), None)


def get_last_beat() -> Optional[datetime]:
    """When a worker last beat, or None when none has."""
    from django.core.cache import cache

    stamp = cache.get(CACHE_KEY)
    return None if stamp is None else datetime.fromtimestamp(stamp, tz=UTC)


def _beat_safely() -> None:
    """beat(), logging a failure instead of raising it."""
    try:
        beat()
    except Exception:
        logger.warning("Could not record the worker heartbeat.", exc_info=True)


def _run(stop: threading.Event) -> None:
    from django.db import connections

    while not stop.wait(INTERVAL_SECONDS):
        _beat_safely()
        # A database cache opened a connection in this thread: don't hold
        # it for a minute, an external Postgres may close it meanwhile.
        connections.close_all()


def start_beating() -> None:
    """
    Beat now, and keep beating every minute from a background thread of
    this process until it exits. Calling it again, from another worker of
    the same process, does nothing more. A forked worker process starts
    its own thread: threads don't survive a fork.
    """
    global _thread, _stop

    _beat_safely()

    with _thread_lock:
        if _thread is not None and _thread.is_alive():
            return

        _stop = threading.Event()
        _thread = threading.Thread(
            target=_run,
            args=(_stop,),
            name="content-studio-heartbeat",
            daemon=True,
        )
        _thread.start()


def stop_beating() -> None:
    """Stop this process's beating thread (for tests)."""
    global _thread, _stop

    with _thread_lock:
        thread, _thread = _thread, None
        stop, _stop = _stop, None

    if stop is not None:
        stop.set()

    if thread is not None:
        thread.join(timeout=5)


def get_adapters() -> list[Any]:
    from ..contrib.status.tasks import get_adapters

    return get_adapters()


def runs_in_request(adapter) -> bool:
    return adapter.implements("runs_in_request") and bool(adapter.runs_in_request())


def connect(adapter) -> bool:
    """
    Schedule the heartbeat on an adapter's workers, when it can run
    something on them (startup hooks or periodic tasks), the cache is
    shared and tasks don't run in the request. Whether it is scheduled.
    """
    from .checks import unshared_cache

    if any(adapter is known for known in _connected):
        return True

    if not schedules(adapter) or unshared_cache() or runs_in_request(adapter):
        return False

    if adapter.implements("register_periodic_task"):
        adapter.register_periodic_task(
            HEARTBEAT_TASK, beat, minutes=INTERVAL_MINUTES, hidden=True
        )

    if adapter.implements("on_worker_startup"):
        # A thread, not only a task: a task waits for a free worker, and
        # a long task can keep every worker busy for longer than
        # HEALTH_WORKER_STALE_AFTER.
        adapter.on_worker_startup(HEARTBEAT_TASK, start_beating)

    _connected.append(adapter)
    return True


def schedules(adapter) -> bool:
    """Whether the heartbeat can run on an adapter's workers."""
    return adapter.implements("register_periodic_task") or adapter.implements(
        "on_worker_startup"
    )


def connect_adapters() -> None:
    """Schedule the heartbeat on the task adapters; never fails startup."""
    for adapter in get_adapters():
        try:
            connect(adapter)
        except Exception:
            logger.warning(
                "Could not schedule the worker heartbeat on %s.",
                type(adapter).__name__,
                exc_info=True,
            )


def get_off_reason() -> Optional[StrOrPromise]:
    """
    Why the worker check is off, or None when a worker should be beating:
    the cache can't be shared, tasks run in the request, or nothing
    schedules the heartbeat (and beat() was never called).
    """
    from .checks import unshared_cache

    name = unshared_cache()

    if name:
        return _(
            "The cache (%(name)s) isn't shared between processes, so a "
            "worker's heartbeat can't be seen."
        ) % {"name": name}

    adapters = get_adapters()

    if any(runs_in_request(adapter) for adapter in adapters):
        return _("Tasks run in the request, so there is no worker.")

    if not any(schedules(adapter) for adapter in adapters) and get_last_beat() is None:
        if not adapters:
            return _("No task backend connected.")
        return _("The task backend doesn't send a heartbeat.")

    return None

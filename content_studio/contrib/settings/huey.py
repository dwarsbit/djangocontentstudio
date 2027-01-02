"""
Huey's SQL queue with its tables named huey_*, for TASKS_URL=db://.

Huey's own SqlStorage names its tables kv, schedule, task and counter,
which easily clash with a project's models. migrate creates the tables
(see apps.py), so the web process never creates them on import.

The queue and Huey's task statistics connect to Postgres with
ReconnectingPsycopg3Database: their connections live outside Django's and
stay open while idle, so one the server closed must be opened again.

On Postgres the queue is PostgresHuey unless HUEY_LISTEN is off: an
enqueue sends NOTIFY, and an idle worker waits for it (LISTEN) instead of
polling the task table, with a check every listen_fallback seconds in
case a notification was lost.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from functools import partial

from typing import Any

from huey import Huey
from huey.contrib.sql_huey import SqlStorage as BaseSqlStorage
from peewee import InterfaceError, OperationalError
from playhouse.postgres_ext import Psycopg3Database
from playhouse.shortcuts import ReconnectMixin

__all__ = [
    "PostgresHuey",
    "PostgresStorage",
    "ReconnectingPsycopg3Database",
    "SqlHuey",
    "SqlStorage",
    "postgres_database",
]

logger = logging.getLogger("content_studio.tasks")


class ReconnectingPsycopg3Database(ReconnectMixin, Psycopg3Database):
    """
    Huey's Postgres connections live outside Django's and stay open while
    idle. When the server or the network closes one (an idle session
    timeout, a load balancer, a NAT), reconnect and run the query again,
    once and never inside a transaction, instead of failing every query
    after it until the process restarts.
    """

    # psycopg 3's messages; ReconnectMixin's defaults are MySQL's.
    reconnect_errors = (
        (OperationalError, "terminating connection"),  # idle_session_timeout
        (OperationalError, "the connection is closed"),
        (OperationalError, "server closed the connection"),
        (OperationalError, "ssl connection has been closed"),
        (OperationalError, "consuming input failed"),
        (InterfaceError, "connection already closed"),
    )

    def execute_sql(self, sql, params=None, **kwargs):
        # postgres_ext passes named_cursor, which ReconnectMixin.execute_sql
        # does not take.
        return self._reconnect(
            Psycopg3Database.execute_sql, self, sql, params, **kwargs
        )


def postgres_database(config: dict[str, Any]) -> ReconnectingPsycopg3Database:
    """
    A reconnecting database for Django's DATABASES entry of a Postgres
    DATABASE_URL: its name, user, password, host, port and options
    (sslmode and the like). Each caller gets its own instance.
    """
    params = {
        key: config[name]
        for key, name in (
            ("user", "USER"),
            ("password", "PASSWORD"),
            ("host", "HOST"),
            ("port", "PORT"),
        )
        if config.get(name)
    }
    if "port" in params:
        params["port"] = int(params["port"])
    params.update(config.get("OPTIONS") or {})
    return ReconnectingPsycopg3Database(config["NAME"], **params)


class SqlStorage(BaseSqlStorage):
    def create_models(self):
        models = super().create_models()

        for model in models:
            model._meta.set_table_name(f"huey_{model._meta.table_name}")

        # The task index was made for the old name: make it again.
        task = models[2]
        task._meta.indexes = [
            index for index in task._meta.indexes if isinstance(index, tuple)
        ]
        task.add_index(task.priority.desc(), task.id)
        return models


SqlHuey = partial(Huey, storage_class=SqlStorage)


# Waiting for notifications on PostgreSQL


def channel_name(queue: str) -> str:
    """The NOTIFY channel of a queue: any queue name fits Postgres' 63 bytes."""
    return "huey_" + hashlib.sha256(queue.encode()).hexdigest()[:32]


class Listener:
    """
    One LISTEN connection per process, in a background thread: each
    notification on the channel raises `generation` and wakes the worker
    threads waiting in PostgresStorage.dequeue(). A lost connection is
    opened again, with a growing pause; meanwhile `healthy` is False and
    the workers check the table on every call.
    """

    # Seconds between checks of the stop flag while no notification comes.
    POLL = 5.0
    MAX_BACKOFF = 30.0

    def __init__(self, database: Any, channel: str):
        self.database = database
        self.channel = channel
        self.generation = 0
        self.healthy = False
        self.pid = os.getpid()
        self._condition = threading.Condition()
        self._stopped = threading.Event()
        self._connection = None
        self._thread = threading.Thread(
            target=self._run, name=f"huey-listener-{channel}", daemon=True
        )

    def start(self) -> "Listener":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stopped.set()
        connection = self._connection
        if connection is not None:
            try:
                connection.close()
            except Exception:  # pragma: no cover
                pass
        self._wake(healthy=False)

    def wait(self, seen: int, timeout: float) -> None:
        """Wait up to timeout seconds for a generation after `seen`."""
        with self._condition:
            self._condition.wait_for(
                lambda: self.generation != seen or self._stopped.is_set(), timeout
            )

    def _wake(self, healthy: bool | None = None) -> None:
        with self._condition:
            self.generation += 1
            if healthy is not None:
                self.healthy = healthy
            self._condition.notify_all()

    def _connect(self):
        import psycopg
        from psycopg import sql

        params = dict(self.database.connect_params)
        params.pop("autocommit", None)
        connection = psycopg.connect(
            dbname=self.database.database, autocommit=True, **params
        )
        connection.execute(sql.SQL("LISTEN {}").format(sql.Identifier(self.channel)))
        return connection

    def _run(self) -> None:
        backoff = 1.0

        while not self._stopped.is_set():
            try:
                self._connection = self._connect()
            except Exception:
                logger.warning(
                    "Could not listen for new tasks; checking the queue "
                    "every second until it works again.",
                    exc_info=True,
                )
                self._stopped.wait(backoff)
                backoff = min(backoff * 2, self.MAX_BACKOFF)
                continue

            backoff = 1.0
            # Tasks enqueued while nobody listened: look once.
            self._wake(healthy=True)

            try:
                while not self._stopped.is_set():
                    for _notify in self._connection.notifies(timeout=self.POLL):
                        self._wake()
            except Exception:
                if not self._stopped.is_set():
                    logger.warning(
                        "Lost the connection that listens for new tasks; "
                        "opening it again.",
                        exc_info=True,
                    )
            finally:
                self._wake(healthy=False)
                try:
                    self._connection.close()
                except Exception:
                    pass
                self._connection = None


class PostgresStorage(SqlStorage):
    """
    The SQL queue on PostgreSQL, woken by notifications: enqueue() sends
    NOTIFY on the queue's channel, and dequeue() waits for one (at most
    `wait` seconds per call, so the worker can stop) instead of querying
    the task table. It still queries every `listen_fallback` seconds, in
    case a notification was lost (a transaction pooler drops them).

    With listen=False it is the polling SqlStorage.
    """

    def __init__(
        self,
        name: str = "huey",
        database: Any = None,
        listen: bool = True,
        listen_fallback: float = 10.0,
        wait: float = 1.0,
        **kwargs: Any,
    ):
        super().__init__(name, database, **kwargs)
        self.listen = bool(listen)
        # Huey's worker does not sleep between calls of a blocking
        # storage's dequeue(): the wait is in dequeue().
        self.blocking = self.listen
        self.listen_fallback = float(listen_fallback)
        self.wait = float(wait)
        self.channel = channel_name(name)
        self._listener: Listener | None = None
        self._listener_lock = threading.Lock()
        self._local = threading.local()

    def enqueue(self, data, priority=None):
        super().enqueue(data, priority)

        if self.listen:
            self.notify()

    def notify(self) -> None:
        """Wake the listening workers; a failure only delays the task."""
        try:
            self.database.execute_sql("SELECT pg_notify(%s, '')", (self.channel,))
        except Exception:
            logger.warning(
                "Could not notify the workers of a new task; they find it "
                "within %s seconds.",
                self.listen_fallback,
                exc_info=True,
            )

    def listener(self) -> Listener:
        """This process' listener, started on first use."""
        with self._listener_lock:
            listener = self._listener
            if listener is None or listener.pid != os.getpid():
                listener = self._listener = Listener(
                    self.database, self.channel
                ).start()
            return listener

    def dequeue(self):
        if not self.listen:
            return super().dequeue()

        listener = self.listener()
        state = self._local
        seen = listener.generation
        now = time.monotonic()

        if (
            not listener.healthy
            or seen != getattr(state, "seen", None)
            or now - getattr(state, "checked", 0.0) >= self.listen_fallback
        ):
            state.seen, state.checked = seen, now
            data = super().dequeue()

            if data is not None:
                # There may be more: look again on the next call.
                state.seen = None
                return data

        listener.wait(seen, self.wait)
        return None

    def close(self):
        with self._listener_lock:
            if self._listener is not None:
                self._listener.stop()
                self._listener = None

        return super().close()


PostgresHuey = partial(Huey, storage_class=PostgresStorage)

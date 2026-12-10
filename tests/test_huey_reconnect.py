"""
Tests for ReconnectingPsycopg3Database, the peewee database of Huey's
queue and task statistics on Postgres: it reconnects once, outside a
transaction, when the server closed an idle connection.

The tests at the end run on PostgreSQL only (TEST_POSTGRES_HOST=localhost
pytest): they give Huey's connections a 1 s idle_session_timeout.
"""

import logging
import time
import uuid
from unittest import mock

import peewee
import pytest
from django.db import connection
from huey import MemoryHuey
from huey.contrib import stats as stats_module
from huey.contrib.stats import HueyStats
from peewee import InterfaceError, OperationalError
from playhouse.postgres_ext import Psycopg3Database

from content_studio.contrib.settings.huey import (
    ReconnectingPsycopg3Database,
    SqlHuey,
    postgres_database,
)

DROPPED = [
    OperationalError("terminating connection due to idle-session timeout"),
    OperationalError("the connection is closed"),
    OperationalError("server closed the connection unexpectedly"),
    OperationalError("SSL connection has been closed unexpectedly"),
    OperationalError("consuming input failed: EOF detected"),
    InterfaceError("connection already closed"),
]


@pytest.fixture
def db():
    database = ReconnectingPsycopg3Database("app", host="db")
    with (
        mock.patch.object(database, "is_closed", return_value=False),
        mock.patch.object(database, "close") as close,
        mock.patch.object(database, "connect") as connect,
    ):
        database.reconnected = lambda: close.called and connect.called
        yield database


@pytest.mark.parametrize("error", DROPPED, ids=str)
def test_query_reconnects_once_on_a_dropped_connection(db, error):
    with mock.patch.object(
        Psycopg3Database, "execute_sql", side_effect=[error, "cursor"]
    ) as execute:
        assert db.execute_sql("SELECT 1") == "cursor"

    assert execute.call_count == 2
    assert db.reconnected()


def test_query_fails_when_the_retry_fails_too(db):
    error = OperationalError("the connection is closed")
    with mock.patch.object(
        Psycopg3Database, "execute_sql", side_effect=[error, error, "cursor"]
    ) as execute:
        with pytest.raises(OperationalError):
            db.execute_sql("SELECT 1")

    assert execute.call_count == 2


def test_query_inside_a_transaction_is_not_retried(db):
    with (
        mock.patch.object(db, "in_transaction", return_value=True),
        mock.patch.object(
            Psycopg3Database,
            "execute_sql",
            side_effect=[OperationalError("the connection is closed"), "cursor"],
        ) as execute,
    ):
        with pytest.raises(OperationalError):
            db.execute_sql("SELECT 1")

    assert execute.call_count == 1
    assert not db.reconnected()


def test_other_errors_are_not_retried(db):
    with mock.patch.object(
        Psycopg3Database,
        "execute_sql",
        side_effect=[OperationalError("deadlock detected"), "cursor"],
    ) as execute:
        with pytest.raises(OperationalError, match="deadlock"):
            db.execute_sql("SELECT 1")

    assert execute.call_count == 1
    assert not db.reconnected()


def test_begin_reconnects_on_a_dropped_connection(db):
    """A transaction that starts on a dropped connection starts on a new one."""
    with mock.patch.object(
        peewee.PostgresqlDatabase,
        "begin",
        side_effect=[OperationalError("the connection is closed"), None],
    ) as begin:
        db.begin()

    assert begin.call_count == 2
    assert db.reconnected()


def test_named_cursor_is_passed_on(db):
    """postgres_ext's execute() passes named_cursor (create_tables, selects)."""
    with mock.patch.object(
        Psycopg3Database, "execute_sql", return_value="cursor"
    ) as execute:
        db.execute_sql("SELECT 1", None, named_cursor=True)

    execute.assert_called_once_with(db, "SELECT 1", None, named_cursor=True)


def test_postgres_database_leaves_out_empty_values():
    database = postgres_database(
        {"NAME": "app", "USER": "", "PASSWORD": "", "HOST": "", "PORT": ""}
    )
    assert isinstance(database, ReconnectingPsycopg3Database)
    assert database.database == "app"
    assert database.connect_params == {}


# On PostgreSQL: the server closes Huey's idle connections.

postgresql = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="Needs PostgreSQL"
)


def idle_closing_database(database_class=ReconnectingPsycopg3Database):
    """Huey's database on the test database; the server closes it after 1 s idle."""
    settings = connection.settings_dict
    params = {
        "user": settings["USER"],
        "password": settings["PASSWORD"],
        "host": settings["HOST"],
        "port": int(settings["PORT"] or 5432),
        "options": "-c idle_session_timeout=1000",
    }
    return database_class(settings["NAME"], **params)


def idle():
    time.sleep(1.5)


@postgresql
@pytest.mark.django_db
def test_plain_database_fails_after_idling():
    """What the reconnecting database fixes."""
    database = idle_closing_database(Psycopg3Database)
    database.execute_sql("SELECT 1")
    idle()
    with pytest.raises(OperationalError):
        database.execute_sql("SELECT 1")
    database.close()


@postgresql
@pytest.mark.django_db
def test_queue_works_after_idling():
    huey = SqlHuey(
        f"reconnect-{uuid.uuid4().hex[:8]}",
        database=idle_closing_database(),
        create_tables=False,
    )
    storage = huey.storage
    storage.create_tables()
    try:
        storage.enqueue(b"first")
        idle()
        # A web process enqueues after an idle period.
        storage.enqueue(b"second")
        idle()
        # The worker dequeues in a transaction.
        assert storage.dequeue() == b"first"
        assert storage.dequeue() == b"second"
    finally:
        storage.drop_tables()
        storage.close()


@postgresql
@pytest.mark.django_db
def test_stats_keep_flushing_after_idling(caplog):
    huey = MemoryHuey(f"reconnect-{uuid.uuid4().hex[:8]}", immediate=True)

    @huey.task()
    def work():
        return 1

    database = idle_closing_database()
    # The stats models' database is set once per process.
    previous = stats_module.database.obj
    stats_module.database.initialize(None)
    stats = HueyStats(huey, database, flush_interval=0.1)
    stats.connect()
    try:
        with caplog.at_level(logging.ERROR, logger="huey.stats"):
            work()
            time.sleep(0.3)
            idle()
            for _ in range(3):
                work()
                time.sleep(0.3)
            stats.close()

        assert "flush failed" not in caplog.text
        # Every run of the four is recorded.
        events = stats_module.HueyEvent.select().where(
            stats_module.HueyEvent.queue == huey.name,
            stats_module.HueyEvent.signal == "complete",
        )
        assert events.count() == 4
    finally:
        stats.close()
        database.drop_tables(stats_module.MODELS)
        database.close()
        stats_module.database.initialize(previous)

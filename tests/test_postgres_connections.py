"""
Keepalives and timeouts of Postgres connections (CONNECTION_DEFAULTS),
and the pool's check of a connection before a request gets it.

Run on PostgreSQL only: TEST_POSTGRES_HOST=localhost pytest.
"""

import pytest
from django.db import connection

from content_studio.contrib.settings.env import Env
from content_studio.contrib.settings.sections import (
    CONNECTION_DEFAULTS,
    database_pool,
    huey_postgres_database,
    with_connection_defaults,
)

postgresql = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="Needs PostgreSQL"
)


def test_sqlite_gets_no_connection_defaults():
    database = {"ENGINE": "django.db.backends.sqlite3", "NAME": "db.sqlite3"}

    assert with_connection_defaults(database) == database


def test_options_of_the_url_win():
    database = with_connection_defaults(
        {
            "ENGINE": "django.db.backends.postgresql",
            "OPTIONS": {"connect_timeout": "3"},
        }
    )

    assert database["OPTIONS"] == {**CONNECTION_DEFAULTS, "connect_timeout": "3"}


def database_url() -> str:
    settings = connection.settings_dict
    return (
        f"postgres://{settings['USER']}:{settings['PASSWORD']}@{settings['HOST']}:"
        f"{settings['PORT'] or 5432}/{settings['NAME']}"
    )


@postgresql
@pytest.mark.django_db
def test_connections_open_with_the_defaults():
    import psycopg

    options = with_connection_defaults(
        {"ENGINE": "django.db.backends.postgresql", "OPTIONS": {}}
    )["OPTIONS"]
    settings = connection.settings_dict

    with psycopg.connect(
        host=settings["HOST"],
        port=settings["PORT"] or 5432,
        user=settings["USER"],
        password=settings["PASSWORD"],
        dbname=settings["NAME"],
        **options,
    ) as opened:
        assert opened.info.get_parameters()["keepalives_idle"] == "30"
        assert opened.execute("SELECT 1").fetchone() == (1,)


@postgresql
@pytest.mark.django_db
def test_huey_connection_opens_with_the_defaults():
    database = huey_postgres_database(database_url())

    try:
        assert database.connect_params["keepalives"] == 1
        assert database.execute_sql("SELECT 1").fetchone() == (1,)
    finally:
        database.close()


@postgresql
@pytest.mark.django_db
def test_pool_replaces_a_connection_the_server_closed():
    import psycopg
    from psycopg_pool import ConnectionPool

    settings = connection.settings_dict
    entry = database_pool(
        with_connection_defaults(
            {"ENGINE": "django.db.backends.postgresql", "OPTIONS": {}}
        ),
        Env({"DATABASE_POOL_SIZE": "1", "DATABASE_POOL_TIMEOUT": "5"}),
    )
    options = dict(entry["OPTIONS"])
    pool_options = options.pop("pool")
    conninfo = psycopg.conninfo.make_conninfo(
        host=settings["HOST"],
        port=settings["PORT"] or 5432,
        user=settings["USER"],
        password=settings["PASSWORD"],
        dbname=settings["NAME"],
        **options,
    )

    with ConnectionPool(conninfo, **pool_options) as pool:
        with pool.connection() as first:
            pid = first.info.backend_pid

        # The server ends the idle connection, as a restart or an idle
        # timeout would.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_terminate_backend(%s)", [pid])

        with pool.connection() as second:
            assert second.execute("SELECT 1").fetchone() == (1,)
            assert second.info.backend_pid != pid

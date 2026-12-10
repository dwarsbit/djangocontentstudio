"""
Huey's SQL queue with its tables named huey_*, for TASKS_URL=db://.

Huey's own SqlStorage names its tables kv, schedule, task and counter,
which easily clash with a project's models. migrate creates the tables
(see apps.py), so the web process never creates them on import.

The queue and Huey's task statistics connect to Postgres with
ReconnectingPsycopg3Database: their connections live outside Django's and
stay open while idle, so one the server closed must be opened again.
"""

from __future__ import annotations

from functools import partial

from typing import Any

from huey import Huey
from huey.contrib.sql_huey import SqlStorage as BaseSqlStorage
from peewee import InterfaceError, OperationalError
from playhouse.postgres_ext import Psycopg3Database
from playhouse.shortcuts import ReconnectMixin

__all__ = [
    "ReconnectingPsycopg3Database",
    "SqlHuey",
    "SqlStorage",
    "postgres_database",
]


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

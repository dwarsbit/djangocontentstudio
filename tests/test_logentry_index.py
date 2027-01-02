"""
The index the core app's first migration adds to Django's activity log
(django_admin_log) for one object's entries, newest first.
"""

import pytest
from django.apps import apps as global_apps
from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from importlib import import_module

migration = import_module("content_studio.migrations.0001_logentry_object_index")
INDEX = migration.INDEX

postgresql = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="Needs PostgreSQL"
)
# The Postgres test database is made without migrations (tests/settings.py).
migrated = pytest.mark.skipif(
    connection.settings_dict.get("TEST", {}).get("MIGRATE") is False,
    reason="The test database was made without migrations",
)


def index_exists() -> bool:
    with connection.cursor() as cursor:
        return INDEX in connection.introspection.get_constraints(
            cursor, LogEntry._meta.db_table
        )


def run(func):
    with connection.schema_editor(atomic=False) as schema_editor:
        func(global_apps, schema_editor)


@pytest.fixture
def index(transactional_db):
    """The index, also where the test database was made without migrations."""
    run(migration.create_index)
    yield
    run(migration.drop_index)


@migrated
@pytest.mark.django_db
def test_migrate_made_the_index():
    assert index_exists()

    with connection.cursor() as cursor:
        constraint = connection.introspection.get_constraints(
            cursor, LogEntry._meta.db_table
        )[INDEX]

    assert constraint["columns"] == ["content_type_id", "object_id", "action_time"]


@migrated
@pytest.mark.django_db(transaction=True)
def test_the_migration_runs_backwards_and_forwards():
    call_command("migrate", "content_studio", "zero", verbosity=0)
    assert not index_exists()

    call_command("migrate", "content_studio", verbosity=0)
    assert index_exists()


@pytest.mark.django_db(transaction=True)
def test_the_operations_run_twice(index):
    # IF NOT EXISTS.
    run(migration.create_index)
    assert index_exists()

    run(migration.drop_index)
    run(migration.drop_index)
    assert not index_exists()
    run(migration.create_index)
    assert index_exists()


@postgresql
def test_an_invalid_index_is_made_again(index):
    with connection.cursor() as cursor:
        try:
            cursor.execute(
                "UPDATE pg_index SET indisvalid = false WHERE indexrelid = %s::regclass",
                [INDEX],
            )
        except Exception:
            pytest.skip("Needs a superuser to mark the index invalid.")

    run(migration.create_index)

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT indisvalid FROM pg_index WHERE indexrelid = %s::regclass",
            [INDEX],
        )
        assert cursor.fetchone() == (True,)


@postgresql
def test_the_query_plan_uses_the_index(index):
    user = User.objects.create_user(username="editor")
    content_type = ContentType.objects.get_for_model(User)
    now = timezone.now()
    LogEntry.objects.bulk_create(
        LogEntry(
            user=user,
            content_type=content_type,
            object_id=str(i % 5000),
            object_repr="x",
            action_flag=ADDITION,
            action_time=now,
        )
        for i in range(20000)
    )

    with connection.cursor() as cursor:
        cursor.execute(f"ANALYZE {LogEntry._meta.db_table}")

    queryset = LogEntry.objects.filter(
        content_type=content_type, object_id="42"
    ).order_by("-action_time")[:20]

    assert INDEX in queryset.explain()

"""
An index on Django's activity log (django_admin_log) for looking up the
entries of one object, newest first: the activity panel, who saved an
object, scheduled publishing and the notifications look entries up by
content type and object id. The table belongs to django.contrib.admin,
so the index can't be declared on a model.

On PostgreSQL it is made with CREATE INDEX CONCURRENTLY, outside a
transaction, so saving is not blocked meanwhile on a large log. An
interrupted CONCURRENTLY leaves an invalid index behind: it is dropped
and made again. MySQL and other databases are left alone (object_id is
a text column there that needs a prefix length).
"""

from django.db import migrations

INDEX = "content_studio_logentry_object"


def _table(apps):
    return apps.get_model("admin", "LogEntry")._meta.db_table


def create_index(apps, schema_editor):
    connection = schema_editor.connection
    table = schema_editor.quote_name(_table(apps))
    name = schema_editor.quote_name(INDEX)
    columns = "(content_type_id, object_id, action_time DESC)"

    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT NOT i.indisvalid FROM pg_index i "
                "JOIN pg_class c ON c.oid = i.indexrelid "
                "WHERE c.relname = %s AND pg_table_is_visible(c.oid)",
                [INDEX],
            )
            row = cursor.fetchone()

            if row and row[0]:
                cursor.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")

            cursor.execute(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {table} {columns}"
            )
    elif connection.vendor == "sqlite":
        schema_editor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} {columns}")


def drop_index(apps, schema_editor):
    connection = schema_editor.connection
    name = schema_editor.quote_name(INDEX)

    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
    elif connection.vendor == "sqlite":
        schema_editor.execute(f"DROP INDEX IF EXISTS {name}")


class Migration(migrations.Migration):
    # CREATE INDEX CONCURRENTLY can't run in a transaction.
    atomic = False

    dependencies = [
        ("admin", "0003_logentry_add_action_flag_choices"),
    ]

    operations = [
        migrations.RunPython(create_index, drop_index, elidable=False),
    ]

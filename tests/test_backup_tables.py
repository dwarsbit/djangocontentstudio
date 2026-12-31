"""
Tests for extra tables in backups (BACKUP_TABLES): tables no Django model
owns, such as Umami's, backed up beside the fixture and restored in the
same transaction. They run on SQLite (JSON rows) and on PostgreSQL (COPY,
schemas); see tests/settings.py for TEST_POSTGRES_HOST.
"""

from unittest import mock

import pytest
from django.contrib.auth import models as auth_models
from django.core.files.storage import storages
from django.core.management import call_command
from django.db import connection
from rest_framework.test import APIClient

from content_studio.checks import backup_errors
from content_studio.contrib.backups import backup as backups
from content_studio.contrib.backups import tables
from content_studio.contrib.backups.models import Backup, Restore
from content_studio.settings import cs_settings
from content_studio.token_backends.jwt import create_access_token
from tests.testapp.models import Article

POSTGRES = connection.vendor == "postgresql"

ROWS = [
    (1, "Home", b"\x00\x01binary", None),
    (2, "Tab\there, new\nline and \\ backslash", None, "naïve ✓"),
]


@pytest.fixture(autouse=True)
def fresh_storage():
    storage = storages["backups"]
    storage._root._children.clear()
    yield storage


@pytest.fixture(autouse=True)
def drop_tables(request):
    """
    The tests run in transactions they commit (a restore empties the
    database with TRUNCATE on PostgreSQL), so the tables they make are
    dropped afterwards.
    """
    yield

    if not request.node.get_closest_marker("django_db"):
        return

    with connection.cursor() as cursor:
        for name in ["website_event", "website"]:
            cursor.execute(f"DROP TABLE IF EXISTS {name}")
        if POSTGRES:
            cursor.execute("DROP SCHEMA IF EXISTS umami CASCADE")


def label(name):
    """A table's label: schema-qualified on PostgreSQL."""
    return f"public.{name}" if POSTGRES else name


@pytest.fixture
def superuser(transactional_db):
    return auth_models.User.objects.create_user(
        username="root", password="x", is_staff=True, is_superuser=True
    )


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")
    return client


def execute(sql, params=None):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        try:
            return cursor.fetchall()
        except Exception:
            return None


def create_tables(prefix=""):
    """An analytics app's tables: websites and events pointing at them."""
    if POSTGRES:
        key = "id serial PRIMARY KEY"
        blob = "bytea"
    else:
        key = "id integer PRIMARY KEY AUTOINCREMENT"
        blob = "blob"

    execute(
        f"CREATE TABLE {prefix}website ({key}, name varchar(200) NOT NULL, "
        f"secret {blob}, note text)"
    )
    # Created second, pointing at website: a restore loads website first.
    execute(
        f"CREATE TABLE {prefix}website_event ({key}, "
        f"website_id integer NOT NULL REFERENCES {prefix}website (id), "
        "url varchar(500))"
    )

    for row in ROWS:
        execute(
            f"INSERT INTO {prefix}website (id, name, secret, note) "
            "VALUES (%s, %s, %s, %s)",
            row,
        )

    execute(
        f"INSERT INTO {prefix}website_event (id, website_id, url) "
        "VALUES (1, 1, '/'), (2, 2, '/about')"
    )

    if POSTGRES:
        execute(f"SELECT setval(pg_get_serial_sequence('{prefix}website', 'id'), 2)")


def website_rows(prefix=""):
    rows = execute(f"SELECT id, name, secret, note FROM {prefix}website ORDER BY id")
    return [
        (pk, name, bytes(secret) if secret is not None else None, note)
        for pk, name, secret, note in rows
    ]


def with_tables(value):
    return mock.patch.object(cs_settings, "BACKUP_TABLES", value)


# Matching


@pytest.mark.django_db(transaction=True)
def test_patterns_match_tables_no_model_owns():
    create_tables()

    with with_tables(["website*", "auth_*", "nothing_here"]):
        matched, unmatched = tables.match_tables("default")

    # Parents first; Django's own tables (auth_*) are never matched.
    assert [table.name for table in matched] == ["website", "website_event"]
    assert unmatched == ["auth_*", "nothing_here"]


@pytest.mark.django_db(transaction=True)
def test_a_dict_names_tables_per_database():
    create_tables()

    with with_tables({"default": ["website"]}):
        assert [t.name for t in tables.match_tables("default")[0]] == ["website"]

    with with_tables({"other": ["website"]}):
        assert tables.match_tables("default") == ([], [])


@pytest.mark.django_db(transaction=True)
def test_nothing_extra_by_default():
    create_tables()

    backup = backups.make_backup()

    assert "tables" not in backup.manifest
    assert not storages["backups"].exists(backups.tables_name(backup.file))


# Backing up and restoring


@pytest.mark.django_db(transaction=True)
def test_backup_saves_the_tables_beside_the_fixture(superuser):
    create_tables()

    with with_tables(["website", "website_event"]):
        backup = backups.make_backup()

    storage = storages["backups"]
    sidecar = backups.tables_name(backup.file)
    assert storage.exists(sidecar)
    assert backup.size == storage.size(backup.file) + storage.size(sidecar)
    assert [(item["table"], item["rows"]) for item in backup.manifest["tables"]] == [
        (label("website"), 2),
        (label("website_event"), 2),
    ]
    assert backup.manifest["tables"][0]["columns"] == ["id", "name", "secret", "note"]


@pytest.mark.django_db(transaction=True)
def test_restore_brings_the_tables_back(superuser):
    create_tables()
    article = Article.objects.create(title="Before")

    with with_tables(["website*"]):
        backup = backups.make_backup()

    execute("DELETE FROM website_event")
    execute("DELETE FROM website")
    execute("INSERT INTO website (id, name) VALUES (7, 'Later')")
    Article.objects.all().delete()

    preview = backups.restore(backup.file)

    assert website_rows() == [
        (pk, name, secret, note) for pk, name, secret, note in ROWS
    ]
    assert execute("SELECT id, website_id, url FROM website_event ORDER BY id") == [
        (1, 1, "/"),
        (2, 2, "/about"),
    ]
    assert list(Article.objects.values_list("pk", flat=True)) == [article.pk]
    assert preview["tables_restored"] == [label("website"), label("website_event")]
    assert preview["tables_rows"] == 4
    assert [item["status"] for item in preview["tables"]] == ["ok", "ok"]

    # New rows get ids after the restored ones.
    execute("INSERT INTO website (name) VALUES ('New')")
    assert execute("SELECT id FROM website WHERE name = 'New'") == [(3,)]


def tamper_tables_file(name, change):
    """Rewrite the headers of a backup's extra tables file with change()."""
    import gzip
    import io
    import json

    storage = storages["backups"]
    sidecar = backups.tables_name(name)

    with storage.open(sidecar, "rb") as file:
        lines = gzip.decompress(file.read()).split(b"\n")

    out = []
    for line in lines:
        try:
            header = json.loads(line)
        except ValueError:
            header = None
        if isinstance(header, dict) and "table" in header:
            change(header)
            line = json.dumps(header).encode("utf-8")
        out.append(line)

    storage.delete(sidecar)
    storage.save(sidecar, io.BytesIO(gzip.compress(b"\n".join(out))))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "change",
    [
        # A name that is not the manifest's (here an injection attempt).
        lambda h: h.update(name='website" (id) VALUES (1); DROP TABLE website; --'),
        # A column the manifest does not list.
        lambda h: h.update(columns=[*h["columns"], 'x") SELECT 1; --']),
    ],
)
def test_a_tampered_tables_file_stops_the_restore(superuser, change):
    create_tables()

    with with_tables(["website*"]):
        backup = backups.make_backup()

    execute("UPDATE website SET name = 'Changed' WHERE id = 1")
    tamper_tables_file(backup.file, change)

    with pytest.raises(backups.RestoreError, match="does not match the manifest"):
        backups.restore(backup.file)

    # Nothing was restored, nothing was dropped.
    assert website_rows()[0][1] == "Changed"


def test_quote_name_doubles_quotes():
    pg = mock.Mock(vendor="postgresql")
    mysql = mock.Mock(vendor="mysql")

    assert tables.quote_name(pg, 'a"b') == '"a""b"'
    assert tables.quote_name(pg, '"already"') == '"""already"""'
    assert tables.quote_name(mysql, "a`b") == "`a``b`"


@pytest.mark.django_db(transaction=True)
def test_restore_can_leave_the_tables_as_they_are(superuser):
    create_tables()

    with with_tables(["website*"]):
        backup = backups.make_backup()

    execute("UPDATE website SET name = 'Changed' WHERE id = 1")

    preview = backups.restore(backup.file, tables=False)

    assert website_rows()[0][1] == "Changed"
    assert preview["tables_restored"] == []


@pytest.mark.django_db(transaction=True)
def test_a_table_without_a_backed_up_column_stops_the_restore(superuser):
    create_tables()

    with with_tables(["website*"]):
        backup = backups.make_backup()

    execute("DROP TABLE website_event")
    execute("CREATE TABLE website_event (id integer PRIMARY KEY, url text)")
    execute("UPDATE website SET name = 'Changed' WHERE id = 1")

    with pytest.raises(backups.RestoreError, match="lacks the columns website_id"):
        backups.restore(backup.file)

    assert website_rows()[0][1] == "Changed"

    # Anyway: the tables that fit are restored, the other is left alone.
    preview = backups.restore(backup.file, ignore_migrations=True)

    assert website_rows()[0][1] == "Home"
    assert preview["tables_restored"] == [label("website")]
    assert execute("SELECT COUNT(*) FROM website_event") == [(0,)]


@pytest.mark.django_db(transaction=True)
def test_a_new_column_does_not_stop_the_restore(superuser):
    create_tables()

    with with_tables(["website*"]):
        backup = backups.make_backup()

    execute("ALTER TABLE website ADD COLUMN extra integer DEFAULT 5")

    preview = backups.restore(backup.file)

    assert preview["tables"][0]["status"] == "ok"
    assert execute("SELECT extra FROM website WHERE id = 1") == [(5,)]


@pytest.mark.django_db(transaction=True)
def test_a_missing_table_shows_in_the_preview(superuser):
    create_tables()

    with with_tables(["website*"]):
        backup = backups.make_backup()

    execute("DROP TABLE website_event")
    preview = backups.preview_backup(backup)

    assert [(item["table"], item["status"]) for item in preview["tables"]] == [
        (label("website"), "ok"),
        (label("website_event"), "missing"),
    ]


@pytest.mark.django_db(transaction=True)
def test_a_missing_tables_file_stops_the_restore(superuser):
    create_tables()

    with with_tables(["website"]):
        backup = backups.make_backup()

    storages["backups"].delete(backups.tables_name(backup.file))

    with pytest.raises(backups.RestoreError, match="extra tables file is missing"):
        backups.restore(backup.file)

    backups.restore(backup.file, tables=False)


@pytest.mark.django_db(transaction=True)
def test_pruning_deletes_the_tables_file(superuser):
    create_tables()

    with with_tables(["website"]), mock.patch.object(cs_settings, "BACKUP_KEEP", 1):
        first = backups.make_backup()
        backups.make_backup()

    assert not storages["backups"].exists(backups.tables_name(first.file))


@pytest.mark.django_db(transaction=True)
def test_the_restore_command_can_skip_the_tables(superuser):
    create_tables()

    with with_tables(["website*"]):
        backup = backups.make_backup()

    execute("UPDATE website SET name = 'Changed' WHERE id = 1")
    call_command(
        "content_studio_restore",
        backup.file,
        "--skip-tables",
        "--no-safety-backup",
        "--noinput",
        verbosity=0,
    )
    assert website_rows()[0][1] == "Changed"

    call_command(
        "content_studio_restore",
        backup.file,
        "--no-safety-backup",
        "--noinput",
        verbosity=0,
    )
    assert website_rows()[0][1] == "Home"


@pytest.mark.skipif(not POSTGRES, reason="Schemas are PostgreSQL's")
@pytest.mark.django_db(transaction=True)
def test_a_schema_pattern_matches_its_tables(superuser):
    execute("CREATE SCHEMA umami")
    create_tables("umami.")

    with with_tables(["umami.*"]):
        matched, unmatched = tables.match_tables("default")
        backup = backups.make_backup()

    assert [t.label for t in matched] == ["umami.website", "umami.website_event"]
    assert unmatched == []
    assert backup.manifest["tables"][0]["format"] == "copy"

    execute("TRUNCATE umami.website, umami.website_event")
    backups.restore(backup.file)

    assert website_rows("umami.") == list(ROWS)


# The Backups page


@pytest.mark.django_db(transaction=True)
def test_the_page_lists_the_tables_and_restores_without_them(superuser):
    create_tables()

    with with_tables(["website"]):
        backup = backups.make_backup()

    client = client_for(superuser)
    listed = client.get("/api/backups").json()["backups"][0]
    assert listed["tables"] == [{"table": label("website"), "rows": 2}]

    inspected = client.get(f"/api/backups/{backup.pk}/inspect").json()["preview"]
    assert inspected["tables"] == [
        {"table": label("website"), "rows": 2, "status": "ok"}
    ]

    download = client.get(f"/api/backups/{backup.pk}/download?part=tables")
    assert download.status_code == 200
    assert download["Content-Disposition"].endswith('.tables.gz"')

    with mock.patch("content_studio.contrib.backups.tasks.enqueue_restore"):
        response = client.post(
            "/api/backups/restore",
            {
                "backup": backup.pk,
                "confirm": backups.database_name("default"),
                "password": "x",
                "tables": False,
            },
            format="json",
        )

    assert response.status_code == 202, response.json()
    assert Restore.objects.get().restore_tables is False


@pytest.mark.django_db(transaction=True)
def test_the_page_asks_to_confirm_unfit_tables(superuser):
    create_tables()

    with with_tables(["website*"]):
        backup = backups.make_backup()

    execute("DROP TABLE website_event")
    client = client_for(superuser)
    data = {
        "backup": backup.pk,
        "confirm": backups.database_name("default"),
        "password": "x",
    }

    with mock.patch("content_studio.contrib.backups.tasks.enqueue_restore"):
        refused = client.post("/api/backups/restore", data, format="json")
        left_out = client.post(
            "/api/backups/restore", {**data, "tables": False}, format="json"
        )

    assert refused.status_code == 400
    assert "ignore_migrations" in refused.json()
    assert left_out.status_code == 202


@pytest.mark.django_db(transaction=True)
def test_downloading_tables_of_a_backup_without_them(superuser):
    backup = backups.make_backup()
    response = client_for(superuser).get(
        f"/api/backups/{backup.pk}/download?part=tables"
    )
    assert response.status_code == 404


# The check


def test_check_reports_a_bad_setting():
    with with_tables("website"):
        assert any("BACKUP_TABLES" in error for _id, error in backup_errors())

    with with_tables({"nope": ["website"]}):
        assert any("'nope'" in error for _id, error in backup_errors())

    with with_tables({"default": [""]}):
        assert any("BACKUP_TABLES['default']" in e for _id, e in backup_errors())

    with with_tables(["website", "umami.*"]):
        assert not any("BACKUP_TABLES" in error for _id, error in backup_errors())

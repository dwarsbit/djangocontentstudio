"""
Making, keeping and restoring backups.

A backup is a Django fixture: the JSON dumpdata writes, gzipped, with
natural foreign keys, so loaddata reads it back on any database engine.
Beside it in the storage lies its manifest (`<name>.manifest.json`): the
versions, the database engine, the applied migrations and the rows per
model, which a restore checks before it loads anything. Tables no model
owns that BACKUP_TABLES names are saved in a third file
(`<name>.tables.gz`): see tables.py.

A restore also takes any JSON file manage.py dumpdata writes: see
fixtures.py for how its content type and permission ids are matched.
"""

import datetime
import json
import logging
import os
import posixpath
import secrets
import shutil
import tempfile
from typing import Callable, Iterable, Optional

import django
from django.apps import apps
from django.core.files import File
from django.core.files.base import ContentFile
from django.core.files.storage import InvalidStorageError, storages
from django.core.management import call_command
from django.core.management.color import no_style
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connections, router, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone

from ...settings import cs_settings
from . import tables as extra_tables
from .fixtures import SUFFIXES, FixtureError, fixture_suffix
from .fixtures import load as load_fixture
from .models import Backup

logger = logging.getLogger("content_studio.backups")

FORMAT = 1
EXTENSION = ".json.gz"
MANIFEST_EXTENSION = ".manifest.json"

# Left out of every backup: rebuilt by migrate (content types,
# permissions), short-lived (sessions) or about the backups themselves.
DEFAULT_EXCLUDE = [
    "contenttypes",
    "auth.permission",
    "sessions",
    "content_studio_backups",
]

# Left out when their app is installed: password reset codes, captcha
# challenges and tokens, and login sessions are short-lived, and a backup should not
# hold codes or tokens that are still valid.
DEFAULT_EXCLUDE_IF_INSTALLED = {
    "content_studio.contrib.password_reset": "password_reset.PasswordResetCode",
    "content_studio.contrib.captcha": "content_studio_captcha",
    "content_studio.contrib.sessions": "content_studio_sessions",
}

# A backup still queued or running after this long did not finish.
STALE_AFTER = datetime.timedelta(hours=6)


class BackupError(Exception):
    pass


class BackupRunning(BackupError):
    pass


class RestoreError(Exception):
    pass


# Storage


def get_storage():
    """The storage backups are saved in: BACKUP_STORAGE in STORAGES."""
    try:
        return storages[cs_settings.BACKUP_STORAGE]
    except InvalidStorageError as exc:
        raise BackupError(str(exc)) from exc


def get_databases() -> list[str]:
    return list(cs_settings.BACKUP_DATABASES or [])


def backup_name(alias: str, moment: datetime.datetime) -> str:
    """
    The backup's name in the storage: the UTC time it started, so names
    sort by age, and a random token, so a name cannot be guessed from the
    schedule even where the storage serves its files.
    """
    stamp = moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")
    token = secrets.token_hex(16)
    return posixpath.join(
        cs_settings.BACKUP_FOLDER, alias, f"{stamp}-{token}{EXTENSION}"
    )


def tables_name(name: str) -> str:
    """The extra tables file beside a backup."""
    base = name[: -len(EXTENSION)] if name.endswith(EXTENSION) else name
    return base + extra_tables.EXTENSION


def manifest_name(name: str) -> str:
    base = name[: -len(EXTENSION)] if name.endswith(EXTENSION) else name
    return base + MANIFEST_EXTENSION


# What a backup leaves out and holds


def get_excludes() -> list[str]:
    """
    The app labels and models left out: the defaults and BACKUP_EXCLUDE,
    without those not installed (dumpdata refuses unknown ones).
    """
    excludes = []
    defaults = [
        *DEFAULT_EXCLUDE,
        *(
            label
            for app, label in DEFAULT_EXCLUDE_IF_INSTALLED.items()
            if apps.is_installed(app)
        ),
    ]

    for label in [*defaults, *(cs_settings.BACKUP_EXCLUDE or [])]:
        app_label, _dot, model_name = label.partition(".")

        try:
            config = apps.get_app_config(app_label)
            if model_name:
                config.get_model(model_name)
        except LookupError:
            continue

        if label not in excludes:
            excludes.append(label)

    return excludes


def is_excluded(model, excludes: Iterable[str]) -> bool:
    excludes = set(excludes)
    return (
        model._meta.app_label in excludes
        or model._meta.label in excludes
        or model._meta.label_lower in excludes
    )


def get_models(alias: str, excludes: list[str]) -> list:
    """The models dumpdata writes for a database."""
    return [
        model
        for model in apps.get_models()
        if not model._meta.proxy
        and model._meta.managed
        and router.allow_migrate_model(alias, model)
        and not is_excluded(model, excludes)
    ]


def get_missing_tables(alias: str, excludes: list[str]) -> list[dict]:
    """
    The models dumpdata would read whose table (or many-to-many table) is
    not in the database: an app installed but never migrated, or a model
    with managed = False that stands in for a page and has no table at
    all. dumpdata stops at the first one, so a backup leaves them out.
    """
    connection = connections[alias]

    with connection.cursor() as cursor:
        tables = set(connection.introspection.table_names(cursor, include_views=True))

    def known(name: str) -> bool:
        return connection.introspection.identifier_converter(name) in tables

    missing = []

    for model in apps.get_models():
        if (
            model._meta.proxy
            or not router.allow_migrate_model(alias, model)
            or is_excluded(model, excludes)
        ):
            continue

        names = [model._meta.db_table] + [
            field.remote_field.through._meta.db_table
            for field in model._meta.local_many_to_many
            if field.remote_field.through._meta.auto_created
        ]
        absent = [name for name in names if not known(name)]

        if absent:
            missing.append({"model": model._meta.label, "tables": absent})

    return missing


def get_applied_migrations(alias: str) -> dict[str, list[str]]:
    recorder = MigrationRecorder(connections[alias])

    if not recorder.has_table():
        return {}

    applied: dict[str, list[str]] = {}

    for app_label, name in sorted(recorder.applied_migrations()):
        applied.setdefault(app_label, []).append(name)

    return applied


def build_manifest(
    alias: str, excludes: list[str], skipped: Optional[list[dict]] = None
) -> dict:
    from content_studio import __version__

    connection = connections[alias]
    counts = {}

    skipped = list(skipped or [])
    skipped_labels = {item["model"] for item in skipped}

    for model in get_models(alias, excludes):
        if model._meta.label in skipped_labels:
            continue

        try:
            counts[model._meta.label] = model._default_manager.using(alias).count()
        except Exception:
            # A table that is not there: dumpdata reports it.
            counts[model._meta.label] = None

    return {
        "format": FORMAT,
        "created_at": timezone.now().isoformat(),
        "database": alias,
        "engine": connection.vendor,
        "content_studio": __version__,
        "django": django.get_version(),
        "excluded": excludes,
        # Left out because their table is not in the database.
        "skipped": skipped,
        "migrations": get_applied_migrations(alias),
        "counts": counts,
    }


# Records


def records_database() -> str:
    return router.db_for_write(Backup)


def mark_stale(alias: Optional[str] = None) -> None:
    """Backups queued or running for STALE_AFTER did not finish."""
    queryset = Backup.objects.using(records_database()).filter(
        status__in=[Backup.QUEUED, Backup.RUNNING],
        created_at__lt=timezone.now() - STALE_AFTER,
    )

    if alias is not None:
        queryset = queryset.filter(database=alias)

    queryset.update(
        status=Backup.FAILED,
        error="The backup did not finish.",
        finished_at=timezone.now(),
    )


def is_running(alias: str, exclude_pk=None) -> bool:
    mark_stale(alias)
    queryset = Backup.objects.using(records_database()).filter(
        database=alias, status__in=[Backup.QUEUED, Backup.RUNNING]
    )

    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)

    return queryset.exists()


def queue_backup(alias: str, trigger: str, user=None) -> Backup:
    """A record for a backup that a task will make."""
    if alias not in connections.databases:
        raise BackupError(f"There is no database {alias!r}.")

    if is_running(alias):
        raise BackupRunning(f"A backup of {alias!r} is already queued or running.")

    if is_restoring(alias):
        raise BackupRunning(f"A restore of {alias!r} is queued or running.")

    return Backup.objects.using(records_database()).create(
        database=alias,
        trigger=trigger,
        status=Backup.QUEUED,
        created_by=user if user is not None and user.pk else None,
    )


# Making a backup


def dump(alias: str, path: str, excludes: list[str]) -> None:
    """Write the database's fixture to path (gzipped by its extension)."""
    call_command(
        "dumpdata",
        database=alias,
        exclude=excludes,
        natural_foreign=True,
        output=path,
        verbosity=0,
    )


def make_backup(
    alias: str = "default",
    trigger: str = Backup.SCHEDULED,
    backup: Optional[Backup] = None,
    user=None,
) -> Backup:
    """
    Back up one database: dump it, save the file and its manifest in the
    backup storage and prune the old ones. Returns the record; a failure
    is recorded on it (status FAILED, error) and raised as BackupError.
    """
    using = records_database()

    if backup is None:
        backup = queue_backup(alias, trigger, user)
    else:
        backup.refresh_from_db(using=using)
        alias = backup.database

        if backup.status not in (Backup.QUEUED, Backup.RUNNING):
            return backup

    backup.status = Backup.RUNNING
    backup.started_at = timezone.now()
    backup.save(using=using, update_fields=["status", "started_at"])

    folder = tempfile.mkdtemp(prefix="content-studio-backup-")
    storage = None
    name = None

    try:
        storage = get_storage()
        excludes = get_excludes()
        skipped = get_missing_tables(alias, excludes)

        for item in skipped:
            logger.warning(
                "The backup of database %r leaves out %s: table %s does not exist.",
                alias,
                item["model"],
                ", ".join(item["tables"]),
            )

        manifest = build_manifest(alias, excludes, skipped)
        path = os.path.join(folder, "backup" + EXTENSION)

        dump(alias, path, [*excludes, *(item["model"] for item in skipped)])
        size = os.path.getsize(path)
        tables, unmatched = extra_tables.match_tables(alias)
        tables_path = os.path.join(folder, "backup" + extra_tables.EXTENSION)

        for pattern in unmatched:
            logger.warning(
                "BACKUP_TABLES pattern %r matches no table in database %r.",
                pattern,
                alias,
            )

        if tables:
            manifest["tables"] = extra_tables.dump(alias, tables, tables_path)
            size += os.path.getsize(tables_path)

        if unmatched:
            manifest["unmatched_tables"] = unmatched

        with open(path, "rb") as file:
            name = storage.save(backup_name(alias, backup.started_at), File(file))

        if tables:
            with open(tables_path, "rb") as file:
                storage.save(tables_name(name), File(file))

        storage.save(
            manifest_name(name),
            ContentFile(
                json.dumps(manifest, cls=DjangoJSONEncoder, indent=2).encode("utf-8")
            ),
        )

        backup.file = name
        backup.size = size
        backup.manifest = manifest
        backup.status = Backup.DONE
        backup.error = ""
    except Exception as exc:
        logger.exception("The backup of database %r failed.", alias)

        if storage is not None and name:
            # Half saved: nothing of it is kept.
            delete_files(storage, name)

        backup.status = Backup.FAILED
        backup.error = f"{type(exc).__name__}: {exc}".rstrip(": ")
        backup.file = ""
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        backup.finished_at = timezone.now()
        backup.save(using=using)

    if backup.status == Backup.FAILED:
        raise BackupError(backup.error)

    prune(alias)
    return backup


def make_backups(trigger: str = Backup.SCHEDULED) -> list[Backup]:
    """Back up every database in BACKUP_DATABASES; failures are logged."""
    made = []

    for alias in get_databases():
        try:
            made.append(make_backup(alias, trigger))
        except BackupError:
            # Recorded on the backup and logged.
            pass

    return made


# Keeping backups


def delete_files(storage, name: str) -> None:
    for path in (name, manifest_name(name), tables_name(name)):
        try:
            if storage.exists(path):
                storage.delete(path)
        except Exception:
            logger.warning("Could not delete %s.", path, exc_info=True)


def prune(alias: str) -> int:
    """
    Keep the newest BACKUP_KEEP backups of a database: older ones are
    deleted, files and records, and so are failed runs older than the
    oldest backup kept. Returns how many records were deleted.
    """
    keep = cs_settings.BACKUP_KEEP

    if not keep:
        return 0

    using = records_database()
    done = Backup.objects.using(using).filter(database=alias, status=Backup.DONE)
    kept = list(done.order_by("-created_at", "-id")[:keep])

    if len(kept) < keep:
        return 0

    oldest = kept[-1]
    old = (
        Backup.objects.using(using)
        .filter(database=alias, status__in=[Backup.DONE, Backup.FAILED])
        .exclude(pk__in=[backup.pk for backup in kept])
        .filter(created_at__lte=oldest.created_at)
    )
    storage = get_storage()
    deleted = 0

    for backup in old:
        if backup.file:
            delete_files(storage, backup.file)
        backup.delete(using=using)
        deleted += 1

    return deleted


# Restoring a backup


def database_name(alias: str) -> str:
    """
    The name a restore asks to type: the database's NAME, or the file's
    name for a database in a file (SQLite).
    """
    name = str(connections[alias].settings_dict.get("NAME") or alias)

    if "/" in name or "\\" in name:
        name = os.path.basename(name.replace("\\", "/")) or name

    return name


def fetch(name: str, folder: str) -> tuple[str, Optional[dict]]:
    """
    The backup as a local file, with its manifest: name is a file on
    disk, or a name in the backup storage. Any JSON fixture dumpdata
    writes is taken: .json, .json.gz, .json.bz2, .json.xz or .json.lzma.
    """
    suffix = fixture_suffix(name)

    if suffix is None:
        raise RestoreError(
            f"{posixpath.basename(name)} is not a JSON fixture: only "
            + ", ".join(SUFFIXES)
            + " files can be restored."
        )

    path = os.path.join(folder, "restore" + suffix)

    if os.path.isfile(name):
        shutil.copyfile(name, path)
        manifest_path = manifest_name(name)
        manifest = None

        if manifest_path != name and os.path.isfile(manifest_path):
            with open(manifest_path, encoding="utf-8") as file:
                manifest = json.load(file)

        return path, manifest

    storage = get_storage()

    if not storage.exists(name):
        raise RestoreError(f"There is no backup {name!r}.")

    with storage.open(name, "rb") as source, open(path, "wb") as target:
        shutil.copyfileobj(source, target)

    manifest = None

    if name.endswith(EXTENSION) and storage.exists(manifest_name(name)):
        with storage.open(manifest_name(name), "rb") as file:
            manifest = json.loads(file.read().decode("utf-8"))
    else:
        record = (
            Backup.objects.using(records_database())
            .filter(file=name)
            .exclude(manifest={})
            .first()
        )
        manifest = record.manifest if record else None

    return path, manifest


def fetch_tables(name: str, folder: str) -> Optional[str]:
    """
    The extra tables file beside a backup as a local file, or None when
    there is none: name is a file on disk or a name in the backup storage.
    """
    path = os.path.join(folder, "restore" + extra_tables.EXTENSION)
    source = tables_name(name)

    if os.path.isfile(name):
        if source == name or not os.path.isfile(source):
            return None
        shutil.copyfile(source, path)
        return path

    storage = get_storage()

    if not storage.exists(source):
        return None

    with storage.open(source, "rb") as file, open(path, "wb") as target:
        shutil.copyfileobj(file, target)

    return path


def check_tables(alias: str, manifest: Optional[dict]) -> list[dict]:
    """
    The backup's extra tables and whether each can be restored: see
    tables.check() for the statuses.
    """
    entries = (manifest or {}).get("tables") or []

    if not entries:
        return []

    return extra_tables.check(alias, entries)


def migration_differences(alias: str, manifest: dict) -> tuple[list, list]:
    """Migrations the backup has that the database lacks, and the reverse."""
    current = {
        (app, name)
        for app, names in get_applied_migrations(alias).items()
        for name in names
    }
    backed_up = {
        (app, name)
        for app, names in (manifest.get("migrations") or {}).items()
        for name in names
    }

    return sorted(backed_up - current), sorted(current - backed_up)


def latest_backup(alias: str) -> Optional[Backup]:
    return (
        Backup.objects.using(records_database())
        .filter(database=alias, status=Backup.DONE)
        .exclude(file="")
        .order_by("-created_at", "-id")
        .first()
    )


def check_migrations(alias: str, manifest: Optional[dict]) -> dict:
    """
    How the backup's migrations compare with the database's: checked is
    False without a manifest; missing and extra list "app.migration".
    """
    if not manifest:
        return {"checked": False, "match": False, "missing": [], "extra": []}

    missing, extra = migration_differences(alias, manifest)
    applied = sum(len(names) for names in get_applied_migrations(alias).values())

    return {
        "checked": True,
        "match": not missing and not extra,
        "applied": applied,
        "missing": [f"{app}.{name}" for app, name in missing],
        "extra": [f"{app}.{name}" for app, name in extra],
    }


def build_preview(
    alias: str,
    manifest: Optional[dict],
    counts: dict,
    skipped: int = 0,
    remapped: int = 0,
    unknown_models: Optional[list] = None,
) -> dict:
    """What a restore of a file would load, as the restore dialog shows it."""
    manifest = manifest or {}
    models_ = sorted(
        ({"label": label, "count": count} for label, count in counts.items()),
        key=lambda item: (-item["count"], item["label"]),
    )

    return {
        "database": alias,
        "database_name": database_name(alias),
        "manifest": bool(manifest),
        "created_at": manifest.get("created_at"),
        "content_studio": manifest.get("content_studio"),
        "django": manifest.get("django"),
        "engine": manifest.get("engine"),
        "rows": sum(item["count"] for item in models_),
        "models": models_,
        "skipped": skipped,
        "remapped": remapped,
        "unknown_models": list(unknown_models or []),
        "migrations": check_migrations(alias, manifest or None),
        # Tables no model owns (BACKUP_TABLES), restored unless left out.
        "tables": check_tables(alias, manifest or None),
    }


def preview_file(path: str, alias: str, manifest: Optional[dict] = None) -> dict:
    """Read the fixture at path and say what a restore would load."""
    try:
        fixture = load_fixture(path)
    except FixtureError as exc:
        raise RestoreError(str(exc)) from exc

    return build_preview(
        alias,
        manifest,
        fixture.counts,
        skipped=fixture.skipped,
        remapped=fixture.remapped,
        unknown_models=fixture.unknown_models,
    )


def preview_backup(backup: Backup, alias: Optional[str] = None) -> dict:
    """
    What restoring a listed backup would load. Its manifest has the rows
    per model, so the file is only read when there is no manifest.
    """
    alias = alias or backup.database
    manifest = backup.manifest or None

    if manifest and manifest.get("counts") is not None:
        counts = {}
        unknown = []

        for label, count in manifest["counts"].items():
            try:
                apps.get_model(label)
            except (LookupError, ValueError):
                unknown.append(label)
                continue
            counts[label] = count or 0

        return build_preview(alias, manifest, counts, unknown_models=unknown)

    folder = tempfile.mkdtemp(prefix="content-studio-restore-")

    try:
        path, manifest = fetch(backup.file, folder)
        return preview_file(path, alias, manifest)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def snapshot_records(using: str) -> tuple[list, list]:
    from .models import Restore

    return (
        list(Backup.objects.using(using).all()),
        list(Restore.objects.using(using).all()),
    )


def keep_records(backups: list, restores: list, using: str) -> None:
    """
    Put the backup and restore records back after a restore emptied them.

    Emptying the database reset its sequences, and the records keep their
    ids, so the sequences are moved past them again.
    """
    from django.contrib.auth import get_user_model

    from .models import Restore

    records = [*backups, *restores]
    user_ids = {record.created_by_id for record in records if record.created_by_id}
    known = set(
        get_user_model()
        ._default_manager.using(using)
        .filter(pk__in=user_ids)
        .values_list("pk", flat=True)
    )

    for record in records:
        if record.created_by_id not in known:
            record.created_by_id = None

    Backup.objects.using(using).bulk_create(backups)
    Restore.objects.using(using).bulk_create(restores)

    connection = connections[using]
    statements = connection.ops.sequence_reset_sql(no_style(), [Backup, Restore])

    if statements:
        with connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)


def clear_content_type_cache() -> None:
    if apps.is_installed("django.contrib.contenttypes"):
        from django.contrib.contenttypes.models import ContentType

        ContentType.objects.clear_cache()


def restore(
    name: str,
    alias: str = "default",
    ignore_migrations: bool = False,
    before_load: Optional[Callable[[dict], None]] = None,
    tables: bool = True,
) -> dict:
    """
    Replace the database's contents with a backup or a dumpdata file:
    every table is emptied and the file loaded, in one transaction. The
    backup and restore records themselves are kept as they are.

    The backup's extra tables (BACKUP_TABLES) are emptied and loaded in
    the same transaction, unless tables is False. A table that cannot be
    loaded (gone, or columns it lacks now) stops the restore; with
    ignore_migrations it is left as it is.

    The file is read and checked first; before_load(preview) then runs
    (the safety backup), and the database is replaced. Returns the
    preview: rows per model, versions and the migration check.
    """
    if alias not in connections.databases:
        raise RestoreError(f"There is no database {alias!r}.")

    folder = tempfile.mkdtemp(prefix="content-studio-restore-")

    try:
        path, manifest = fetch(name, folder)

        if manifest and manifest.get("format", FORMAT) > FORMAT:
            raise RestoreError("The backup was made by a newer Content Studio.")

        try:
            fixture = load_fixture(path)
        except FixtureError as exc:
            raise RestoreError(str(exc)) from exc

        preview = build_preview(
            alias,
            manifest,
            fixture.counts,
            skipped=fixture.skipped,
            remapped=fixture.remapped,
            unknown_models=fixture.unknown_models,
        )

        if fixture.unknown_models:
            raise RestoreError(
                "The file holds models that are not installed: "
                + ", ".join(fixture.unknown_models[:10])
                + "."
            )

        migrations = preview["migrations"]

        if not ignore_migrations:
            if not migrations["checked"]:
                raise RestoreError(
                    "The backup has no manifest, so its migrations cannot be "
                    "checked. Pass --ignore-migrations to restore it anyway."
                )

            if not migrations["match"]:
                lines = [
                    "The backup's migrations differ from the database's.",
                    *(f"  Only in the backup: {m}" for m in migrations["missing"][:10]),
                    *(f"  Only in the database: {m}" for m in migrations["extra"][:10]),
                    "Migrate the database to the backup's state first, or pass "
                    "--ignore-migrations.",
                ]
                raise RestoreError("\n".join(lines))

        table_entries = []
        tables_path = None

        if tables and preview["tables"]:
            unfit = [item for item in preview["tables"] if item["status"] != "ok"]

            if unfit and not ignore_migrations:
                lines = [
                    "Some extra tables cannot be restored:",
                    *(
                        f"  {item['table']}: {table_problem(item)}"
                        for item in unfit[:10]
                    ),
                    "Leave the extra tables out, or pass --ignore-migrations "
                    "to leave these as they are.",
                ]
                raise RestoreError("\n".join(lines))

            unfit_labels = {item["table"] for item in unfit}
            table_entries = [
                entry
                for entry in manifest["tables"]
                if entry["table"] not in unfit_labels
            ]

            if table_entries:
                tables_path = fetch_tables(name, folder)

                if tables_path is None:
                    raise RestoreError(
                        "The backup's extra tables file is missing. Leave the "
                        "extra tables out to restore the rest."
                    )

        preview["tables_restored"] = [entry["table"] for entry in table_entries]
        prepared = None

        if fixture.rows:
            prepared = os.path.join(folder, "prepared" + EXTENSION)
            fixture.write(prepared)

        del fixture

        if before_load is not None:
            before_load(preview)

        using = records_database()
        backups, restores = snapshot_records(using) if using == alias else ([], [])

        clear_content_type_cache()

        try:
            with transaction.atomic(using=alias):
                # PostgreSQL refuses to TRUNCATE a table with deferred
                # constraint checks still pending from rows written
                # earlier in the same transaction: run them first.
                if connections[alias].vendor == "postgresql":
                    with connections[alias].cursor() as cursor:
                        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
                call_command("flush", database=alias, interactive=False, verbosity=0)
                # Migrate's handlers made the content types again, with
                # new ids: nothing may use the ones cached before.
                clear_content_type_cache()
                if prepared:
                    call_command("loaddata", prepared, database=alias, verbosity=0)

                if table_entries:
                    preview["tables_rows"] = extra_tables.load(
                        alias, tables_path, table_entries
                    )

                if backups or restores:
                    keep_records(backups, restores, using)
        except RestoreError:
            raise
        except Exception as exc:
            raise RestoreError(f"{type(exc).__name__}: {exc}".rstrip(": ")) from exc
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    clear_content_type_cache()
    return preview


def table_problem(item: dict) -> str:
    if item["status"] == "missing":
        return "the table is not in the database"
    if item["status"] == "engine":
        return "saved from PostgreSQL, so it only restores into PostgreSQL"
    return "the table lacks the columns " + ", ".join(item.get("columns") or [])


# Restoring from the Backups page


# Uploads not restored are deleted after this long.
UPLOAD_LIFETIME = datetime.timedelta(days=1)


def upload_name(filename: str) -> str:
    """Where an uploaded file waits in the backup storage."""
    from django.utils.text import get_valid_filename

    base = get_valid_filename(posixpath.basename(filename)) or "upload.json"
    token = secrets.token_hex(16)
    return posixpath.join(cs_settings.BACKUP_FOLDER, "uploads", f"{token}-{base}")


def delete_upload(record) -> None:
    if record.source == record.UPLOAD and record.file:
        try:
            storage = get_storage()
            if storage.exists(record.file):
                storage.delete(record.file)
        except Exception:
            logger.warning(
                "Could not delete the upload %s.", record.file, exc_info=True
            )


def clean_uploads() -> int:
    """Delete uploads that waited UPLOAD_LIFETIME without a restore."""
    from .models import Restore

    old = Restore.objects.using(records_database()).filter(
        status=Restore.PENDING,
        created_at__lt=timezone.now() - UPLOAD_LIFETIME,
    )
    deleted = 0

    for record in old:
        delete_upload(record)
        record.delete()
        deleted += 1

    return deleted


def mark_stale_restores(alias: Optional[str] = None) -> None:
    """Restores queued or running for STALE_AFTER did not finish."""
    from .models import Restore

    queryset = Restore.objects.using(records_database()).filter(
        status__in=[Restore.QUEUED, Restore.RUNNING],
        created_at__lt=timezone.now() - STALE_AFTER,
    )

    if alias is not None:
        queryset = queryset.filter(database=alias)

    queryset.update(
        status=Restore.FAILED,
        error="The restore did not finish.",
        finished_at=timezone.now(),
    )


def is_restoring(alias: Optional[str] = None, exclude_pk=None) -> bool:
    """Whether a restore is queued or running (for a database)."""
    from .models import Restore

    mark_stale_restores(alias)
    queryset = Restore.objects.using(records_database()).filter(
        status__in=[Restore.QUEUED, Restore.RUNNING]
    )

    if alias is not None:
        queryset = queryset.filter(database=alias)

    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)

    return queryset.exists()


def make_safety_backup(alias: str, user=None) -> Backup:
    """
    A backup of the database just before a restore replaces it. It skips
    the "already running" check, which the restore itself trips.
    """
    record = Backup.objects.using(records_database()).create(
        database=alias,
        trigger=Backup.BEFORE_RESTORE,
        status=Backup.QUEUED,
        created_by=user if user is not None and user.pk else None,
    )

    try:
        return make_backup(backup=record)
    except BackupError as exc:
        raise RestoreError(f"The backup made before the restore failed: {exc}")


def run_restore(record) -> None:
    """
    Carry out a queued restore: the safety backup (unless turned off),
    then the restore. Its outcome is saved on the record; an uploaded
    file is deleted afterwards.
    """
    from .models import Restore

    using = records_database()
    record.refresh_from_db(using=using)

    if record.status != Restore.QUEUED:
        return

    record.status = Restore.RUNNING
    record.started_at = timezone.now()
    record.save(using=using, update_fields=["status", "started_at"])
    user = record.created_by

    def before_load(_preview):
        if record.make_safety_backup:
            record.safety_backup = make_safety_backup(record.database, user)
            record.save(using=using, update_fields=["safety_backup"])

    try:
        preview = restore(
            record.file,
            record.database,
            ignore_migrations=record.ignore_migrations,
            before_load=before_load,
            tables=record.restore_tables,
        )
        record.status = Restore.DONE
        record.rows = preview["rows"] + (preview.get("tables_rows") or 0)
        record.error = ""
        logger.info(
            "%s restored %s into %r.", user or "Someone", record.name, record.database
        )
    except Exception as exc:
        logger.exception("The restore of %s failed.", record.name)
        record.status = Restore.FAILED
        record.error = (
            str(exc)
            if isinstance(exc, RestoreError)
            else (f"{type(exc).__name__}: {exc}".rstrip(": "))
        )
    finally:
        record.finished_at = timezone.now()
        Restore.objects.using(using).filter(pk=record.pk).update(
            status=record.status,
            rows=record.rows,
            error=record.error,
            finished_at=record.finished_at,
            started_at=record.started_at,
            safety_backup=record.safety_backup,
        )
        delete_upload(record)

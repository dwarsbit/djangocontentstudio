"""
Pruning the records Huey's Django tasks backend keeps of every task
(djt.<task id>): finished ones after TASK_RECORD_RETENTION days, those
holding a set-password link at once; nothing else.
"""

import os
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest import mock

import pytest
from huey import MemoryHuey
from peewee import SqliteDatabase

from content_studio import task_records
from content_studio.contrib.settings.huey import SqlHuey
from content_studio.settings import cs_settings

NOW = datetime(2027, 1, 20, 12, 0, tzinfo=dt_timezone.utc)
LINK_TASK = "content_studio.password_links.send_link_mail"


def record(finished=None, task_path="app.tasks.send", args=()):
    return {
        "id": "x",
        "task_path": task_path,
        "status": "SUCCESSFUL" if finished else "READY",
        "finished_at": finished.isoformat() if finished else None,
        "args": list(args),
        "kwargs": {},
    }


@pytest.fixture(params=["memory", "sqlite", "postgres"])
def huey(request, tmp_path):
    if request.param == "memory":
        yield MemoryHuey("records", immediate=False)
        return

    if request.param == "sqlite":
        database = SqliteDatabase(str(tmp_path / "queue.db"))
        yield SqlHuey("records", database=database, immediate=False)
        return

    if not os.environ.get("TEST_POSTGRES_HOST"):
        pytest.skip("Needs PostgreSQL (TEST_POSTGRES_HOST).")

    from django.db import connection

    from content_studio.contrib.settings.huey import postgres_database

    queue = SqlHuey(
        f"records-{uuid.uuid4().hex}",
        database=postgres_database(connection.settings_dict),
        immediate=False,
    )
    yield queue
    queue.storage.flush_results()
    queue.storage.close()


def fill(huey):
    huey.put_result("djt.old", record(NOW - timedelta(days=8)))
    huey.put_result("djt.recent", record(NOW - timedelta(days=6)))
    huey.put_result("djt.pending", record())
    huey.put_result(
        "djt.link",
        record(
            NOW - timedelta(hours=1),
            task_path=LINK_TASK,
            args=[1, "invite", "https://example.com/set-password?uid=MQ&token=abc"],
        ),
    )
    huey.put_result(
        "djt.root",
        record(
            NOW - timedelta(hours=1),
            task_path=LINK_TASK,
            args=[1, "invite", "https://example.com/"],
        ),
    )
    huey.put_result("other.old", record(NOW - timedelta(days=30)))
    huey.put_result("djt.broken", "not a record")


def keys(huey):
    return sorted(
        k.decode() if isinstance(k, bytes) else k for k in huey.storage.result_items()
    )


def test_old_finished_records_and_links_go(huey):
    fill(huey)

    removed = task_records.prune_task_records(huey, days=7, now=NOW)

    assert removed == 2
    assert keys(huey) == [
        "djt.broken",
        "djt.pending",
        "djt.recent",
        "djt.root",
        "other.old",
    ]


def test_without_retention_only_links_go(huey):
    fill(huey)

    assert task_records.prune_task_records(huey, days=None, now=NOW) == 1
    assert "djt.link" not in keys(huey)
    assert "djt.old" in keys(huey)


def test_the_retention_setting_is_the_default(huey):
    fill(huey)

    with mock.patch.object(cs_settings, "TASK_RECORD_RETENTION", 5):
        task_records.prune_task_records(huey, now=NOW)

    assert "djt.recent" not in keys(huey)
    assert "djt.pending" in keys(huey)


def test_a_malformed_retention_keeps_records(huey, caplog):
    fill(huey)

    with mock.patch.object(cs_settings, "TASK_RECORD_RETENTION", "7"):
        task_records.prune_task_records(huey, now=NOW)

    assert "djt.old" in keys(huey)
    assert "djt.link" not in keys(huey)
    assert "TASK_RECORD_RETENTION" in caplog.text


def test_sql_storage_is_read_in_batches(tmp_path):
    huey = SqlHuey(
        "records", database=SqliteDatabase(str(tmp_path / "q.db")), immediate=False
    )
    for n in range(7):
        huey.put_result(f"djt.{n}", record(NOW - timedelta(days=10)))
    huey.put_result("djt.keep", record())

    with mock.patch.object(task_records, "BATCH_SIZE", 3):
        assert task_records.prune_task_records(huey, days=7, now=NOW) == 7

    assert keys(huey) == ["djt.keep"]


def test_other_queues_are_left_alone(tmp_path):
    database = SqliteDatabase(str(tmp_path / "q.db"))
    ours = SqlHuey("ours", database=database, immediate=False)
    theirs = SqlHuey("theirs", database=database, immediate=False)
    theirs.put_result("djt.old", record(NOW - timedelta(days=30)))

    assert task_records.prune_task_records(ours, days=7, now=NOW) == 0
    assert keys(theirs) == ["djt.old"]


def test_nothing_to_do_without_huey():
    with mock.patch("content_studio.contrib.backups.huey.get_huey", return_value=None):
        assert task_records.prune_task_records() == 0


def test_registering_twice_registers_once():
    huey = MemoryHuey("periodic", immediate=False)

    with mock.patch.object(task_records, "_registered", None):
        assert task_records.register_periodic_task(huey) is huey
        assert task_records.register_periodic_task(huey) is huey

    names = [task.__name__ for task in huey._registry._periodic_tasks]
    assert names.count("task_record_pruning") == 1


def test_the_periodic_task_records_its_run(huey):
    fill(huey)

    with mock.patch("content_studio.contrib.backups.huey.get_huey", return_value=huey):
        task_records.task_record_pruning()

    run = task_records.get_last_run()
    assert run is not None and run.ok

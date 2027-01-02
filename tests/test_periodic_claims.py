"""
Periodic Huey tasks run once per minute however many workers (each with
its own scheduler) share the queue: content_studio.periodic.
"""

import datetime
from unittest import mock

import pytest
from django.test import override_settings
from huey import MemoryHuey, crontab

from content_studio import periodic
from content_studio.dashboard.tasks import hide_task

# claim() closes the scheduler thread's old connections.
pytestmark = pytest.mark.django_db

MINUTE = datetime.datetime(2027, 1, 2, 10, 15)


def scheduler(name="site"):
    """A worker's queue: its own instance, as in another process."""
    huey = MemoryHuey(name, immediate=False)
    periodic.claim_periodic_tasks(huey)
    return huey


def add_task(huey, func, minute="*"):
    return huey.periodic_task(crontab(minute=minute))(func)


def backup():
    pass


def enqueued(schedulers, timestamp=MINUTE):
    return [task.name for huey in schedulers for task in huey.read_periodic(timestamp)]


def test_each_task_is_enqueued_once_per_minute():
    first, second = scheduler(), scheduler()

    for huey in (first, second):
        add_task(huey, backup)

    assert enqueued([first, second]) == ["backup"]
    assert enqueued([first, second]) == []
    assert enqueued([first, second], MINUTE + datetime.timedelta(minutes=1)) == [
        "backup"
    ]


def test_tasks_with_the_same_name_in_other_modules_both_run():
    first, second = scheduler(), scheduler()

    def publish():
        pass

    def other_publish():
        pass

    other_publish.__name__ = "publish"
    other_publish.__module__ = "myproject.tasks"

    for huey in (first, second):
        add_task(huey, publish)
        add_task(huey, other_publish)

    assert sorted(enqueued([first, second])) == ["publish", "publish"]


def test_queues_with_other_names_claim_apart():
    site, other = scheduler("site"), scheduler("other-site")

    for huey in (site, other):
        add_task(huey, backup)

    assert enqueued([site, other]) == ["backup", "backup"]


def test_tasks_not_due_are_left_alone():
    first = scheduler()
    add_task(first, backup, minute="0")

    assert enqueued([first]) == []


def test_hidden_tasks_run_on_every_worker():
    first, second = scheduler(), scheduler()

    def beat():
        pass

    beat.__module__ = "tests.hidden"

    for huey in (first, second):
        add_task(huey, beat)

    hide_task("tests.hidden.beat")

    assert enqueued([first, second]) == ["beat", "beat"]


def test_a_failing_cache_enqueues_anyway(caplog):
    first, second = scheduler(), scheduler()

    for huey in (first, second):
        add_task(huey, backup)

    failing = mock.Mock(add=mock.Mock(side_effect=ConnectionError("down")))

    with mock.patch.object(periodic, "cache", failing):
        assert enqueued([first, second]) == ["backup", "backup"]

    assert "Could not claim the periodic task" in caplog.text


def test_claiming_twice_wraps_once():
    huey = MemoryHuey("site", immediate=False)

    assert periodic.claim_periodic_tasks(huey) is True
    wrapped = huey.read_periodic
    assert periodic.claim_periodic_tasks(huey) is False
    assert huey.read_periodic is wrapped


def test_the_key_holds_the_queue_and_the_full_task_path():
    huey = scheduler("site")
    add_task(huey, backup)

    with mock.patch.object(periodic, "claim", return_value=True) as claim:
        huey.read_periodic(MINUTE)

    claim.assert_called_once_with(
        "site", f"{backup.__module__}.backup", "2027-01-02T10:15"
    )


def test_register_claims_djhuey_queue():
    huey = MemoryHuey("site", immediate=False)

    with mock.patch("content_studio.contrib.backups.huey.get_huey", return_value=huey):
        periodic.register()

    assert huey._content_studio_claims is True


@override_settings(CONTENT_STUDIO={"PERIODIC_TASK_CLAIMS": False})
def test_register_can_be_turned_off():
    huey = MemoryHuey("site", immediate=False)

    with mock.patch("content_studio.contrib.backups.huey.get_huey", return_value=huey):
        periodic.register()

    assert not getattr(huey, "_content_studio_claims", False)


def test_register_leaves_an_immediate_queue_alone():
    huey = MemoryHuey("site", immediate=True)

    with mock.patch("content_studio.contrib.backups.huey.get_huey", return_value=huey):
        periodic.register()

    assert not getattr(huey, "_content_studio_claims", False)


def test_register_without_huey():
    with mock.patch("content_studio.contrib.backups.huey.get_huey", return_value=None):
        periodic.register()

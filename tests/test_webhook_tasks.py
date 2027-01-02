"""Webhook retries and pruning as Huey periodic tasks (no cron needed)."""

import uuid
from datetime import datetime, timedelta
from unittest import mock

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone
from huey import MemoryHuey

from content_studio.webhooks import tasks
from content_studio.webhooks.models import Webhook, WebhookDelivery


@pytest.fixture
def huey():
    huey = MemoryHuey(f"queue-{uuid.uuid4().hex}", immediate=True)

    with mock.patch.object(tasks, "_registered", None):
        tasks.register_periodic_tasks(huey)
        yield huey


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


def periodic(huey, path):
    for task_class in huey._registry._periodic_tasks:
        if huey._registry.task_to_string(task_class) == path:
            return task_class
    raise AssertionError(f"{path} is not registered")


def runs_at(task_class, *args):
    return task_class().validate_datetime(datetime(2027, 1, 2, *args))


def test_both_tasks_are_registered_with_their_schedules(huey):
    retries = periodic(huey, tasks.RETRIES_TASK)
    pruning = periodic(huey, tasks.PRUNING_TASK)

    assert runs_at(retries, 9, 10) and runs_at(retries, 23, 59)
    assert runs_at(pruning, 4, 40)
    assert not runs_at(pruning, 4, 41) and not runs_at(pruning, 16, 40)


def test_registering_twice_does_nothing(huey):
    assert tasks.register_periodic_tasks(MemoryHuey("other")) is huey
    assert len(huey._registry._periodic_tasks) == 2


def test_without_huey_nothing_is_registered():
    with mock.patch.object(tasks, "_registered", None):
        assert tasks.register_periodic_tasks() is None


@pytest.fixture
def webhook(db):
    return Webhook.objects.create(name="site", url="https://hooks.example.com/build")


@pytest.mark.django_db
def test_retries_attempt_the_due_deliveries_only(webhook):
    due = WebhookDelivery.objects.create(
        webhook=webhook, payload={}, next_attempt_at=timezone.now()
    )
    later = WebhookDelivery.objects.create(
        webhook=webhook,
        payload={},
        next_attempt_at=timezone.now() + timedelta(minutes=4),
    )

    with mock.patch("content_studio.webhooks.delivery.deliver", return_value=True) as d:
        assert tasks.webhook_retries() == 1

    d.assert_called_once_with(due.pk)
    assert later.pk not in [call.args[0] for call in d.call_args_list]
    assert tasks.get_last_run(tasks.RETRIES_TASK).ok


@pytest.mark.django_db
def test_retries_are_limited_per_run(webhook):
    for _ in range(3):
        WebhookDelivery.objects.create(
            webhook=webhook, payload={}, next_attempt_at=timezone.now()
        )

    with (
        mock.patch.object(tasks, "RETRY_LIMIT", 2),
        mock.patch("content_studio.webhooks.delivery.deliver", return_value=True),
    ):
        assert tasks.webhook_retries() == 2


@pytest.mark.django_db
def test_two_runs_make_one_attempt_per_delivery(webhook):
    """
    deliver() claims each attempt with an atomic update: a run that read
    the same due deliveries as another (a cron job next to the task)
    makes no second attempt.
    """
    from content_studio.webhooks import delivery as delivery_module

    delivery = WebhookDelivery.objects.create(
        webhook=webhook, payload={}, next_attempt_at=timezone.now()
    )
    with mock.patch.object(delivery_module, "send", return_value=(204, "")) as send:
        first = tasks.webhook_retries()
        second = tasks.webhook_retries()

    assert first + second == 1
    assert send.call_count == 1
    delivery.refresh_from_db()
    assert delivery.status == WebhookDelivery.Status.SUCCESS


@pytest.mark.django_db
def test_pruning_removes_old_finished_deliveries(webhook):
    old = WebhookDelivery.objects.create(
        webhook=webhook, payload={}, status=WebhookDelivery.Status.SUCCESS
    )
    WebhookDelivery.objects.filter(pk=old.pk).update(
        created_at=timezone.now() - timedelta(days=365)
    )

    assert tasks.webhook_pruning() == 1
    assert tasks.get_last_run(tasks.PRUNING_TASK).ok


@pytest.mark.django_db
def test_a_failing_run_is_recorded(webhook):
    with mock.patch(
        "content_studio.webhooks.delivery.deliver_due", side_effect=RuntimeError("x")
    ):
        with pytest.raises(RuntimeError):
            tasks.webhook_retries()

    run = tasks.get_last_run(tasks.RETRIES_TASK)
    assert not run.ok and "RuntimeError" in run.message


@pytest.mark.django_db
def test_the_command_records_its_runs(webhook):
    call_command("content_studio_deliver_webhooks", verbosity=0)

    assert tasks.get_last_run(tasks.RETRIES_TASK).ok
    assert tasks.get_last_run(tasks.PRUNING_TASK).ok

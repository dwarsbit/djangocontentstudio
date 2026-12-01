"""
Tests for the maintenance commands of the status page: registering, the
built-in commands and their counts, running a command (in the request
without a background task backend) and the endpoints.
"""

from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import models as auth_models
from django.core.management.base import CommandError
from django.utils import timezone
from rest_framework.test import APIClient

from content_studio.checks import status_errors
from content_studio.contrib import status
from content_studio.contrib.status import builtin_commands, commands, registry
from content_studio.contrib.status.models import CommandRun
from content_studio.token_backends.jwt import create_access_token

URL = "/api/status/commands"


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")
    return client


@pytest.fixture
def clean_commands():
    """Only the commands the test registers, restored after."""
    saved_commands = commands._commands.copy()
    saved_errors = registry._errors.copy()
    commands._commands.clear()
    registry._errors.clear()
    yield
    commands._commands.clear()
    commands._commands.update(saved_commands)
    registry._errors.clear()
    registry._errors.extend(saved_errors)


@pytest.fixture
def superuser(db):
    return auth_models.User.objects.create_user(
        username="root",
        password="x",
        is_staff=True,
        is_superuser=True,
        first_name="Alex",
        last_name="Morgan",
    )


@pytest.fixture
def editor(db):
    return auth_models.User.objects.create_user(
        username="editor", password="x", is_staff=True
    )


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    """
    Run a command through the endpoint, as the request would: the task
    is enqueued when the transaction commits (the tests' transaction
    never does). Answers the response and the command's latest run.
    """

    def run(user, key, options=None):
        client = client_for(user)

        with django_capture_on_commit_callbacks(execute=True):
            response = client.post(
                f"{URL}/{key}/run", {"options": options or {}}, format="json"
            )

        listed = {entry["key"]: entry for entry in client.get(URL).json()["commands"]}
        entry = listed.get(key)
        return response, entry["last_run"] if entry else None

    return run


calls = []


def greet(loud=False, times=None):
    calls.append({"loud": loud, "times": times})
    return "HELLO" if loud else "hello"


def explode():
    raise CommandError("The index server did not answer.")


# Registering


def test_builtin_commands_are_registered():
    keys = [entry.key for entry in commands.get_commands()]

    assert "content_studio.publish" in keys
    assert "content_studio.deliver_webhooks" in keys
    assert "content_studio.backup" in keys
    assert "content_studio.clean_up" in keys


def test_register_command(clean_commands):
    status.register_command(
        "shop.greet",
        "Greet",
        greet,
        options=[status.CommandOption("loud", "Loudly")],
    )

    entry = commands.get_command("shop.greet")
    assert entry.label == "Greet"
    # Options open the dialog.
    assert entry.confirm is True
    assert status_errors() == []


def test_register_command_errors(clean_commands):
    status.register_command("Shop", "Bad key", greet)
    status.register_command("shop.nothing", "Nothing", None)
    status.register_command(
        "shop.bad_option",
        "Bad option",
        greet,
        options=[status.CommandOption("X y", "x")],
    )
    status.register_command("shop.greet", "Greet", greet)
    status.register_command("shop.greet", "Greet differently", greet)
    status.register_command("shop.missing", "Missing", "no_such_command")

    messages = [message for _id, message in status_errors()]

    assert any("'Shop'" in message for message in messages)
    assert any("shop.nothing" in message for message in messages)
    assert any("shop.bad_option" in message for message in messages)
    assert any("registered twice" in message for message in messages)
    assert any("no_such_command" in message for message in messages)


def test_clean_options():
    entry = commands.Command(
        key="shop.greet",
        label="Greet",
        command=greet,
        options=(
            status.CommandOption("loud", "Loudly"),
            status.CommandOption("times", "Times", type="integer"),
        ),
    )

    assert commands.clean_options(entry, {"loud": 1, "times": "3", "x": 1}) == {
        "loud": True,
        "times": 3,
    }
    assert commands.clean_options(entry, None) == {"loud": False}

    with pytest.raises(Exception):
        commands.clean_options(entry, {"times": -1})


def test_command_line():
    entry = commands.Command(
        key="content_studio.image_sizes",
        label="Make image sizes",
        command="content_studio_image_sizes",
        options=(status.CommandOption("all", "Every size"),),
    )

    assert commands.command_line(entry) == "content_studio_image_sizes"
    assert (
        commands.command_line(entry, {"all": True})
        == "content_studio_image_sizes --all"
    )


def test_keep_output_keeps_the_end():
    text = "x" * (commands.MAX_OUTPUT + 10) + "the end"
    kept = commands.keep_output(text)

    assert len(kept) == commands.MAX_OUTPUT
    assert kept.startswith(commands.TRUNCATED)
    assert kept.endswith("the end")


# The endpoints


def test_list_commands(superuser):
    response = client_for(superuser).get(URL)

    assert response.status_code == 200
    payload = response.json()
    # The test settings have no TASKS backend: runs happen in the request.
    assert payload["in_background"] is False
    clean_up = next(
        entry
        for entry in payload["commands"]
        if entry["key"] == "content_studio.clean_up"
    )
    assert clean_up["destructive"] is True
    assert clean_up["confirm"] is True
    assert clean_up["command"] == ""
    assert {option["name"] for option in clean_up["options"]} >= {
        "notifications",
        "history",
        "uploads",
    }
    publish = next(
        entry
        for entry in payload["commands"]
        if entry["key"] == "content_studio.publish"
    )
    assert publish["command"] == "content_studio_publish"
    assert publish["last_run"] is None


def test_commands_need_the_permission(editor, superuser):
    # Editors do not see the status page at all.
    assert client_for(editor).get(URL).status_code == 403

    with mock.patch(
        "content_studio.admin.ContentStudioSite.has_command_permission",
        side_effect=lambda request, command: command.key != "content_studio.backup",
    ):
        keys = [
            entry["key"] for entry in client_for(superuser).get(URL).json()["commands"]
        ]
        assert "content_studio.backup" not in keys
        assert "content_studio.publish" in keys

        response = client_for(superuser).post(f"{URL}/content_studio.backup/run")
        assert response.status_code == 404


def test_run_a_command_in_the_request(superuser, clean_commands, run):
    calls.clear()
    status.register_command(
        "shop.greet",
        "Greet",
        greet,
        options=[
            status.CommandOption("loud", "Loudly"),
            status.CommandOption("times", "Times", type="integer"),
        ],
    )

    response, last = run(superuser, "shop.greet", {"loud": True})

    assert response.status_code == 200
    # Answered when queued.
    assert response.json()["last_run"]["status"] == "queued"
    assert last["status"] == "succeeded"
    assert last["output"] == "HELLO"
    assert last["options"] == {"loud": True}
    assert last["user"] == "Alex Morgan"
    assert last["duration"] == 0
    assert calls == [{"loud": True, "times": None}]


def test_a_failed_run_keeps_the_error(superuser, clean_commands, run):
    status.register_command("shop.explode", "Explode", explode)

    _response, last = run(superuser, "shop.explode")

    assert last["status"] == "failed"
    assert last["output"] == "The index server did not answer."


def test_a_management_command_with_output(superuser, clean_commands, run):
    status.register_command(
        "shop.prune_previews", "Prune previews", "content_studio_prune_previews"
    )

    _response, last = run(superuser, "shop.prune_previews")

    assert last["status"] == "succeeded"
    assert "Deleted 0 expired shared draft links." in last["output"]


def test_a_failing_management_command_keeps_its_output(superuser, clean_commands, run):
    status.register_command(
        "content_studio.image_sizes", "Image sizes", "content_studio_image_sizes"
    )

    _response, last = run(superuser, "content_studio.image_sizes")

    assert last["status"] == "failed"
    # The test settings have no media library model.
    assert "MEDIA_LIBRARY_MODEL" in last["output"]


def test_one_run_at_a_time(superuser, clean_commands, run):
    status.register_command("shop.greet", "Greet", greet)
    CommandRun.objects.create(
        key="shop.greet",
        status=CommandRun.RUNNING,
        queued_at=timezone.now(),
        started_at=timezone.now(),
    )

    response = client_for(superuser).post(f"{URL}/shop.greet/run")
    assert response.status_code == 409

    # A run that never finished is taken to have died after a while.
    CommandRun.objects.update(started_at=timezone.now() - timedelta(hours=7))
    listed = client_for(superuser).get(URL).json()["commands"][0]
    assert listed["last_run"]["status"] == "failed"

    response, last = run(superuser, "shop.greet")
    assert response.status_code == 200
    assert last["status"] == "succeeded"


def test_bad_options(superuser, clean_commands):
    status.register_command(
        "shop.greet",
        "Greet",
        greet,
        options=[status.CommandOption("times", "Times", type="integer")],
    )

    response = client_for(superuser).post(
        f"{URL}/shop.greet/run", {"options": {"times": "many"}}, format="json"
    )

    assert response.status_code == 400
    assert not CommandRun.objects.exists()


def test_counts(superuser, clean_commands):
    status.register_command(
        "shop.greet",
        "Greet",
        greet,
        options=[
            status.CommandOption("loud", "Loudly", count=lambda: 7),
            status.CommandOption("times", "Times", type="integer"),
        ],
    )
    status.register_command(
        "shop.broken",
        "Broken",
        greet,
        options=[status.CommandOption("loud", "Loudly", count=lambda: 1 / 0)],
    )

    response = client_for(superuser).get(f"{URL}/shop.greet/counts")
    assert response.json() == {"counts": {"loud": 7}}

    response = client_for(superuser).get(f"{URL}/shop.broken/counts")
    assert response.json() == {"counts": {"loud": None}}


def test_unknown_command(superuser):
    assert client_for(superuser).post(f"{URL}/shop.unknown/run").status_code == 404


# The built-in commands


def test_clean_up_counts_and_deletes(superuser, run):
    from content_studio.notifications.models import Notification
    from content_studio.previews.models import PreviewLink

    old = timezone.now() - timedelta(days=400)
    notification = Notification.objects.create(
        recipient=superuser, event="test", read_at=old
    )
    Notification.objects.filter(pk=notification.pk).update(updated_at=old)
    Notification.objects.create(recipient=superuser, event="test")

    counts = (
        client_for(superuser)
        .get(f"{URL}/content_studio.clean_up/counts")
        .json()["counts"]
    )
    assert counts["notifications"] == 1
    assert counts["history"] == 0
    assert counts["uploads"] == 0
    assert counts["previews"] == PreviewLink.objects.count() == 0

    _response, last = run(
        superuser, "content_studio.clean_up", {"notifications": True, "history": False}
    )

    assert last["status"] == "succeeded"
    assert "Deleted 1 notification" in last["output"]
    assert "history" not in last["output"]
    assert Notification.objects.count() == 1


def test_clean_up_with_nothing_ticked():
    assert "nothing was deleted" in builtin_commands.clean_up()


def test_back_up_records_the_user(superuser, run):
    from content_studio.contrib.backups.models import Backup

    _response, last = run(superuser, "content_studio.backup")

    assert last["status"] == "succeeded", last["output"]
    backup = Backup.objects.get()
    assert backup.trigger == Backup.MANUAL
    assert backup.created_by == superuser

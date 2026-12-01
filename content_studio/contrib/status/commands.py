"""
Maintenance commands on the status page: commands an editor runs with a
button, such as making the media library's image sizes again.

Apps register them from their AppConfig.ready() with register_command().
A run is queued as a Django task, so the project's TASKS backend runs it
in the background; without one (Django's ImmediateBackend, or no tasks
framework) it runs in the request that started it. Each command keeps
its latest run, with the output, in a CommandRun record.
"""

import io
import logging
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Callable, Optional, Union

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..._types import StrOrPromise
from .registry import _errors, _valid_key

try:
    from django.tasks import task
except ImportError:  # Django < 6.0
    try:
        from django_tasks import task
    except ImportError:
        task = None

logger = logging.getLogger("content_studio.status")

# The output a run keeps: its end, where the result and errors are.
MAX_OUTPUT = 64 * 1024
TRUNCATED = "[Earlier output left out]\n"

# A run that is still queued or running after this long is taken to have
# died with its worker, and a new run may start.
STALE_AFTER = timedelta(hours=6)

OPTION_TYPES = ("boolean", "integer")
OPTION_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class CommandOption:
    """
    A choice in a command's Run dialog. name is the keyword the command
    takes (the dest of its argument, "all" for --all); label and help
    describe it. type is "boolean" (a checkbox) or "integer" (a number
    field, 0 or more). count, for a boolean, returns how many items the
    option would affect; the dialog shows it next to the box.
    """

    name: str
    label: Any
    help: Any = ""
    type: str = "boolean"
    default: Any = None
    count: Optional[Callable[[], Optional[int]]] = field(default=None, compare=False)


@dataclass(frozen=True)
class Command:
    key: str
    label: Any
    command: Union[str, Callable[..., Optional[str]]]
    description: Any = ""
    options: tuple = ()
    group: Any = None
    icon: Optional[str] = None
    confirm: bool = False
    destructive: bool = False
    long_running: bool = False


class CommandBusy(Exception):
    """The command is already queued or running."""


# Registered commands by key, in registration order.
_commands: dict[str, Command] = {}


def register_command(
    key: str,
    label: StrOrPromise,
    command: Union[str, Callable[..., Optional[str]]],
    description: StrOrPromise = "",
    options: Optional[list[CommandOption]] = None,
    group: Optional[StrOrPromise] = None,
    icon: Optional[str] = None,
    confirm: Optional[bool] = None,
    destructive: bool = False,
    long_running: bool = False,
) -> None:
    """
    Add a command to the Maintenance card of the status page. key is
    lowercase dotted words starting with the app, like "shop.reindex";
    label names the command and description says what it does.

    command is the name of a management command ("shop_reindex"), run
    with call_command() and the chosen options, or a callable taking the
    options as keyword arguments and returning its output as text (or
    None). An exception, CommandError included, makes the run fail.

    options are CommandOption choices for the Run dialog. confirm opens
    the dialog even without options (it does whenever there are options);
    destructive makes its button red, for commands that delete data.
    long_running marks commands that can take minutes: without a task
    backend in the background, the dialog warns that the run may time
    out. icon is a Phosphor icon class; group is the heading the command
    is listed under, by default the name of its app.

    Who may run a command is the admin site's has_command_permission().
    Registering a key twice with different definitions is reported by
    system check content_studio.E047.
    """
    options = tuple(options or ())
    entry = Command(
        key=key,
        label=label,
        command=command,
        description=description,
        options=options,
        group=group,
        icon=icon,
        confirm=bool(options) or bool(destructive) if confirm is None else confirm,
        destructive=destructive,
        long_running=long_running,
    )

    if not _valid_key("Maintenance command", key):
        return

    if not (isinstance(command, str) and command) and not callable(command):
        _errors.append(
            f"Maintenance command {key!r} needs a management command name or a "
            f"callable."
        )
        return

    for option in options:
        if not isinstance(option, CommandOption):
            _errors.append(
                f"Maintenance command {key!r}: options must be CommandOption "
                f"instances, not {option!r}."
            )
            return

        if not OPTION_NAME.match(option.name) or option.type not in OPTION_TYPES:
            _errors.append(
                f"Maintenance command {key!r}: option {option.name!r} needs a "
                f"name like 'all' and a type of {' or '.join(OPTION_TYPES)}."
            )
            return

    existing = _commands.get(key)

    if existing is not None:
        if existing != entry:
            _errors.append(
                f"Maintenance command {key!r} is registered twice with different "
                f"definitions."
            )
        return

    _commands[key] = entry


def get_commands() -> list[Command]:
    return list(_commands.values())


def get_command(key: str) -> Optional[Command]:
    return _commands.get(key)


def unknown_management_commands() -> list[str]:
    """Registered commands naming a management command that does not exist."""
    from django.core.management import get_commands as management_commands

    known = management_commands()

    return [
        f"Maintenance command {entry.key!r} runs {entry.command!r}, which is not "
        f"a management command."
        for entry in _commands.values()
        if isinstance(entry.command, str) and entry.command not in known
    ]


# Options


def clean_options(entry: Command, values) -> dict:
    """The options of a run from the dialog's values: only known ones."""
    if values is None:
        values = {}

    if not isinstance(values, dict):
        raise ValidationError("The options must be an object.")

    cleaned = {}

    for option in entry.options:
        value = values.get(option.name, option.default)

        if option.type == "boolean":
            cleaned[option.name] = bool(value)
            continue

        if value is None or value == "":
            continue

        try:
            number = int(value)
        except (TypeError, ValueError):
            raise ValidationError(
                f"{option.name} must be a whole number.", code="invalid"
            )

        if number < 0:
            raise ValidationError(f"{option.name} must be 0 or more.", code="invalid")

        cleaned[option.name] = number

    return cleaned


def command_line(entry: Command, options: Optional[dict] = None) -> str:
    """The command a run is the same as, for the dialog: "" for a callable."""
    if not isinstance(entry.command, str):
        return ""

    parts = [entry.command]

    for option in entry.options:
        value = (options or {}).get(option.name, option.default)
        flag = "--" + option.name.replace("_", "-")

        if option.type == "boolean" and value:
            parts.append(flag)
        elif option.type == "integer" and value not in (None, ""):
            parts.append(f"{flag} {value}")

    return " ".join(parts)


def get_counts(entry: Command) -> dict[str, Optional[int]]:
    """What each counted option would affect now; None when it cannot say."""
    counts: dict[str, Optional[int]] = {}

    for option in entry.options:
        if option.count is None:
            continue

        try:
            counts[option.name] = option.count()
        except Exception:
            logger.warning(
                "Could not count %s of %s.", option.name, entry.key, exc_info=True
            )
            counts[option.name] = None

    return counts


# Running


def runs_in_background() -> bool:
    """
    Whether runs go to a task backend that runs them in the background,
    rather than in the request (Django's ImmediateBackend, or no tasks
    framework).
    """
    if task is None:
        return False

    try:
        backend = run_maintenance_command.get_backend()
    except Exception:
        return False

    return type(backend).__name__ not in ("ImmediateBackend", "DummyBackend")


def is_busy(run) -> bool:
    from .models import CommandRun

    if run is None or run.status not in (CommandRun.QUEUED, CommandRun.RUNNING):
        return False

    since = run.started_at or run.queued_at
    return since is not None and timezone.now() - since < STALE_AFTER


def start_run(entry: Command, options: dict, user=None):
    """
    Queue a run of the command and enqueue its task once the request's
    transaction commits. Raises CommandBusy when a run is still queued
    or running.
    """
    from .models import CommandRun

    with transaction.atomic():
        run = CommandRun.objects.select_for_update().filter(key=entry.key).first()

        if is_busy(run):
            raise CommandBusy(entry.key)

        if run is None:
            run = CommandRun(key=entry.key)

        run.status = CommandRun.QUEUED
        run.options = options
        run.output = ""
        run.user = user if user is not None and user.pk else None
        run.queued_at = timezone.now()
        run.started_at = None
        run.finished_at = None
        run.save()

    logger.info(
        "%s started the maintenance command %s with %s.",
        getattr(user, "username", None) or "Someone",
        entry.key,
        options,
    )

    def enqueue():
        try:
            run_maintenance_command.enqueue(entry.key)
        except Exception as exc:
            logger.exception("Could not enqueue the maintenance command %s.", entry.key)
            CommandRun.objects.filter(pk=run.pk).update(
                status=CommandRun.FAILED,
                output=f"{type(exc).__name__}: {exc}",
                finished_at=timezone.now(),
            )

    transaction.on_commit(enqueue)
    return run


def keep_output(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text

    return TRUNCATED + text[-(MAX_OUTPUT - len(TRUNCATED)) :]


def execute(entry: Command, options: dict) -> str:
    """Run the command now: its output. Raises when it fails."""
    if not isinstance(entry.command, str):
        return entry.command(**options) or ""

    from django.core.management import call_command

    out = io.StringIO()

    try:
        call_command(entry.command, stdout=out, stderr=out, no_color=True, **options)
    except Exception as exc:
        # The output so far comes with the error.
        raise CommandFailed(out.getvalue(), exc) from exc

    return out.getvalue()


class CommandFailed(Exception):
    def __init__(self, output: str, error: BaseException):
        super().__init__(str(error))
        self.output = output
        self.error = error


def run_command(key: str) -> None:
    """Carry out the queued run of a command (the task)."""
    from django.core.management.base import CommandError

    from .models import CommandRun

    run = CommandRun.objects.filter(key=key).first()

    if run is None or run.status != CommandRun.QUEUED:
        return

    entry = get_command(key)
    run.status = CommandRun.RUNNING
    run.started_at = timezone.now()
    run.save(update_fields=["status", "started_at"])

    if entry is None:
        status = CommandRun.FAILED
        output = f"The maintenance command {key!r} is not registered."
    else:
        try:
            output = execute(entry, run.options or {})
            status = CommandRun.SUCCEEDED
        except CommandFailed as failed:
            status = CommandRun.FAILED
            message = (
                str(failed.error)
                if isinstance(failed.error, CommandError)
                else f"{type(failed.error).__name__}: {failed.error}"
            )
            output = f"{failed.output.rstrip()}\n{message}".strip()
        except Exception as exc:
            status = CommandRun.FAILED
            output = (
                str(exc)
                if isinstance(exc, CommandError)
                else f"{type(exc).__name__}: {exc}"
            )

        if status == CommandRun.FAILED:
            logger.warning("The maintenance command %s failed: %s", key, output)

    CommandRun.objects.filter(pk=run.pk).update(
        status=status,
        output=keep_output(output),
        finished_at=timezone.now(),
    )


class _SynchronousTask:
    """The enqueue interface of a task, running the function in place."""

    def __init__(self, func):
        self.func = func

    def enqueue(self, *args, **kwargs):
        return self.func(*args, **kwargs)


def maintenance_command(key: str) -> None:
    run_command(key)


run_maintenance_command = (
    task(maintenance_command)
    if task is not None
    else _SynchronousTask(maintenance_command)
)

TASK_PATH = f"{__name__}.maintenance_command"


# Reading


def serialize_run(run) -> Optional[dict]:
    if run is None:
        return None

    from .models import CommandRun

    duration = None

    if run.started_at and run.finished_at:
        duration = max(round((run.finished_at - run.started_at).total_seconds()), 0)

    status = run.status

    # A run that never finished counts as failed.
    if status in (CommandRun.QUEUED, CommandRun.RUNNING) and not is_busy(run):
        status = CommandRun.FAILED

    user = run.user

    return {
        "status": status,
        "options": run.options or {},
        "output": run.output,
        "user": (user.get_full_name() or user.get_username()) if user else None,
        "queued_at": run.queued_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "duration": duration,
    }


def serialize_command(entry: Command, run=None) -> dict:
    from .runner import app_name

    group = entry.group

    if not group:
        if isinstance(entry.command, str):
            from django.core.management import get_commands as management_commands

            module = management_commands().get(entry.command, "")
        else:
            module = getattr(entry.command, "__module__", "")

        group = app_name(module) or ""

    return {
        "key": entry.key,
        "label": str(entry.label),
        "description": str(entry.description),
        "group": str(group),
        "icon": entry.icon,
        "confirm": entry.confirm,
        "destructive": entry.destructive,
        "long_running": entry.long_running,
        "command": command_line(entry),
        "options": [
            {
                "name": option.name,
                "label": str(option.label),
                "help": str(option.help),
                "type": option.type,
                "default": option.default,
                "counted": option.count is not None,
                "flag": (
                    "--" + option.name.replace("_", "-")
                    if isinstance(entry.command, str)
                    else None
                ),
            }
            for option in entry.options
        ],
        "last_run": serialize_run(run),
    }


def get_command_list(request) -> dict:
    """The commands the viewer may run, with their latest runs."""
    from ...settings import cs_settings
    from .models import CommandRun

    site = cs_settings.ADMIN_SITE
    allowed = [
        entry for entry in get_commands() if site.has_command_permission(request, entry)
    ]
    runs = {
        run.key: run
        for run in CommandRun.objects.select_related("user").filter(
            key__in=[entry.key for entry in allowed]
        )
    }

    return {
        "in_background": runs_in_background(),
        "commands": [
            serialize_command(entry, runs.get(entry.key)) for entry in allowed
        ],
    }

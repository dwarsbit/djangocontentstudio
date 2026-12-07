"""
The maintenance commands the status page offers out of the box, each
registered when the app it needs is installed: the media library's image
sizes, thumbnails and metadata, publishing on schedule, webhook delivery,
the notification digest, a backup, and cleaning up old data.
"""

from datetime import timedelta

from django.apps import apps
from django.utils import timezone
from django.utils.functional import lazy
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop
from django.utils.translation import ngettext

from ...settings import cs_settings
from .commands import CommandOption, register_command

MEDIA = _("Media library")
PUBLISHING = _("Publishing and delivery")
DATABASE = _("Database")
CLEAN_UP = _("Clean-up")

BACKUP_KEY = "content_studio.backup"
CLEAN_UP_KEY = "content_studio.clean_up"


def _days(text: str, days: int) -> str:
    return gettext(text) % {"days": days}


days_text = lazy(_days, str)


def register_builtin_commands() -> None:
    if cs_settings.MEDIA_LIBRARY_MODEL:
        register_media_commands()

    register_command(
        "content_studio.publish",
        _("Publish scheduled content"),
        "content_studio_publish",
        description=_(
            "Record content that went live or expired on schedule. Also runs "
            "every minute."
        ),
        group=PUBLISHING,
        icon="ph-bold ph-calendar-check",
    )

    if apps.is_installed("content_studio.webhooks"):
        register_command(
            "content_studio.deliver_webhooks",
            _("Deliver webhooks"),
            "content_studio_deliver_webhooks",
            description=_(
                "Send the webhook deliveries that are due and retry failed ones."
            ),
            group=PUBLISHING,
            icon="ph-bold ph-paper-plane-tilt",
        )

    if apps.is_installed("content_studio.notifications"):
        from ...notifications.digest import digest_available

        if digest_available():
            register_command(
                "content_studio.notification_digest",
                _("Send notification digest"),
                "content_studio_send_notification_digest",
                description=_(
                    "Email editors the notifications they have not read. Also "
                    "runs hourly."
                ),
                group=PUBLISHING,
                icon="ph-bold ph-envelope-simple",
                confirm=True,
            )

    if apps.is_installed("content_studio.contrib.backups"):
        register_command(
            BACKUP_KEY,
            _("Back up the database"),
            back_up,
            description=_("Back up every configured database to the backup storage."),
            group=DATABASE,
            icon="ph-bold ph-database",
        )

    options = clean_up_options()

    if options:
        register_command(
            CLEAN_UP_KEY,
            _("Clean up old data"),
            clean_up,
            description=_(
                "Delete notifications, history, audit log entries, logged "
                "emails, draft links and uploads past their retention."
            ),
            options=options,
            group=CLEAN_UP,
            icon="ph-bold ph-broom",
            destructive=True,
        )


def register_media_commands() -> None:
    every = _("Make every size again")

    if cs_settings.IMAGE_SIZES:
        register_command(
            "content_studio.image_sizes",
            _("Make image sizes"),
            "content_studio_image_sizes",
            description=_(
                "Make the configured sizes that are missing or out of date, and "
                "delete sizes no longer configured."
            ),
            options=[
                CommandOption(
                    "all",
                    every,
                    _(
                        "Also sizes that are up to date. Use this after changing "
                        "a size's quality or format. Takes longer."
                    ),
                )
            ],
            group=MEDIA,
            icon="ph-bold ph-images",
            long_running=True,
        )

    if cs_settings.THUMBNAIL_FOLDER:
        register_command(
            "content_studio.thumbnails",
            _("Make thumbnails"),
            "content_studio_thumbnails",
            description=_(
                "Make the list and picker thumbnails of images, PDFs and videos that "
                "have none."
            ),
            options=[
                CommandOption(
                    "all",
                    _("Make every thumbnail again"),
                    _("Also thumbnails that exist. Takes longer."),
                )
            ],
            group=MEDIA,
            icon="ph-bold ph-image",
            long_running=True,
        )

    register_command(
        "content_studio.media_metadata",
        _("Read media metadata"),
        "content_studio_media_metadata",
        description=_(
            "Read the width, height and file size of items that have no metadata."
        ),
        options=[
            CommandOption(
                "all",
                _("Read every item again"),
                _("Also items that have metadata. Takes longer."),
            )
        ],
        group=MEDIA,
        icon="ph-bold ph-file-text",
        long_running=True,
    )


# Backup


def back_up() -> str:
    """Back up every database in BACKUP_DATABASES, as "Back up now"."""
    from django.core.management.base import CommandError
    from django.template.defaultfilters import filesizeformat

    from ..backups.backup import BackupError, clean_uploads, get_databases, make_backup
    from ..backups.models import Backup
    from .models import CommandRun

    run = CommandRun.objects.filter(key=BACKUP_KEY).select_related("user").first()
    user = run.user if run else None
    lines, failed = [], []

    for alias in get_databases():
        try:
            backup = make_backup(alias, Backup.MANUAL, user=user)
        except BackupError as exc:
            failed.append(alias)
            lines.append(f"{alias}: {exc}")
            continue

        lines.append(f"{alias}: {backup.file} ({filesizeformat(backup.size)})")

    clean_uploads()

    if failed:
        raise CommandError(
            "\n".join(lines + [f"The backup of {', '.join(failed)} failed."])
        )

    return "\n".join(lines)


# Clean-up


def clean_up_options() -> list[CommandOption]:
    """A box per kind of old data an installed app keeps."""
    options = []

    if apps.is_installed("content_studio.notifications"):
        rules = []

        if cs_settings.NOTIFICATION_RETENTION is not None:
            rules.append(
                days_text(
                    gettext_noop("Read ones older than %(days)s days"),
                    cs_settings.NOTIFICATION_RETENTION,
                )
            )
        if cs_settings.NOTIFICATION_UNREAD_RETENTION is not None:
            rules.append(
                days_text(
                    gettext_noop("unread ones older than %(days)s days"),
                    cs_settings.NOTIFICATION_UNREAD_RETENTION,
                )
            )

        options.append(
            CommandOption(
                "notifications",
                _("Notifications"),
                lazy(
                    lambda: ", ".join(str(rule) for rule in rules)
                    or gettext("Follows of deleted objects"),
                    str,
                )(),
                default=True,
                count=count_notifications,
            )
        )

    if apps.is_installed("content_studio.history"):
        limit = cs_settings.HISTORY_MAX_VERSIONS
        options.append(
            CommandOption(
                "history",
                _("History versions"),
                (
                    days_text(
                        gettext_noop(
                            "Of deleted objects, and beyond %(days)s versions per object"
                        ),
                        limit,
                    )
                    if limit is not None
                    else _("Of deleted objects")
                ),
                default=True,
                count=count_history,
            )
        )

    if (
        apps.is_installed("content_studio.contrib.audit_log")
        and cs_settings.AUDIT_LOG_KEEP_DAYS is not None
    ):
        options.append(
            CommandOption(
                "audit_log",
                _("Audit log"),
                days_text(
                    gettext_noop("Entries and sign-in events older than %(days)s days"),
                    cs_settings.AUDIT_LOG_KEEP_DAYS,
                ),
                default=True,
                count=count_audit_log,
            )
        )

    if (
        apps.is_installed("content_studio.contrib.email_activity")
        and cs_settings.EMAIL_ACTIVITY_KEEP_DAYS is not None
    ):
        options.append(
            CommandOption(
                "emails",
                _("Email log"),
                days_text(
                    gettext_noop("Logged emails older than %(days)s days"),
                    cs_settings.EMAIL_ACTIVITY_KEEP_DAYS,
                ),
                default=True,
                count=count_emails,
            )
        )

    if apps.is_installed("content_studio.previews"):
        options.append(
            CommandOption(
                "previews",
                _("Shared draft links"),
                _("Links that have expired"),
                default=True,
                count=count_previews,
            )
        )

    options.append(
        CommandOption(
            "uploads",
            _("Unused uploads"),
            _("Files picked in a form but not saved within a day"),
            default=True,
            count=count_uploads,
        )
    )

    return options


def count_notifications() -> int:
    from ...notifications.models import Notification

    count = 0

    for retention, unread in (
        (cs_settings.NOTIFICATION_RETENTION, False),
        (cs_settings.NOTIFICATION_UNREAD_RETENTION, True),
    ):
        if retention is None:
            continue

        cutoff = timezone.now() - timedelta(days=retention)
        count += Notification.objects.filter(
            read_at__isnull=unread, updated_at__lt=cutoff
        ).count()

    return count


def count_history() -> int:
    from ...history.pruning import prune_versions

    return prune_versions(dry_run=True)


def count_audit_log() -> int:
    from django.contrib.admin.models import LogEntry

    from ..audit_log.models import SignInEvent

    cutoff = timezone.now() - timedelta(days=cs_settings.AUDIT_LOG_KEEP_DAYS)

    return (
        LogEntry.objects.filter(action_time__lt=cutoff).count()
        + SignInEvent.objects.filter(created_at__lt=cutoff).count()
    )


def count_emails() -> int:
    from ..email_activity.models import SentEmail

    cutoff = timezone.now() - timedelta(days=cs_settings.EMAIL_ACTIVITY_KEEP_DAYS)
    return SentEmail.objects.filter(created_at__lt=cutoff).count()


def count_previews() -> int:
    from ...previews.models import PreviewLink

    return PreviewLink.objects.filter(expires_at__lte=timezone.now()).count()


def count_uploads() -> int:
    from ...uploads import clear_expired_uploads

    return clear_expired_uploads(dry_run=True)


def clean_up(
    notifications=False,
    history=False,
    audit_log=False,
    emails=False,
    previews=False,
    uploads=False,
) -> str:
    """Delete the old data of the ticked kinds; a line per kind."""
    lines = []

    if notifications:
        from ...notifications.pruning import prune

        removed, follows, subscriptions = prune()
        lines.append(
            ngettext(
                "Deleted %(count)s notification",
                "Deleted %(count)s notifications",
                removed,
            )
            % {"count": removed}
            + gettext(", %(follows)s follows and %(subscriptions)s subscriptions.")
            % {"follows": follows, "subscriptions": subscriptions}
        )

    if history:
        from ...history.pruning import prune_versions

        removed = prune_versions()
        lines.append(
            ngettext(
                "Deleted %(count)s history version.",
                "Deleted %(count)s history versions.",
                removed,
            )
            % {"count": removed}
        )

    if audit_log:
        from ..audit_log.recording import prune

        entries, events = prune()
        lines.append(
            gettext(
                "Deleted %(entries)s audit log entries and %(events)s sign-in "
                "events."
            )
            % {"entries": entries, "events": events}
        )

    if emails:
        from ..email_activity.log import prune

        removed = prune()
        lines.append(
            ngettext(
                "Deleted %(count)s logged email.",
                "Deleted %(count)s logged emails.",
                removed,
            )
            % {"count": removed}
        )

    if previews:
        from ...previews.models import PreviewLink

        removed, _rows = PreviewLink.objects.filter(
            expires_at__lte=timezone.now()
        ).delete()
        lines.append(
            ngettext(
                "Deleted %(count)s expired draft link.",
                "Deleted %(count)s expired draft links.",
                removed,
            )
            % {"count": removed}
        )

    if uploads:
        from ...uploads import clear_expired_uploads

        removed = clear_expired_uploads()
        lines.append(
            ngettext(
                "Deleted %(count)s unused upload.",
                "Deleted %(count)s unused uploads.",
                removed,
            )
            % {"count": removed}
        )

    return "\n".join(lines) or gettext("Nothing was ticked: nothing was deleted.")

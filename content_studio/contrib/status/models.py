from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class CommandRun(models.Model):
    """The latest run of a maintenance command, one per command."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

    STATUSES = [
        (QUEUED, _("Queued")),
        (RUNNING, _("Running")),
        (SUCCEEDED, _("Succeeded")),
        (FAILED, _("Failed")),
    ]

    key = models.CharField(_("command"), max_length=200, unique=True)
    status = models.CharField(_("status"), max_length=20, choices=STATUSES)
    options = models.JSONField(_("options"), default=dict, blank=True)
    output = models.TextField(_("output"), blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("user"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    queued_at = models.DateTimeField(_("queued at"))
    started_at = models.DateTimeField(_("started at"), null=True, blank=True)
    finished_at = models.DateTimeField(_("finished at"), null=True, blank=True)

    class Meta:
        verbose_name = _("maintenance command run")
        verbose_name_plural = _("maintenance command runs")

    def __str__(self):
        return f"{self.key} ({self.status})"

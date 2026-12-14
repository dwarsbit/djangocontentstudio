from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class UserSession(models.Model):
    """
    One login to the admin: the browser and address it is used from,
    when it started and was last used, and whether it ended. Never a
    token: the session id (``sid``) only names the session its tokens
    belong to.
    """

    LOGGED_OUT = "logged_out"
    ENDED = "ended"
    REPLACED = "replaced"

    END_REASONS = [
        # The user logged out in that browser.
        (LOGGED_OUT, _("Logged out")),
        # Logged out from another session on the Security tab.
        (ENDED, _("Logged out from another session")),
        # A password or two-factor change started a new session for the
        # same browser.
        (REPLACED, _("Replaced")),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("user"),
        on_delete=models.CASCADE,
        related_name="+",
    )
    sid = models.CharField(_("session id"), max_length=64, unique=True)
    # The password fingerprint of the session's tokens: a password or
    # two-factor change makes it stale, which ends the session.
    fingerprint = models.CharField(_("fingerprint"), max_length=64, blank=True)
    # "password", "two_factor", "recovery_code", "link" or a login
    # backend's name; empty when not known.
    method = models.CharField(_("method"), max_length=100, blank=True)
    two_factor = models.BooleanField(_("two-factor"), default=False)
    ip_address = models.GenericIPAddressField(_("IP address"), null=True, blank=True)
    user_agent = models.CharField(_("user agent"), max_length=500, blank=True)
    created_at = models.DateTimeField(_("logged in at"), default=timezone.now)
    last_active_at = models.DateTimeField(_("last active at"), default=timezone.now)
    # When its refresh token expires: the session ends then unless used.
    expires_at = models.DateTimeField(_("expires at"))
    ended_at = models.DateTimeField(_("ended at"), null=True, blank=True)
    end_reason = models.CharField(
        _("end reason"), max_length=20, choices=END_REASONS, blank=True
    )

    class Meta:
        verbose_name = _("session")
        verbose_name_plural = _("sessions")
        ordering = ["-last_active_at", "-id"]
        indexes = [
            models.Index(
                fields=["user", "-last_active_at"], name="cs_sessions_user_idx"
            ),
            models.Index(fields=["expires_at"], name="cs_sessions_expires_idx"),
        ]

    def __str__(self):
        return f"{self.sid} ({self.user_id})"

    @property
    def is_ended(self) -> bool:
        return self.ended_at is not None

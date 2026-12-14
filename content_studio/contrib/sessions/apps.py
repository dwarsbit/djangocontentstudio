from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ContentStudioSessionsConfig(AppConfig):
    name = "content_studio.contrib.sessions"
    # Not "sessions", which is django.contrib.sessions'.
    label = "content_studio_sessions"
    # Pinned so the shipped migrations never depend on the project's
    # DEFAULT_AUTO_FIELD.
    default_auto_field = "django.db.models.BigAutoField"
    verbose_name = _("Sessions")

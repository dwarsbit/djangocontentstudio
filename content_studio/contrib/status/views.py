from django.core.exceptions import ValidationError
from django.http import Http404
from django.utils.translation import gettext as _
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ...permissions import IsActiveStaff
from ...settings import cs_settings
from .commands import (
    CommandBusy,
    clean_options,
    get_command,
    get_command_list,
    get_counts,
    serialize_command,
    start_run,
)
from .runner import get_status
from .tasks import get_tasks


class HasStatusPermission(BasePermission):
    """Whoever the admin site's has_status_permission() lets in."""

    def has_permission(self, request, view):
        return bool(cs_settings.ADMIN_SITE.has_status_permission(request))


class StatusViewSet(ViewSet):
    """The system status page."""

    # Explicit, so the project's DEFAULT_PERMISSION_CLASSES never decide.
    permission_classes = [IsActiveStaff, HasStatusPermission]
    renderer_classes = [JSONRenderer]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        admin_site = cs_settings.ADMIN_SITE
        self.authentication_classes = [
            admin_site.token_backend.active_backend.authentication_class
        ]

    def list(self, request):
        """The services with their status, checked at most once a minute."""
        return Response(get_status())

    @action(methods=["post"], detail=False, url_path="refresh")
    def refresh(self, request):
        """Check the services again, now."""
        return Response(get_status(force=True))

    @action(methods=["get"], detail=False, url_path="summary")
    def summary(self, request):
        """The overall status, for the dot on the user menu."""
        status = get_status()

        return Response(
            {"status": status["status"], "checked_at": status["checked_at"]}
        )

    @action(methods=["get"], detail=False, url_path="errors")
    def errors(self, request):
        """The viewer's latest error reports, for the Recent errors card."""
        from ...error_reports.status import get_recent_errors

        return Response(get_recent_errors(request))

    @action(methods=["get"], detail=False, url_path="tasks")
    def tasks(self, request):
        """The pending, finished and recurring tasks."""
        return Response(get_tasks(request))

    def get_allowed_command(self, request, key):
        entry = get_command(key)

        if entry is None or not cs_settings.ADMIN_SITE.has_command_permission(
            request, entry
        ):
            raise Http404

        return entry

    @action(methods=["get"], detail=False, url_path="commands")
    def commands(self, request):
        """The maintenance commands the viewer may run, with their last runs."""
        return Response(get_command_list(request))

    @action(
        methods=["get"],
        detail=False,
        url_path=r"commands/(?P<key>[a-z0-9_.-]+)/counts",
    )
    def command_counts(self, request, key=None):
        """What each counted option of a command would affect, for its dialog."""
        entry = self.get_allowed_command(request, key)

        return Response({"counts": get_counts(entry)})

    @action(
        methods=["post"],
        detail=False,
        url_path=r"commands/(?P<key>[a-z0-9_.-]+)/run",
    )
    def run_command(self, request, key=None):
        """
        Run a maintenance command: queued on the task backend, or run in
        this request without one. Answers the command with its run.
        """
        from .models import CommandRun

        entry = self.get_allowed_command(request, key)

        try:
            options = clean_options(entry, request.data.get("options"))
        except ValidationError as error:
            return Response({"detail": " ".join(error.messages)}, status=400)

        try:
            start_run(entry, options, request.user)
        except CommandBusy:
            return Response(
                {"detail": _("This command is already running.")}, status=409
            )

        run = CommandRun.objects.select_related("user").get(key=entry.key)
        return Response(serialize_command(entry, run))


def set_up_router():
    from ...router import content_studio_router

    content_studio_router.register(
        "api/status", StatusViewSet, basename="content_studio_status"
    )

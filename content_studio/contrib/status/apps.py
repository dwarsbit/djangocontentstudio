from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ContentStudioStatusConfig(AppConfig):
    name = "content_studio.contrib.status"
    label = "content_studio_status"
    verbose_name = _("System status")

    def ready(self):
        from .builtin import register_builtin_services
        from .builtin_commands import register_builtin_commands
        from .commands import TASK_PATH
        from .registry import register_task

        register_builtin_services()
        register_builtin_commands()
        register_task(TASK_PATH, _("Maintenance command"))

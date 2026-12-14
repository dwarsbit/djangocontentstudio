from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class UserPreferences(models.Model):
    """
    An editor's own settings for the admin, chosen on their profile page.
    A user without a row has the defaults.
    """

    class SaveAction(models.TextChoices):
        SAVE = "save", _("Save")
        ADD_ANOTHER = "add_another", _("Save and add another")
        CLOSE = "close", _("Save and close")

    # The user is the primary key: one row per user, and no id field
    # that would depend on the project's DEFAULT_AUTO_FIELD.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="content_studio_preferences",
        verbose_name=_("User"),
    )
    # What the edit page's Save button does; the menu next to it offers
    # the others.
    save_action = models.CharField(
        max_length=20,
        choices=SaveAction.choices,
        default=SaveAction.SAVE,
        verbose_name=_("Default save action"),
    )
    # Whether the main menu and the command palette list the pages the
    # editor opened last (MAIN_MENU_RECENT).
    show_recent = models.BooleanField(default=True, verbose_name=_("Show recent pages"))

    class Meta:
        verbose_name = _("user preferences")
        verbose_name_plural = _("user preferences")

    def __str__(self):
        return str(self.user)


class MenuFavorite(models.Model):
    """
    A model or an object an editor starred: listed in the Favorites
    section of the main menu, in the editor's order.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="content_studio_menu_favorites",
        verbose_name=_("User"),
    )
    # The model's label ("blog.article").
    model = models.CharField(max_length=100, verbose_name=_("Model"))
    # The object's primary key; empty for the model itself.
    object_id = models.CharField(
        max_length=255, blank=True, default="", verbose_name=_("Object")
    )
    # The tenant the object belongs to, for tenant-scoped models: each
    # tenant has its own favorites. Empty otherwise.
    tenant = models.CharField(
        max_length=255, blank=True, default="", verbose_name=_("Tenant")
    )
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created"))

    class Meta:
        verbose_name = _("menu favorite")
        verbose_name_plural = _("menu favorites")
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "model", "object_id", "tenant"],
                name="content_studio_menu_favorite_unique",
            )
        ]

    def __str__(self):
        return f"{self.model} {self.object_id}".strip()

from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsActiveStaff(BasePermission):
    """
    The Django admin's gate: an authenticated, active staff user. Every
    Content Studio endpoint that is not part of signing in requires it.
    """

    def has_permission(self, request, view):
        user = getattr(request, "user", None)

        return bool(user and user.is_authenticated and user.is_active and user.is_staff)


class ModelStudioPermissions(BasePermission):
    """
    Permission class that delegates to the registered model studio.

    Model-level checks happen in has_permission, per-object checks in
    has_object_permission — the same hooks the model studio exposes, so
    custom per-object permission overrides are enforced. The default
    implementations check Django's model-level permissions, which keeps
    the out-of-the-box behavior equivalent to DjangoModelPermissions.
    """

    def has_permission(self, request, view):
        admin_model = getattr(view, "_admin_model", None)

        if admin_model is None:
            return False

        if getattr(view, "action", None) == "unique_check":
            # The live duplicate check serves the create form too: an
            # editor who may only add still needs it.
            return admin_model.has_view_permission(
                request
            ) or admin_model.has_add_permission(request)

        if request.method in SAFE_METHODS:
            return admin_model.has_view_permission(request)

        if getattr(view, "action", None) == "condition":
            # A server-side condition of the edit page answers for the
            # create form too, and stores nothing.
            return admin_model.has_view_permission(
                request
            ) or admin_model.has_add_permission(request)

        if getattr(view, "action", None) == "fallbacks":
            # The values the form's empty fields fall back to serve the
            # create form too, and store nothing.
            return admin_model.has_view_permission(
                request
            ) or admin_model.has_add_permission(request)

        if getattr(view, "action", None) == "run_component":
            # Buttons enforce their own allowed_permissions on the
            # object (see form.Button); seeing it is the only gate here.
            return admin_model.has_view_permission(request)

        if getattr(view, "action", None) in (
            "preview",
            "preview_links",
            "revoke_preview_link",
        ):
            # Previewing is part of viewing; the shared link endpoints
            # check the studio's has_share_permission on the object.
            return admin_model.has_view_permission(request)

        if getattr(view, "action", None) == "presence":
            # Announcing that the user has an object open, or left it,
            # is part of viewing it.
            return admin_model.has_view_permission(request)

        if getattr(view, "action", None) == "review":
            # The review endpoint checks each action on the object:
            # submitting needs change permission, deciding Can publish.
            return admin_model.has_view_permission(request)

        if getattr(view, "action", None) == "table_edit":
            # Saving a table cell is a change of that object.
            return admin_model.has_change_permission(request)

        if getattr(view, "action", None) == "bulk":
            # The bulk endpoint enforces its own per-action permissions
            # (see actions.get_bulk_actions); seeing the list is the
            # only gate here.
            return admin_model.has_view_permission(request)

        if getattr(view, "action", None) == "get_related_objects":
            # The relation picker is a read (POST only for its payload):
            # it serves the list filters and both the create and edit
            # forms. The endpoint also requires view permission on the
            # related model.
            return admin_model.has_view_permission(
                request
            ) or admin_model.has_add_permission(request)

        if getattr(view, "action", None) == "import_rows" or (
            getattr(view, "action", None) == "import_status"
            and request.method == "DELETE"
        ):
            # Importing creates and updates objects; each row is checked
            # for the permission it needs. Discarding a checked file is
            # part of importing.
            return admin_model.has_add_permission(
                request
            ) or admin_model.has_change_permission(request)

        if getattr(view, "action", None) == "upload":
            # A file for a FileWidget, picked on the create or the edit
            # page; it changes nothing until the object is saved.
            return admin_model.has_add_permission(
                request
            ) or admin_model.has_change_permission(request)

        if getattr(view, "action", None) == "publishing":
            # Publishing needs the studio's publish permission, which
            # includes change permission.
            has_publish = getattr(admin_model, "has_publish_permission", None)
            return bool(has_publish and has_publish(request))

        if getattr(view, "action", None) in (
            "restore",
            "move",
            "password",
            "password_link",
            "reset_two_factor",
        ):
            # Restoring a trashed object, moving one to another position,
            # setting a user's password and resetting their two-factor
            # login are changes, whatever the HTTP method.
            return admin_model.has_change_permission(request)

        if request.method == "POST":
            return admin_model.has_add_permission(request)

        if request.method in ("PUT", "PATCH"):
            return admin_model.has_change_permission(request)

        if request.method == "DELETE":
            return admin_model.has_delete_permission(request)

        return False

    def has_object_permission(self, request, view, obj):
        admin_model = getattr(view, "_admin_model", None)

        if admin_model is None:
            return False

        if request.method in SAFE_METHODS:
            return admin_model.has_view_permission(request, obj)

        if getattr(request, "method", None) == "POST" and getattr(
            view, "action", None
        ) in ("restore", "move", "password", "password_link", "reset_two_factor"):
            return admin_model.has_change_permission(request, obj)

        if getattr(view, "action", None) in (
            "run_component",
            "presence",
            "review",
            "preview",
            "preview_links",
            "revoke_preview_link",
        ):
            return admin_model.has_view_permission(request, obj)

        if getattr(view, "action", None) == "table_edit":
            return admin_model.has_change_permission(request, obj)

        if getattr(view, "action", None) == "publishing":
            has_publish = getattr(admin_model, "has_publish_permission", None)
            return bool(has_publish and has_publish(request, obj))

        if request.method in ("PUT", "PATCH"):
            return admin_model.has_change_permission(request, obj)

        if request.method == "DELETE":
            return admin_model.has_delete_permission(request, obj)

        return False

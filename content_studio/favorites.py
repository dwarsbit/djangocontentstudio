"""
Favorites: the models and objects an editor starred, listed at the top
of the main menu (MAIN_MENU_FAVORITES).

With the preferences app they are MenuFavorite rows, served here at
api/favorites and kept across browsers; without it the frontend keeps
them in the editor's browser. Either way the list is filtered by what
the editor may see: a model they lost view permission on, an object in
the trash or one of another tenant is left out.
"""

from typing import Any, Optional

from django.apps import apps
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Max
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from .parsers import ObjectJSONParser
from .permissions import IsActiveStaff
from .settings import cs_settings
from .utils import get_tenant_field_name, get_tenant_scoped_queryset

PREFERENCES_APP = "content_studio.preferences"

# Favorites per editor (per tenant): the menu section stays a short list.
MAX_FAVORITES = 50


def favorites_stored() -> bool:
    """Whether favorites are kept on the server: the preferences app."""
    return apps.is_installed(PREFERENCES_APP)


def favorites_info() -> dict[str, Any]:
    """What the main menu needs to know, for the discover data."""
    return {
        "enabled": bool(cs_settings.MAIN_MENU_FAVORITES),
        "stored": bool(cs_settings.MAIN_MENU_FAVORITES) and favorites_stored(),
    }


def recent_info(user=None) -> dict[str, Any]:
    """
    How many recent pages the main menu lists, and whether the editor
    shows them: chosen in their preferences with the preferences app
    ("stored"), in the browser without it.
    """
    try:
        limit = max(int(cs_settings.MAIN_MENU_RECENT or 0), 0)
    except (TypeError, ValueError):
        limit = 0

    stored = apps.is_installed(PREFERENCES_APP)
    show = True

    if stored and limit and user is not None and user.is_authenticated:
        from .preferences.models import UserPreferences

        preferences = UserPreferences.objects.filter(user=user).first()
        show = preferences.show_recent if preferences else True

    return {"limit": limit, "stored": stored, "show": show}


def get_studio(label: str):
    """The registered studio of a model label, or None."""
    try:
        model = apps.get_model(label)
    except (LookupError, ValueError):
        return None, None

    studio = cs_settings.ADMIN_SITE._registry.get(model)

    return model, studio


def request_tenant(request, model) -> str:
    """The tenant an object favorite of this model belongs to."""
    if cs_settings.TENANT_MODEL and get_tenant_field_name(model):
        return request.headers.get("x-dcs-tenant", "") or ""

    return ""


def find_object(request, model, studio, object_id: str):
    """The object as the editor's list would show it, or None (also when
    the studio's has_view_permission refuses it)."""
    queryset = get_tenant_scoped_queryset(request, model, studio.get_queryset(request))

    if getattr(studio, "soft_delete", ""):
        queryset = queryset.filter(**{f"{studio.soft_delete}__isnull": True})

    try:
        obj = queryset.filter(pk=object_id).first()
    except (ValueError, TypeError, DjangoValidationError):
        # A primary key the field cannot take (a word for an integer
        # key, a malformed UUID) matches nothing.
        return None

    # A studio may decide per object too.
    if obj is not None and not studio.has_view_permission(request, obj):
        return None

    return obj


def object_exists(model, object_id: str) -> bool:
    try:
        return model._default_manager.filter(pk=object_id).exists()
    except (ValueError, TypeError, DjangoValidationError):
        return False


def serialize_favorite(favorite, title: str) -> dict[str, Any]:
    return {
        "id": favorite.pk,
        "model": favorite.model,
        "object_id": favorite.object_id or None,
        "title": title,
    }


def resolve(request, favorite) -> Optional[dict[str, Any]]:
    """
    The favorite as the menu shows it, or None when the editor may not
    see it now. Favorites of objects that no longer exist are deleted.
    """
    model, studio = get_studio(favorite.model)

    if studio is None or not studio.has_view_permission(request):
        return None

    if not favorite.object_id:
        return serialize_favorite(favorite, str(model._meta.verbose_name_plural))

    obj = find_object(request, model, studio, favorite.object_id)

    if obj is None:
        if not object_exists(model, favorite.object_id):
            favorite.delete()

        return None

    return serialize_favorite(favorite, str(obj)[:200])


def user_favorites(request):
    """The editor's favorites for the request's tenant, in order."""
    from .preferences.models import MenuFavorite

    tenant = request.headers.get("x-dcs-tenant", "") or ""
    tenants = {"", tenant} if cs_settings.TENANT_MODEL else {""}

    return MenuFavorite.objects.filter(user=request.user, tenant__in=tenants)


class FavoritesViewSet(ViewSet):
    permission_classes = [IsActiveStaff]
    parser_classes = [ObjectJSONParser]
    renderer_classes = [JSONRenderer]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        admin_site = cs_settings.ADMIN_SITE
        self.authentication_classes = [
            admin_site.token_backend.active_backend.authentication_class
        ]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)

        if not cs_settings.MAIN_MENU_FAVORITES or not favorites_stored():
            raise NotFound()

    def list(self, request):
        items = [resolve(request, favorite) for favorite in user_favorites(request)]

        return Response([item for item in items if item is not None])

    def create(self, request):
        """Star a model (no object_id) or an object."""
        from .preferences.models import MenuFavorite

        label = str(request.data.get("model") or "").lower()
        object_id = request.data.get("object_id")
        object_id = "" if object_id in (None, "") else str(object_id)
        model, studio = get_studio(label)

        if studio is None or not studio.has_view_permission(request):
            raise NotFound()

        tenant = ""

        if object_id:
            obj = find_object(request, model, studio, object_id)

            if obj is None:
                raise NotFound()

            # The key as the database returns it ("7", not "07").
            object_id = str(obj.pk)
            tenant = request_tenant(request, model)
            title = str(obj)[:200]
        else:
            title = str(model._meta.verbose_name_plural)

        with transaction.atomic():
            existing = MenuFavorite.objects.filter(
                user=request.user, model=label, object_id=object_id, tenant=tenant
            ).first()

            if existing:
                return Response(serialize_favorite(existing, title))

            if user_favorites(request).count() >= MAX_FAVORITES:
                raise ValidationError(
                    {
                        "detail": _("You can keep up to %(count)s favorites.")
                        % {"count": MAX_FAVORITES}
                    }
                )

            last = MenuFavorite.objects.filter(user=request.user).aggregate(
                last=Max("position")
            )["last"]
            favorite = MenuFavorite.objects.create(
                user=request.user,
                model=label,
                object_id=object_id,
                tenant=tenant,
                position=0 if last is None else last + 1,
            )

        return Response(
            serialize_favorite(favorite, title), status=status.HTTP_201_CREATED
        )

    def destroy(self, request, pk=None):
        from .preferences.models import MenuFavorite

        try:
            deleted, _ = MenuFavorite.objects.filter(
                user=request.user, pk=int(pk or 0)
            ).delete()
        except (TypeError, ValueError):
            raise NotFound()

        if not deleted:
            raise NotFound()

        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(methods=["post"], detail=False, url_path="order")
    def order(self, request):
        """Put the editor's favorites in the order of `ids`."""
        from .preferences.models import MenuFavorite

        ids = request.data.get("ids")

        if not isinstance(ids, list):
            raise ValidationError({"ids": "A list of favorite ids is required."})

        try:
            ids = [int(value) for value in ids]
        except (TypeError, ValueError):
            raise ValidationError({"ids": "A list of favorite ids is required."})

        favorites = {
            favorite.pk: favorite
            for favorite in MenuFavorite.objects.filter(user=request.user)
        }
        # Those left out keep their place after the listed ones.
        ordered = [favorites[pk] for pk in ids if pk in favorites]
        rest = [f for pk, f in favorites.items() if pk not in set(ids)]
        rest.sort(key=lambda f: (f.position, f.pk))

        changed = []

        for position, favorite in enumerate(ordered + rest):
            if favorite.position != position:
                favorite.position = position
                changed.append(favorite)

        MenuFavorite.objects.bulk_update(changed, ["position"])

        return self.list(request)


def set_up_router():
    from .router import content_studio_router

    content_studio_router.register(
        "api/favorites", FavoritesViewSet, basename="content_studio_favorites"
    )

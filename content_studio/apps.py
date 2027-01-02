from django.apps import AppConfig
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from packaging.version import Version
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from . import VERSION
from .filters import LookupFilter
from .paginators import ContentPagination
from .settings import cs_settings
from .utils import (
    is_runserver,
    get_latest_version,
    is_newer_version,
    get_tenant_scoped_queryset,
    is_jsonable,
    normalize_version,
    safe_link_url,
)


class DjangoContentStudioConfig(AppConfig):
    name = "content_studio"
    label = "content_studio"
    initialized = False

    def ready(self):
        from django.utils.module_loading import autodiscover_modules

        from django.db.models.signals import post_delete, post_save, pre_save

        from . import checks  # noqa: F401 -- registers the system checks
        from .devtools import install_log_handler
        from .media_library.cropping import delete_original
        from .media_library.sizes import (
            delete_sizes_of_deleted_item,
            remember_stored_sizes,
            update_sizes_of_saved_item,
        )
        from .thumbnails import (
            delete_thumbnails_of_deleted_item,
            enqueue_thumbnails_of_saved_item,
        )
        from .utils import log

        # Import every app's admin module (where Content Studio
        # registrations live) before building the studio's API, so the
        # position of apps in INSTALLED_APPS does not affect what is
        # registered.
        autodiscover_modules("admin")

        # A deleted media item's thumbnails go with it.
        post_delete.connect(
            delete_thumbnails_of_deleted_item,
            dispatch_uid="content_studio_delete_thumbnails",
        )
        # A saved PDF or video gets a task that makes its thumbnails.
        post_save.connect(
            enqueue_thumbnails_of_saved_item,
            dispatch_uid="content_studio_enqueue_thumbnails",
        )

        # Set up the admin site routes and content CRUD APIs in every
        # context (runserver, WSGI/ASGI, management commands, tests) so
        # the routes always exist.
        admin_site = cs_settings.ADMIN_SITE
        admin_site.setup()

        # A cropped media item's original goes with the item.
        post_delete.connect(
            delete_original, dispatch_uid="content_studio_delete_media_original"
        )

        # Image sizes follow the item: made after a change, deleted
        # with it.
        pre_save.connect(
            remember_stored_sizes, dispatch_uid="content_studio_remember_image_sizes"
        )
        post_save.connect(
            update_sizes_of_saved_item,
            dispatch_uid="content_studio_update_image_sizes",
        )
        post_delete.connect(
            delete_sizes_of_deleted_item,
            dispatch_uid="content_studio_delete_image_sizes",
        )
        self._create_crud_api()

        # Publishing: the "Can publish" permissions after migrate, and the
        # run every minute that records content going live (Huey), on
        # the status page too.
        from django.db.models.signals import post_migrate

        from .publishing import (
            create_permissions,
            register_periodic_task,
            register_status,
        )

        post_migrate.connect(
            create_permissions, dispatch_uid="content_studio_publish_permissions"
        )
        register_status()
        register_periodic_task()

        # Finished Django task records leave Huey's storage after
        # TASK_RECORD_RETENTION days.
        from . import task_records

        queue = task_records.register_periodic_task()

        if queue is not None:
            task_records.register_status(queue)

        # The worker heartbeat of the health checks, on the task
        # adapters' workers (Huey's consumer).
        from .health.heartbeat import connect_adapters

        connect_adapters()

        # Huey's periodic tasks run once per minute, not once per worker.
        from .periodic import register as claim_periodic_tasks

        claim_periodic_tasks()

        # Warnings and errors of Content Studio's loggers show in the
        # developer tools while they are on.
        install_log_handler()

        # Error reports (ERROR_REPORTS): the handler or Sentry, while
        # DEBUG is off.
        from .error_reports import set_up as set_up_error_reports

        set_up_error_reports()

        # The boot log and PyPI version check are decorative: show them
        # in interactive server mode only.
        if not is_runserver() or self.initialized:
            return

        self.initialized = True

        log("")
        log("[bold magenta]━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[/bold magenta]")
        log("[bold cyan]Django Content Studio[/bold cyan]")

        # Check for a newer release; an installed pre-release also hears
        # about newer pre-releases.
        current_version = normalize_version(VERSION)
        latest_version = get_latest_version(
            include_prereleases=Version(VERSION).is_prerelease
        )
        if latest_version and is_newer_version(latest_version, VERSION):
            log("[yellow]⚠️  New version available[/yellow]")
            log(
                f"Current: [bold]{current_version}[/bold] → Latest: "
                f"{normalize_version(latest_version)}"
            )
        else:
            log(f"[bold]Version {current_version}[/bold]")
        log("[bold magenta]━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[/bold magenta]")

        log(":mag:", "Discovering admin models...")
        registered_models = len(cs_settings.ADMIN_SITE._registry)
        log(
            ":white_check_mark:",
            f"[green]Found {registered_models} admin models[/green]",
        )
        log(":white_check_mark:", "[green]Created CRUD API[/green]")

        log("\n")

    def _create_crud_api(self):
        from .utils import log

        for model, admin_model in cs_settings.ADMIN_SITE._registry.items():
            self._create_view_set(model, admin_model)

            inlined = set()

            for inline in admin_model.inlines:
                # A model inlined twice on the same studio, or an inline
                # whose link to the parent cannot be found, is reported
                # by the system checks (E012, E038); registering it
                # would crash before the checks can run.
                if inline.model in inlined:
                    continue

                inlined.add(inline.model)

                try:
                    self._create_view_set(
                        parent=model, model=inline.model, admin_model=inline
                    )
                except ValueError:
                    continue

        log(
            ":white_check_mark:",
            f"[green]Created CRUD API[/green]",
        )

    def _create_view_set(self, model, admin_model, parent=None):
        from .admin import (
            get_condition_field_names,
            get_form_field_names,
            get_hidden_field_names,
            get_is_singleton,
            get_readonly_field_names,
            get_studio_readonly_fields,
            get_table_display_columns,
            get_write_only_field_names,
            is_computed_column,
        )
        from .date_ranges import list_row_fields
        from .export import fetch_related
        from .fallbacks import (
            get_fallbacks,
            get_rules,
            field_kind,
            related_lookups,
            represent_for,
        )
        from .form import TableColumn
        from .list_views import (
            ROW_ACTIONS,
            get_boards,
            get_calendars,
            get_drag_fields,
            uses_item_display,
        )
        from .viewsets import BaseModelViewSet
        from .router import content_studio_router
        from .serializers import ContentSerializer
        from .translations import build_translation_config, get_search_fields
        from .utils import get_related_field_name, get_tenant_field_name

        inline_parent_fk = None

        if parent:
            # Inlines arrive as classes (ModelStudio.inlines); the viewset
            # needs an instance so permission methods are bound.
            admin_site = cs_settings.ADMIN_SITE
            admin_model = admin_model(parent, admin_site)
            inline_parent_fk = get_related_field_name(admin_model, parent)

        # Ordering is restricted to real model fields: __str__ and
        # computed columns have no queryset equivalent, so ordering by
        # them is dropped instead of raising FieldError.
        model_field_names = {field.name for field in model._meta.get_fields()}
        columns = get_table_display_columns(admin_model)
        # "id" is the pk's usual name, not a guaranteed one.
        allowed_ordering = (["id"] if "id" in model_field_names else []) + ["pk"]
        allowed_ordering += [
            column.field for column in columns if column.field in model_field_names
        ]
        # A sortable_by declaration narrows ordering to exactly those
        # columns; entries without a queryset equivalent are dropped.
        sortable_by = getattr(admin_model, "sortable_by", None)
        if sortable_by is not None:
            allowed_ordering = [
                field for field in sortable_by if field in allowed_ordering
            ]

        class Pagination(ContentPagination):
            page_size = admin_model.list_per_page
            count_mode = getattr(admin_model, "list_count", "exact")
            studio_name = "" if inline_parent_fk else type(admin_model).__name__

        class ViewSet(BaseModelViewSet):
            _model = model
            _admin_model = admin_model
            is_singleton = get_is_singleton(admin_model)
            pagination_class = Pagination
            queryset = _model._default_manager.none()
            search_fields = get_search_fields(admin_model)
            ordering_fields = allowed_ordering
            # Inline viewsets: the FK to the parent model.
            parent_fk = inline_parent_fk
            parent_model = parent

            def get_serializer_class(self):
                user_model = get_user_model()
                excluded_fields = None
                # For list views we include the specified table_display fields.
                if self.action in ROW_ACTIONS and not self.is_singleton:
                    available_fields = ["id", "__str__"] + [
                        column.field for column in columns
                    ]
                    # Rows of a studio with publishing carry their state.
                    if getattr(self._admin_model, "publishing", None):
                        available_fields.append("__publishing__")
                    # Trash rows also carry the removal timestamp.
                    if self.action == "trash" and self._admin_model.soft_delete:
                        available_fields.append(self._admin_model.soft_delete)
                    # Rows carry their resolved list item display when
                    # the list view is enabled.
                    if uses_item_display(self._admin_model):
                        available_fields.append("list_item_display")
                    # A calendar's rows carry its date (and end) fields,
                    # a board's its field.
                    for calendar in get_calendars(self._admin_model):
                        for name in (
                            calendar.resolve_field(self._admin_model),
                            calendar.end,
                        ):
                            if name and name not in available_fields:
                                available_fields.append(name)
                    for board in get_boards(self._admin_model):
                        if board.field and board.field not in available_fields:
                            available_fields.append(board.field)
                    # A range column shows its end field's value too.
                    for name in list_row_fields(self._admin_model, columns):
                        if name not in available_fields:
                            available_fields.append(name)
                    # A translated column carries every language's value
                    # (the serializer adds those kept outside the
                    # model's columns).
                    translation_config = build_translation_config(self._admin_model)

                    if translation_config and not translation_config.adapter.virtual:
                        for name, per_language in translation_config.columns().items():
                            if name in available_fields:
                                available_fields.extend(
                                    column
                                    for column in per_language.values()
                                    if column not in available_fields
                                )
                                # With a column for every language
                                # (title_en, title_nl) the field itself
                                # is no attribute to serialize.
                                if not hasattr(model, name):
                                    available_fields.remove(name)
                # For the user model we exclude the password and the username field.
                elif model is user_model:
                    available_fields = None
                    excluded_fields = ["password"]
                    # Custom user models need not have a username field;
                    # excluding a missing field is an error in DRF.
                    if user_model.USERNAME_FIELD != "username" and any(
                        field.name == "username"
                        for field in user_model._meta.get_fields()
                    ):
                        excluded_fields.append("username")
                # In all other cases we include all fields.
                else:
                    available_fields = "__all__"

                # Model properties are serialized only when the studio
                # names them: as a table column, an edit page field or a
                # read-only field.
                studio_named_properties = frozenset(
                    [column.field for column in columns]
                    + list(get_form_field_names(self._admin_model, self.request))
                    + list(get_readonly_field_names(self._admin_model, self.request))
                )

                studio_write_only_fields = frozenset(
                    get_write_only_field_names(self._admin_model, self._model)
                )

                class Serializer(ContentSerializer):
                    named_properties = studio_named_properties
                    write_only_fields = studio_write_only_fields

                    class Meta:
                        model = self._model
                        fields = available_fields
                        exclude = excluded_fields

                # List rows count each language's empty translated
                # fields, for the Languages column.
                list_translations = (
                    build_translation_config(self._admin_model)
                    if self.action in ROW_ACTIONS and not self.is_singleton
                    else None
                )

                if list_translations is not None:

                    class Serializer(Serializer):  # noqa: F811
                        __languages__ = serializers.SerializerMethodField(
                            method_name="get_languages"
                        )

                        class Meta(Serializer.Meta):
                            fields = list(available_fields) + ["__languages__"]

                        def get_languages(self, obj):
                            return list_translations.missing_counts(obj)

                # List rows carry the values their empty columns fall
                # back to (ModelStudio.fallbacks rules), greyed out in
                # the table.
                row_fallbacks = (
                    [
                        name
                        for name in get_rules(self._admin_model)
                        if name in (available_fields or [])
                    ]
                    if self.action in ROW_ACTIONS and not self.is_singleton
                    else []
                )

                if row_fallbacks:
                    fallback_studio = self._admin_model

                    class Serializer(Serializer):  # noqa: F811
                        __fallbacks__ = serializers.SerializerMethodField(
                            method_name="get_fallbacks"
                        )

                        class Meta(Serializer.Meta):
                            fields = list(Serializer.Meta.fields) + ["__fallbacks__"]

                        def get_fallbacks(self, obj):
                            return represent_for(
                                fallback_studio,
                                obj,
                                self.context.get("request"),
                                row_fallbacks,
                            )

                # With inline editing (or a calendar or board that saves
                # dragged items), list rows say whether the editor may change
                # them (has_change_permission with the object): rows
                # they may not change stay read-only.
                get_table_edit = getattr(self._admin_model, "get_table_edit", None)

                if (
                    self.action in ("list", "calendar", "board")
                    and not self.is_singleton
                    and (
                        (get_table_edit is not None and get_table_edit(self.request))
                        or get_drag_fields(self._admin_model, self.request)
                    )
                ):
                    edit_studio = self._admin_model

                    class Serializer(Serializer):  # noqa: F811
                        __can_change__ = serializers.SerializerMethodField(
                            method_name="get_can_change"
                        )

                        class Meta(Serializer.Meta):
                            fields = list(Serializer.Meta.fields) + ["__can_change__"]

                        def get_can_change(self, obj):
                            return edit_studio.has_change_permission(
                                self.context.get("request"), obj
                            )

                # Rows always carry an "id": models whose primary key has
                # another name get it as an alias of the pk.
                if self._model._meta.pk.name != "id":
                    Serializer = type(
                        str("Serializer"),
                        (Serializer,),
                        {"id": serializers.ReadOnlyField(source="pk")},
                    )

                # Detail views: read-only fields are never written, and
                # each object reports its own so the editor can show
                # them (get_readonly_fields may depend on the object).
                if self.action not in ROW_ACTIONS or self.is_singleton:
                    admin_model = self._admin_model
                    parent_fk = self.parent_fk

                    class DetailSerializer(Serializer):
                        __readonly_fields__ = serializers.SerializerMethodField(
                            method_name="get_readonly_field_list"
                        )
                        # The object's own permissions: a studio may
                        # refuse changing or deleting one object while
                        # allowing the model, so the edit page opens
                        # read-only and hides Delete for it.
                        __permissions__ = serializers.SerializerMethodField(
                            method_name="get_object_permissions"
                        )
                        # The URL of the header's "View on site" button,
                        # or None without one.
                        __view_on_site__ = serializers.SerializerMethodField(
                            method_name="get_view_on_site"
                        )
                        # The state and dates of a studio with
                        # publishing, for the Publishing card; None
                        # without it.
                        __publishing__ = serializers.SerializerMethodField(
                            method_name="get_publishing"
                        )
                        # Whether the object is live and the editor
                        # may share a draft link, for the Preview button;
                        # None for a studio that does not preview.
                        __preview__ = serializers.SerializerMethodField(
                            method_name="get_preview"
                        )
                        # The values the object's empty relation fields
                        # fall back to (ModelStudio.fallbacks).
                        __fallbacks__ = serializers.SerializerMethodField(
                            method_name="get_fallbacks"
                        )

                        def _get_obj(self):
                            return (
                                self.instance
                                if isinstance(self.instance, models.Model)
                                else None
                            )

                        def get_fields(self):
                            fields = super().get_fields()
                            request = self.context.get("request")
                            obj = self._get_obj()

                            # Excluded fields are not on the edit page,
                            # and not sent to the admin either: exclude
                            # keeps a value such as a key out of it.
                            for name in admin_model.exclude or []:
                                fields.pop(name, None)
                            readonly = get_readonly_field_names(
                                admin_model, request, obj
                            )

                            # Only the fields the edit page renders are
                            # written, like the classic admin's form: an
                            # excluded field is not writable through the
                            # API either. Inlines always set their parent.
                            writable = get_form_field_names(admin_model, request, obj)
                            if parent_fk:
                                writable.add(parent_fk)

                            # The tenant comes from the validated tenant
                            # header (see perform_create), never from the
                            # payload: objects cannot be moved or created
                            # into another tenant.
                            tenant_field = get_tenant_field_name(model)

                            for name, field in fields.items():
                                if (
                                    name in readonly
                                    or name not in writable
                                    or name == tenant_field
                                ):
                                    field.read_only = True

                            # A field filled on save may be sent empty,
                            # even when the model requires a value.
                            for name, fallback in get_fallbacks(admin_model).items():
                                field = fields.get(name)

                                if not fallback.on_save or field is None:
                                    continue

                                field.required = False

                                try:
                                    kind = field_kind(model._meta.get_field(name))
                                except FieldDoesNotExist:
                                    kind = None

                                if kind == "many":
                                    field.allow_empty = True
                                elif kind == "text":
                                    field.allow_blank = True
                                else:
                                    field.allow_null = True

                            return fields

                        def get_fallbacks(self, obj):
                            if not isinstance(obj, models.Model):
                                return {}

                            return represent_for(
                                admin_model,
                                obj,
                                self.context.get("request"),
                                rules_only=False,
                            )

                        def to_internal_value(self, data):
                            # Fields the edit page hides for these
                            # values are not written: their stored
                            # values stay, and a required one is not
                            # required while hidden.
                            request = self.context.get("request")
                            names = get_condition_field_names(admin_model, request)

                            if names and hasattr(data, "get"):
                                values = self._condition_values(data, names)
                                for name in get_hidden_field_names(
                                    admin_model, request, values
                                ):
                                    field = self.fields.get(name)
                                    if field is not None:
                                        field.read_only = True

                            return super().to_internal_value(data)

                        def validate(self, attrs):
                            from .date_ranges import range_errors

                            attrs = super().validate(attrs)
                            # A range of days ends on or after its first.
                            errors = range_errors(admin_model, self._get_obj(), attrs)
                            # Options that depend on other form values
                            # (limit_choices_to) fit those values.
                            errors.update(self._dependent_errors(attrs))

                            if errors:
                                raise serializers.ValidationError(errors)

                            return attrs

                        def _dependent_errors(self, attrs):
                            """
                            The fields whose chosen values do not fit the
                            form values their limit_choices_to reads.
                            Values that stay as they are, with the values
                            they depend on, are not checked again: data
                            saved before the limit keeps saving.
                            """
                            from .admin import get_dependent_fields
                            from .dependent_choices import (
                                allows,
                                error_message,
                                referenced_fields,
                            )

                            request = self.context.get("request")
                            limits = get_dependent_fields(admin_model, request)
                            data = getattr(self, "initial_data", None)
                            obj = self._get_obj()
                            errors = {}

                            if not limits or not hasattr(data, "get"):
                                return errors

                            for name, limit in limits.items():
                                field = self.fields.get(name)

                                if (
                                    field is None
                                    or field.read_only
                                    or name not in attrs
                                ):
                                    continue

                                names = referenced_fields(limit)
                                values = self._condition_values(data, [name, *names])

                                if obj is not None and all(
                                    self._same(values[n], self._stored(n, obj))
                                    for n in [name, *names]
                                ):
                                    continue

                                try:
                                    model_field = model._meta.get_field(name)
                                except Exception:
                                    continue

                                if not allows(
                                    limit, model_field, attrs[name], values, request
                                ):
                                    errors[name] = [error_message(model, names)]

                            return errors

                        def _stored(self, name, obj):
                            field = self.fields.get(name)

                            if field is None:
                                return None

                            return self._stored_value(field, name, obj)

                        @staticmethod
                        def _same(a, b):
                            if isinstance(a, list) and isinstance(b, list):
                                return sorted(map(str, a)) == sorted(map(str, b))

                            return a == b or (
                                a is not None and b is not None and str(a) == str(b)
                            )

                        def _condition_values(self, data, names):
                            """
                            The form values conditions read, as the
                            editor has them: what the request writes,
                            else the object's own value (or the field's
                            default on create).
                            """
                            from .conditions import normalize

                            obj = self._get_obj()
                            values = {}

                            for name in names:
                                field = self.fields.get(name)

                                if field is None:
                                    values[name] = None
                                elif not field.read_only and name in data:
                                    values[name] = normalize(data.get(name))
                                else:
                                    values[name] = self._stored_value(field, name, obj)

                            return values

                        def _stored_value(self, field, name, obj):
                            from .conditions import normalize

                            try:
                                if obj is not None:
                                    value = field.get_attribute(obj)
                                else:
                                    # The create form starts from the
                                    # defaults the model payload sends.
                                    model_field = model._meta.get_field(name)
                                    value = model_field.default
                                    if not model_field.has_default() or (
                                        not is_jsonable(value)
                                    ):
                                        return None
                                    return normalize(value)
                            except Exception:
                                return None

                            if value is None:
                                return None

                            try:
                                return normalize(field.to_representation(value))
                            except Exception:
                                return None

                        def get_readonly_field_list(self, obj):
                            return get_studio_readonly_fields(
                                admin_model, self.context.get("request"), obj
                            )

                        def get_publishing(self, obj):
                            from .publishing import get_publishing, serialize_state

                            config = get_publishing(admin_model)

                            if (
                                config is None
                                or not isinstance(obj, models.Model)
                                or not obj.pk
                            ):
                                return None

                            request = self.context.get("request")
                            result = {
                                **serialize_state(config, obj),
                                "can_publish": bool(
                                    admin_model.has_publish_permission(request, obj)
                                ),
                            }

                            from .review import review_enabled

                            if review_enabled(admin_model):
                                from .review.core import get_current
                                from .review.core import serialize as serialize_review

                                result["review"] = serialize_review(
                                    admin_model, request, obj, get_current(obj)
                                )

                            return result

                        def get_view_on_site(self, obj):
                            from .publishing import PUBLISHED, get_publishing, get_state

                            get_url = getattr(admin_model, "get_view_on_site_url", None)

                            if not isinstance(obj, models.Model) or not obj.pk:
                                return None

                            # Content that is not live has no public page,
                            # unless the studio previews it (the button
                            # becomes Preview, which adds a token) or its
                            # view_on_site method returns one.
                            from .previews import preview_enabled

                            config = get_publishing(admin_model)

                            if (
                                config is not None
                                and get_state(config, obj) != PUBLISHED
                                and not preview_enabled(admin_model)
                                and not callable(
                                    getattr(admin_model, "view_on_site", None)
                                )
                            ):
                                return None

                            # A stored value could be a javascript: URL,
                            # which would run when an editor clicks it.
                            return safe_link_url(get_url(obj)) if get_url else None

                        def get_preview(self, obj):
                            from .previews import (
                                is_live,
                                links_installed,
                                preview_enabled,
                            )

                            if (
                                not isinstance(obj, models.Model)
                                or not obj.pk
                                or not preview_enabled(admin_model)
                            ):
                                return None

                            live = is_live(admin_model, obj)

                            return {
                                "live": live,
                                "can_share": bool(
                                    not live
                                    and links_installed()
                                    and admin_model.has_share_permission(
                                        self.context.get("request"), obj
                                    )
                                ),
                            }

                        def get_object_permissions(self, obj):
                            request = self.context.get("request")

                            return {
                                "change": bool(
                                    admin_model.has_change_permission(request, obj)
                                ),
                                "delete": bool(
                                    admin_model.has_delete_permission(request, obj)
                                ),
                            }

                    # Users carry what their edit page offers besides
                    # the fields (setting the password).
                    if model is user_model:

                        class DetailSerializer(DetailSerializer):
                            __user__ = serializers.SerializerMethodField(
                                method_name="get_user_info"
                            )

                            def get_user_info(self, obj):
                                from .users import user_info

                                return user_info(
                                    admin_model, self.context.get("request"), obj
                                )

                    return DetailSerializer

                # Columns backed by a model studio method ship their
                # computed value on every row, through the column's
                # format (TextFormat when unset).
                if self.action in ROW_ACTIONS and not self.is_singleton:
                    method_columns = [
                        column
                        for column in columns
                        if is_computed_column(self._admin_model, column)
                    ]

                    if method_columns:
                        admin_model = self._admin_model
                        attrs = {}

                        for column in method_columns:

                            def get_column_value(
                                self, obj, admin_model=admin_model, column=column
                            ):
                                return getattr(admin_model, column.field)(
                                    obj, self.context.get("request")
                                )

                            attrs[column.field] = serializers.SerializerMethodField(
                                method_name=f"resolve_{column.field}"
                            )
                            attrs[f"resolve_{column.field}"] = get_column_value

                        Serializer = type(str("Serializer"), (Serializer,), attrs)

                # Rows of a studio with publishing carry their state for
                # the Status column.
                if self.action in ROW_ACTIONS and not self.is_singleton:
                    from .publishing import get_publishing, serialize_state

                    publishing_config = get_publishing(self._admin_model)

                    if publishing_config is not None:
                        from .pending import pending_object_ids, uses_pending_changes

                        from .review import review_enabled

                        with_pending = uses_pending_changes(self._admin_model)
                        with_review = review_enabled(self._admin_model)
                        model_class = self._model

                        def get_publishing_state(
                            self,
                            obj,
                            config=publishing_config,
                            with_pending=with_pending,
                            with_review=with_review,
                            model_class=model_class,
                        ):
                            state = serialize_state(config, obj)

                            # Rows in review say so; the requests are
                            # read once per request.
                            if with_review:
                                if "_review_statuses" not in self.context:
                                    from .review.core import current_statuses

                                    self.context["_review_statuses"] = current_statuses(
                                        model_class
                                    )

                                current = self.context["_review_statuses"].get(
                                    str(obj.pk)
                                )
                                state["review"] = (
                                    {"status": current["status"]} if current else None
                                )

                            # Rows with unpublished changes say so; the
                            # ids are read once per request.
                            if with_pending:
                                if "_pending_ids" not in self.context:
                                    self.context["_pending_ids"] = pending_object_ids(
                                        model_class
                                    )

                                state["has_pending"] = (
                                    str(obj.pk) in self.context["_pending_ids"]
                                )

                            return state

                        Serializer = type(
                            str("Serializer"),
                            (Serializer,),
                            {
                                "__publishing__": serializers.SerializerMethodField(
                                    method_name="resolve___publishing__"
                                ),
                                "resolve___publishing__": get_publishing_state,
                            },
                        )

                # When the list view is enabled, every row carries its
                # resolved list item display so the frontend renders fully
                # computed rows (declarative mapping or override).
                if (
                    self.action in ROW_ACTIONS
                    and not self.is_singleton
                    and uses_item_display(self._admin_model)
                ):
                    admin_model = self._admin_model

                    class ListSerializer(Serializer):
                        list_item_display = serializers.SerializerMethodField()

                        def get_list_item_display(self, obj):
                            display = admin_model.get_list_item_display(
                                obj, self.context.get("request")
                            )

                            return {
                                "title": display.title,
                                "description": display.description,
                                "meta": display.meta,
                                "thumbnail": display.thumbnail,
                            }

                    return ListSerializer

                return Serializer

            def get_queryset(self):
                qs = get_tenant_scoped_queryset(
                    self.request,
                    self._model,
                    self._admin_model.get_queryset(self.request),
                )

                # Inline lists only exist in the context of a parent:
                # the parent filter is required and the referenced
                # parent must be visible to the user. The list is
                # filtered here, on the one parent that was checked
                # (LookupFilter skips the parent keys).
                if self.parent_fk and self.action == "list":
                    parent_id = self._get_parent_id()
                    if not parent_id:
                        raise ValidationError(
                            "Filtering by the parent is required on inline endpoints."
                        )
                    self._check_parent_access(parent_id)
                    qs = qs.filter(**{f"{self.parent_fk}__pk": parent_id})

                # Soft delete, when configured: the regular lists exclude
                # trashed objects, the trash (and its export) lists only
                # those, and the restore/permanent-delete actions reach
                # trashed objects unfiltered, as does the unique check (a
                # trashed object still occupies its unique values).
                soft_delete_field = self._admin_model.soft_delete
                in_trash = self.action == "trash" or (
                    self.action == "export"
                    and self.request.query_params.get("export_scope") == "trash"
                )
                if soft_delete_field:
                    if in_trash:
                        qs = qs.filter(**{f"{soft_delete_field}__isnull": False})
                    elif self.action not in (
                        "restore",
                        "destroy_permanently",
                        "unique_check",
                    ):
                        qs = qs.filter(**{f"{soft_delete_field}__isnull": True})

                # Respect the model studio's ordering; fall back to pk so
                # paginated pages are stable (and silent). The trash
                # falls back to most-recently-deleted first, a
                # reorderable list to its manual order.
                reorder_field = self._admin_model.reorder_field
                if self._admin_model.ordering:
                    ordering = self._admin_model.ordering
                elif in_trash and soft_delete_field:
                    ordering = [f"-{soft_delete_field}"]
                elif reorder_field:
                    ordering = [
                        *self._admin_model.reorder_scope,
                        reorder_field,
                        "pk",
                    ]
                else:
                    ordering = ["pk"]
                qs = qs.order_by(*ordering)

                # Lists fetch the related objects their rows show along
                # with the rows, instead of one query per row.
                if self.action in ROW_ACTIONS and not self.is_singleton:
                    qs = fetch_related(self._admin_model, qs, self._get_row_columns())
                    # ... and the objects their empty columns fall back to.
                    selected, prefetched = related_lookups(
                        self._admin_model,
                        [column.field for column in self._get_row_columns()],
                    )
                    if selected:
                        qs = qs.select_related(*selected)
                    if prefetched:
                        qs = qs.prefetch_related(*prefetched)

                return qs

            def _get_row_columns(self):
                """The columns a list row shows: the table columns and,
                with the list view, the list item display's fields."""
                row_columns = list(columns)

                if uses_item_display(self._admin_model):
                    row_columns += [
                        TableColumn(field=field)
                        for field in (
                            self._admin_model.list_item_display or {}
                        ).values()
                        if field
                    ]

                return row_columns

            def get_parent_filter_keys(self):
                """
                The parent keys the viewset filters on itself (lists):
                the foreign key's name and its attname. A foreign key
                named like a reserved query parameter (page, limit,
                search, ...) is only reachable by its attname, since
                the plain name is read as that parameter.
                """
                if self.parent_fk and self.action == "list":
                    return [
                        key
                        for key in (self.parent_fk, f"{self.parent_fk}_id")
                        if key not in LookupFilter.NON_FILTER_FIELDS
                    ]
                return []

            def _get_parent_id(self):
                # Exactly one plain value for the parent: no repeated
                # keys, comma lists or lookups, so the parent that is
                # checked is the only one the list is filtered on.
                params = self.request.query_params
                keys = self.get_parent_filter_keys()
                values = []

                for key in params:
                    name = key.removeprefix(LookupFilter.EXCLUDE_SYMBOL)
                    if name.split("__")[0] not in keys:
                        continue
                    if key not in keys:
                        raise ValidationError(
                            f"Filtering on '{key}' is not allowed on inline endpoints."
                        )
                    values += params.getlist(key)

                if not values:
                    return None
                if len(values) > 1 or "," in values[0]:
                    raise ValidationError("Filter on exactly one parent.")

                try:
                    return self.parent_model._meta.pk.to_python(values[0])
                except DjangoValidationError:
                    raise ValidationError("Invalid parent.")

            def _check_parent_access(self, parent_id):
                from rest_framework.exceptions import PermissionDenied

                parent_admin = cs_settings.ADMIN_SITE._registry.get(self.parent_model)

                # The parent is looked up like the parent studio's own
                # detail endpoint: within the tenant and, with soft delete,
                # outside the trash.
                parents = get_tenant_scoped_queryset(
                    self.request,
                    self.parent_model,
                    (
                        parent_admin.get_queryset(self.request)
                        if parent_admin is not None
                        else None
                    ),
                )
                soft_delete_field = getattr(parent_admin, "soft_delete", "")
                if soft_delete_field:
                    parents = parents.filter(**{f"{soft_delete_field}__isnull": True})
                parent = parents.filter(pk=parent_id).first()

                if (
                    not parent
                    or parent_admin is None
                    or not parent_admin.has_view_permission(self.request, parent)
                ):
                    raise PermissionDenied("Unknown or unauthorized parent.")

            def _check_parent_instance(self, parent_obj):
                from rest_framework.exceptions import PermissionDenied

                parent_admin = cs_settings.ADMIN_SITE._registry.get(self.parent_model)

                if (
                    not parent_obj
                    or parent_admin is None
                    or not parent_admin.has_view_permission(self.request, parent_obj)
                ):
                    raise PermissionDenied("Unknown or unauthorized parent.")

            def get_object(self):
                obj = super().get_object()

                # Inline objects are only reachable through a parent the
                # user can see, on every detail action.
                if self.parent_fk:
                    self._check_parent_instance(getattr(obj, self.parent_fk))

                return obj

            def perform_create(self, serializer):
                # Inline objects cannot be attached to parents the user
                # cannot see.
                if self.parent_fk:
                    self._check_parent_instance(
                        serializer.validated_data.get(self.parent_fk)
                    )

                super().perform_create(serializer)

            def perform_update(self, serializer, **kwargs):
                # ... and cannot be re-attached on update either.
                if self.parent_fk and self.parent_fk in serializer.validated_data:
                    self._check_parent_instance(
                        serializer.validated_data[self.parent_fk]
                    )

                super().perform_update(serializer, **kwargs)

        if parent:
            prefix = f"api/inlines/{parent._meta.label_lower}/{model._meta.label_lower}"
            basename = f"content_studio_api-{parent._meta.label_lower}-{model._meta.label_lower}"
        else:
            prefix = f"api/content/{model._meta.label_lower}"
            basename = f"content_studio_api-{model._meta.label_lower}"

        content_studio_router.register(prefix, ViewSet, basename)

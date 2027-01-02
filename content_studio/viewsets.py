import json
import logging
import operator
import uuid
from contextlib import contextmanager, nullcontext
from functools import reduce, wraps

from django.apps import apps
from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import FieldDoesNotExist
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, models, router, transaction
from django.db.models import Q
from django.http import HttpResponseBase
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.fields import get_error_detail
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.parsers import MultiPartParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from . import third_party
from .conditions import normalize as normalize_pk
from .parsers import ObjectJSONParser
from .actions import (
    EDIT_ACTION_ID,
    EXPORT_ACTION_ID,
    check_object_permissions,
    get_bulk_actions,
    get_single_object_actions,
)
from .admin import get_relation_display_for, is_duplicable
from .dashboard.activity_log import LogEntrySerializer
from .duplication import copy_inline_rows, represent_initial
from .exceptions import DeleteConflict
from .export import export_response, get_export_formats, is_exportable
from .filters import (
    LookupFilter,
    get_custom_filter,
    get_distinct_values,
    get_filter_control,
    get_filter_field_path,
    serialize_options,
)
from .form import Button, ButtonResult
from .permissions import ModelStudioPermissions
from .presence import (
    MAX_OBJECTS,
    MAX_SESSION_LENGTH,
    STATES,
    get_presence,
    heartbeat,
    is_presence_enabled,
    leave,
)
from .reordering import get_reorder_scope
from .serializers import RelatedItemSerializer
from .snapshots import get_tracked_field_names, take_snapshot
from .translations import get_search_fields
from .settings import cs_settings
from .uniqueness import find_duplicate, get_unique_sets
from .users import check_invite_email, invite_new_user, is_user_model
from .signals import (
    CREATED,
    DELETED,
    REORDERED,
    RESTORED,
    UPDATED,
    collect_changes,
    record_change,
)
from .utils import (
    get_tenant_field_name,
    get_tenant_scoped_queryset,
    validate_tenant_access,
)

logger = logging.getLogger("content_studio.viewsets")

# The most chosen objects of a many-to-many field the relations endpoint
# checks at once ("pks").
MAX_RELATED_PKS = 500


def _is_true(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def request_user_pk(request):
    user = getattr(request, "user", None)
    return getattr(user, "pk", None)


def locks_row(method):
    """
    Run a viewset method that reads the object and saves it in a
    transaction holding the object's row lock (BaseModelViewSet.locked_row),
    so two such requests for one object take turns.
    """

    @wraps(method)
    def inner(self, request, *args, **kwargs):
        with self.locked_row():
            return method(self, request, *args, **kwargs)

    return inner


class BaseModelViewSet(ModelViewSet):
    # The pk under its usual URL name: primary keys need not be called id.
    lookup_field = "pk"
    lookup_url_kwarg = "id"
    is_singleton = False
    parser_classes = [ObjectJSONParser]
    renderer_classes = [JSONRenderer]
    permission_classes = [ModelStudioPermissions]
    filter_backends = [SearchFilter, OrderingFilter, LookupFilter]

    def __init__(self, *args, **kwargs):
        # Forward kwargs: action-level overrides (permission_classes,
        # authentication_classes) arrive through the viewset init.
        super(BaseModelViewSet, self).__init__(*args, **kwargs)
        admin_site = cs_settings.ADMIN_SITE

        self.authentication_classes = [
            admin_site.token_backend.active_backend.authentication_class
        ]

    def dispatch(self, request, *args, **kwargs):
        # The request's changes are sent as one content_changed signal.
        with collect_changes(request):
            return super().dispatch(request, *args, **kwargs)

    def get_serializer_context(self):
        # Saves go through the studio's save_model and save_related.
        return {**super().get_serializer_context(), "studio": self._admin_model}

    def list(self, request, *args, **kwargs):
        """
        We overwrite the list method to support singletons. If a singleton
        doesn't exist this will raise a NotFound exception.
        """
        if self.is_singleton:
            # Our retrieve, not DRF's: it adds the save marker and the
            # pending changes, as for any other object.
            return self.retrieve(request, *args, **kwargs)

        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        tenant_id = self.request.headers.get("x-dcs-tenant", None)
        tenant_model = cs_settings.TENANT_MODEL
        model = self.get_queryset().model
        tenant_field_name = get_tenant_field_name(model)
        attrs = {}

        if tenant_model and tenant_field_name:
            # Tenant-scoped models fail closed: the tenant comes from the
            # validated header (the field itself is read-only).
            if not tenant_id:
                raise ValidationError("A tenant is required to create this object.")

            tenant_id = validate_tenant_access(self.request, tenant_id)
            attrs[f"{tenant_field_name}_id"] = tenant_id

        if hasattr(model, cs_settings.CREATED_BY_ATTR):
            attrs[cs_settings.CREATED_BY_ATTR] = self.request.user

        # A new user is invited to set their password: the invite needs
        # an email address.
        check_invite_email(model, serializer.validated_data)

        instance = self._save(serializer, **attrs)
        source = getattr(self, "_duplicate_source", None)
        # The history app keeps the created object's values as its first
        # version.
        after = (
            self._snapshot(serializer.data)
            if apps.is_installed("content_studio.history")
            else None
        )

        if source is None:
            record_change(self.request, instance, CREATED, after=after)
        else:
            record_change(
                self.request,
                instance,
                CREATED,
                f"Duplicated from {source}.",
                after=after,
            )
            self._copy_inline_rows(source, instance)

        invited = (
            invite_new_user(instance, self.request) if is_user_model(model) else None
        )

        self._created_result = (
            self._admin_model.get_created_result(self.request, instance) or invited
        )

    def create(self, request, *args, **kwargs):
        """
        Create the object; what the studio's get_created_result returns
        travels along under __result__, for the editor to show once.
        """
        self._created_result = None
        self._duplicate_source = self._get_duplicate_source(request)

        # A duplicate's inline rows are saved with it, or not at all.
        with (
            transaction.atomic()
            if self._duplicate_source is not None
            else nullcontext()
        ):
            response = super().create(request, *args, **kwargs)

        result = self._created_result

        if result is not None:
            if not isinstance(result, ButtonResult):
                result = ButtonResult(message=result)

            response.data = {**response.data, "__result__": result.serialize()}

        return response

    def _get_duplicate_source(self, request):
        """
        The object a create duplicates: ?duplicate_of=<id>, or None for
        a regular create. The source must be visible to the request,
        like the duplicate action that prefilled the form.
        """
        source_id = request.query_params.get("duplicate_of")

        if source_id is None:
            return None

        if not is_duplicable(self._admin_model):
            raise ValidationError("This model cannot be duplicated.")

        try:
            source = (
                self.get_queryset()
                .filter(pk=self._model._meta.pk.to_python(source_id))
                .first()
            )
        except DjangoValidationError:
            source = None

        if source is None or not self._admin_model.has_view_permission(request, source):
            raise ValidationError("Unknown object to duplicate.")

        return source

    def _copy_inline_rows(self, source, instance):
        """Copy the duplicate_inlines' rows of source to instance."""
        try:
            with transaction.atomic():
                copies = copy_inline_rows(
                    self.request, self._admin_model, source, instance
                )
        except IntegrityError:
            raise ValidationError(
                "The inline rows could not be copied: a unique value is "
                "already taken."
            )
        except DjangoValidationError as error:
            # Refused by the inline studio's save_model.
            raise ValidationError(get_error_detail(error))

        for row in copies:
            record_change(self.request, row, CREATED, f"Duplicated with {instance}.")

    @action(methods=["get"], detail=True, url_path="duplicate")
    def duplicate(self, request, id):
        """
        The initial values of a duplicate of the object, for the create
        form: the studio's get_duplicate_initial in the form's shape.
        Saving goes through create with ?duplicate_of=<id>. Requires add
        permission, and view permission on the object.
        """
        admin_model = self._admin_model

        if not is_duplicable(admin_model):
            raise NotFound("This model cannot be duplicated.")

        obj = self.get_object()

        if not admin_model.has_add_permission(request):
            raise PermissionDenied("Add permission required.")

        initial = admin_model.get_duplicate_initial(request, obj)
        display = get_relation_display_for(self._model, obj, request)

        return Response(
            {
                "initial": represent_initial(self.get_serializer(), initial),
                "source": {"id": obj.pk, "__str__": display.title},
            }
        )

    def _save(self, serializer, **attrs):
        """
        Save the serializer; a database integrity error (a unique
        constraint the serializer could not check, such as a
        conditional one or one that includes the tenant field) is a
        validation error, not a crash, and so is a Django
        ValidationError raised by the studio's save hooks.
        """
        try:
            with transaction.atomic(
                using=router.db_for_write(self.get_queryset().model)
            ):
                return serializer.save(**attrs)
        except IntegrityError:
            # The database's text names constraints and sometimes values,
            # so it goes to the log (and the developer tools), not to the
            # editor.
            logger.warning(
                "Saving %s hit a database constraint.",
                self.get_queryset().model._meta.label,
                exc_info=True,
            )
            raise ValidationError(
                _(
                    "The object could not be saved: it conflicts with an "
                    "existing object."
                )
            )
        except DjangoValidationError as error:
            raise ValidationError(get_error_detail(error))

    def _snapshot(self, data):
        """The tracked fields of a representation (see snapshots.py)."""
        model = self.get_queryset().model
        return take_snapshot(data, model, getattr(self, "_admin_model", None))

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)

        return Response(
            self._with_saved(self._with_pending(serializer.data, instance), instance)
        )

    @contextmanager
    def locked_row(self):
        """
        A transaction holding a lock on the object's row (SELECT ... FOR
        UPDATE), taken before the object is read. Two saves of one object
        at the same moment then take turns: the second reads what the
        first saved, and is compared with it, instead of both reading the
        old values and the last overwriting the first. The lock is a plain
        query by primary key: a studio's get_queryset may use joins,
        DISTINCT or GROUP BY, which FOR UPDATE does not allow; the object
        is still read through get_queryset after it. SQLite has no row
        locks and ignores it.
        """
        model = self._model
        using = router.db_for_write(model)

        with transaction.atomic(using=using):
            rows = model._base_manager.using(using).select_for_update()

            try:
                if not self.is_singleton:
                    rows = rows.filter(pk=self.kwargs[self.lookup_url_kwarg])

                list(rows.values_list("pk", flat=True))
            except (TypeError, ValueError, DjangoValidationError):
                raise NotFound()

            yield

    @locks_row
    def update(self, request, *args, **kwargs):
        """
        Save the object; on a studio with pending_changes, an edit of a
        published object is kept as its unpublished changes instead
        (see content_studio.pending), and the response shows the object
        with them.

        A save from the edit page carries the values its fields were
        loaded with and the fields its editor changed: fields someone
        else saved since are kept, and fields both changed refuse the
        save (409, see content_studio.conflicts).
        """
        from .pending import holds_changes, uses_pending_changes

        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        data, kept, saved = self._merge_edit(request, instance)

        if kept:
            # The kept fields are left out: the object keeps their values.
            partial = True

        serializer = self.get_serializer(instance, data=data, partial=partial)
        serializer.is_valid(raise_exception=True)

        if (
            not self.is_singleton
            and uses_pending_changes(self._admin_model)
            and holds_changes(self._admin_model, instance)
        ):
            from .pending import save as save_pending

            try:
                with transaction.atomic(using=router.db_for_write(self._model)):
                    save_pending(request, self._admin_model, serializer, instance)
            except DjangoValidationError as error:
                raise ValidationError(get_error_detail(error))

            result = self._with_pending(self.get_serializer(instance).data, instance)
        else:
            self.perform_update(serializer)

            if getattr(instance, "_prefetched_objects_cache", None):
                instance._prefetched_objects_cache = {}

            result = dict(serializer.data)

        result = self._with_saved(result, instance)

        if kept:
            from .conflicts import KEPT_KEY

            result[KEPT_KEY] = {"fields": kept, "saved": saved}

        return Response(result)

    def _merge_edit(self, request, instance):
        """
        The values to save, the fields kept from someone else's newer
        save and who made it; raises EditConflict when both changed a
        field.
        """
        from .conflicts import (
            EditConflict,
            is_conflict_detection_enabled,
            merge,
            split_request_data,
            who_saved,
        )

        data, base, changed = split_request_data(request.data)

        if base is None or not is_conflict_detection_enabled(self._admin_model):
            return data, [], None

        serializer = self.get_serializer(instance)
        current = self._with_pending(serializer.data, instance)
        data, kept, conflicts = merge(serializer, data, base, changed, current)

        if conflicts:
            raise EditConflict(conflicts, who_saved(request, instance))

        return data, kept, who_saved(request, instance) if kept else None

    def _with_saved(self, data, instance):
        """
        The edit page's data with the object's save marker, which its
        presence heartbeat compares to learn of newer saves.
        """
        from .conflicts import SAVED_KEY, get_saved_token, is_conflict_detection_enabled

        if not is_conflict_detection_enabled(self._admin_model):
            return data

        return {
            **data,
            SAVED_KEY: get_saved_token(self.request, type(instance), instance.pk),
        }

    def _with_pending(self, data, instance):
        """
        The edit page's representation of the object: on a studio with
        pending_changes, with the object's unpublished changes in place
        of the published values, and what they are under
        __publishing__.pending (else None).
        """
        from .pending import get_pending, overlay, serialize, uses_pending_changes

        if (
            self.is_singleton
            or not isinstance(data.get("__publishing__"), dict)
            or not uses_pending_changes(self._admin_model)
        ):
            return data

        pending = get_pending(instance)
        result = overlay(dict(data), pending)
        result["__publishing__"] = {
            **data["__publishing__"],
            "has_pending": pending is not None,
            "pending": serialize(pending, data),
        }

        return result

    def perform_update(self, serializer, files=None, keep_pending=False):
        # The object's values before and after the save: the activity
        # log names the fields the save changed, and the history app
        # keeps them as a version.
        from .pending import (
            get_pending,
            holds_changes,
            split_data,
            uses_pending_changes,
        )

        before = self._snapshot(serializer.to_representation(serializer.instance))
        # An object saved from its edit page (no longer live) saves the
        # unpublished changes it showed, with their new files: the form
        # sends a file back only to replace it.
        studio = getattr(self, "_admin_model", None)
        pending = (
            get_pending(serializer.instance)
            if not keep_pending
            and studio
            and uses_pending_changes(studio)
            and not holds_changes(studio, serializer.instance)
            else None
        )

        if pending is not None:
            files = {
                name: stored
                for name, stored in split_data(pending)[1].items()
                if name not in serializer.validated_data
            }

        # files: the stored names of new files that unpublished changes
        # kept (see content_studio.pending).
        instance = self._save(serializer, **(files or {}))

        if pending is not None:
            pending.delete()

        # Stamp the editor with a targeted update: a full instance save
        # would race with concurrent edits (lost updates).
        stamp_fields = []

        if hasattr(instance, cs_settings.EDITED_BY_ATTR):
            setattr(instance, cs_settings.EDITED_BY_ATTR, self.request.user)
            stamp_fields.append(cs_settings.EDITED_BY_ATTR)

        if hasattr(instance, cs_settings.EDITED_AT_ATTR):
            setattr(instance, cs_settings.EDITED_AT_ATTR, timezone.now())
            stamp_fields.append(cs_settings.EDITED_AT_ATTR)

        if stamp_fields:
            instance.save(update_fields=stamp_fields)

        # Prefetched relations are stale after the save (DRF clears them
        # only after perform_update); the response reuses this data.
        if getattr(instance, "_prefetched_objects_cache", None):
            instance._prefetched_objects_cache = {}

        after = self._snapshot(serializer.data)
        record_change(self.request, instance, UPDATED, before=before, after=after)

    def perform_destroy(self, instance):
        # With soft_delete configured, deleting moves the object to the
        # trash: the field is stamped instead of the row being removed.
        soft_delete_field = self._admin_model.soft_delete
        if soft_delete_field:
            record_change(self.request, instance, DELETED)
            setattr(instance, soft_delete_field, timezone.now())
            instance.save(update_fields=[soft_delete_field])
            return

        self._delete(instance)

    def _delete(self, instance):
        """
        Delete an object through the studio's delete_model and record
        the change. Objects that refer to it with on_delete=PROTECT or
        RESTRICT block the delete: 409, and the transaction drops the
        recorded change, as it does when delete_model refuses with a
        ValidationError (400).
        """
        try:
            with transaction.atomic(using=router.db_for_write(instance.__class__)):
                record_change(self.request, instance, DELETED)
                self._admin_model.delete_model(self.request, instance)
        except (models.ProtectedError, models.RestrictedError) as error:
            raise DeleteConflict.from_error(error)
        except DjangoValidationError as error:
            raise ValidationError(get_error_detail(error))

    @action(methods=["get"], detail=False, url_path="trash")
    def trash(self, request):
        """
        The model's trash: the soft-deleted objects, most recently
        deleted first. Only exists when the studio configures
        soft_delete; gated by view permission like the list.
        """
        if not self._admin_model.soft_delete:
            raise NotFound("This model has no trash.")

        return self.list(request)

    @action(methods=["get"], detail=False, url_path="calendar")
    def calendar(self, request):
        """
        The objects of a calendar view, as list rows, with the list's
        search and filters: those dated in [from, to) (?view=<key>&
        from=&to=, dates for a DateField and ISO date-times otherwise),
        at most CALENDAR_MAX_ITEMS, or with ?unscheduled=1 those
        without a date, for the calendar's tray. Answers {"results",
        "truncated"} (and "count" for the tray).
        """
        from .list_views import (
            CALENDAR_MAX_ITEMS,
            CALENDAR_MAX_UNSCHEDULED,
            filter_range,
            filter_unscheduled,
            find_calendar,
        )

        view = find_calendar(self._admin_model, request.query_params.get("view"))

        if view is None or self.is_singleton:
            raise NotFound("This model has no such calendar.")

        queryset = self.filter_queryset(self.get_queryset())

        if request.query_params.get("unscheduled"):
            queryset = filter_unscheduled(queryset, self._admin_model, view)
            count = queryset.count()
            rows = list(queryset[:CALENDAR_MAX_UNSCHEDULED])

            return Response(
                {
                    "results": self.get_serializer(rows, many=True).data,
                    "count": count,
                    "truncated": count > len(rows),
                }
            )

        try:
            queryset = filter_range(
                queryset,
                self._admin_model,
                view,
                request.query_params.get("from") or "",
                request.query_params.get("to") or "",
            )
        except ValueError as error:
            raise ValidationError({"from": [str(error)]})

        rows = list(queryset[: CALENDAR_MAX_ITEMS + 1])

        return Response(
            {
                "results": self.get_serializer(
                    rows[:CALENDAR_MAX_ITEMS], many=True
                ).data,
                "truncated": len(rows) > CALENDAR_MAX_ITEMS,
            }
        )

    @action(methods=["get"], detail=False, url_path="board")
    def board(self, request):
        """
        The cards of a board view, as list rows, with the list's search,
        filters and ordering. ?view=<key> answers {"columns": [{"value",
        "label", "count", "results"}]}: each column's count and first
        cards (?show=<value>:<n>, repeated, shows more of a column).
        ?column=<value> (__none__ for the items without a value) with
        ?offset= answers one column's {"results", "count"}.
        """
        from .list_views import (
            BOARD_MAX_PER_COLUMN,
            BOARD_PAGE_SIZE,
            _board_field,
            _column_filter,
            _column_value,
            board_data,
            find_board,
            parse_board_limits,
        )

        view = find_board(self._admin_model, request.query_params.get("view"))

        if view is None or self.is_singleton:
            raise NotFound("This model has no such board.")

        field = _board_field(self._model, view.field)

        if field is None:
            raise NotFound("This model has no such board.")

        queryset = self.filter_queryset(self.get_queryset())
        column = request.query_params.get("column")

        if column is not None:
            try:
                value = _column_value(field, column)
                offset = max(int(request.query_params.get("offset") or 0), 0)
            except ValueError as error:
                raise ValidationError({"column": [str(error)]})

            queryset = queryset.filter(_column_filter(field, value))
            rows = list(queryset[offset : offset + BOARD_PAGE_SIZE])

            return Response(
                {
                    "results": self.get_serializer(rows, many=True).data,
                    "count": queryset.count(),
                }
            )

        limits = parse_board_limits(request.query_params.getlist("show"))
        columns = board_data(queryset, self._admin_model, request, view, limits)

        return Response(
            {
                "columns": [
                    {
                        "value": column["value"],
                        "label": column["label"],
                        "count": column["count"],
                        "results": self.get_serializer(column["rows"], many=True).data,
                    }
                    for column in columns
                ],
                "max_per_column": BOARD_MAX_PER_COLUMN,
            }
        )

    @action(methods=["get"], detail=False, url_path="export")
    def export(self, request):
        """
        The list as a download: ?export_format=csv|xlsx, with the list's
        search, filters and ordering, every page. ?export_scope=trash
        exports the trash instead. Only exists when the studio offers
        export; gated by view permission like the list.
        """
        mode = request.query_params.get("export_mode")

        if mode in ("import", "template"):
            return self._import_export(request, template=mode == "template")

        if not is_exportable(self._admin_model):
            raise NotFound("This model cannot be exported.")

        export_format = self._get_export_format(request.query_params)

        if request.query_params.get("export_scope") == "trash" and (
            not self._admin_model.soft_delete
        ):
            raise NotFound("This model has no trash.")

        queryset = self.filter_queryset(self.get_queryset())

        return export_response(self._admin_model, request, queryset, export_format)

    def _import_export(self, request, template: bool):
        """
        ?export_mode=import: the list (search, filters and ordering) as
        an import reads it back; ?export_mode=template: its header row.
        Only exists when the studio offers import.
        """
        from .importing import (
            get_import_formats,
            get_template_formats,
            is_importable,
            raw_export_response,
        )

        if not is_importable(self._admin_model):
            raise NotFound("This model cannot be imported.")

        formats = get_template_formats() if template else get_import_formats()
        export_format = request.query_params.get("export_format") or "csv"

        if export_format not in formats:
            raise ValidationError(
                f"Unknown or unavailable export format {export_format!r}."
            )

        queryset = None if template else self.filter_queryset(self.get_queryset())

        return raw_export_response(self._admin_model, request, queryset, export_format)

    @action(
        methods=["post"],
        detail=False,
        url_path="import",
        parser_classes=[MultiPartParser, ObjectJSONParser],
    )
    def import_rows(self, request):
        """
        Import a file: "file" (CSV, Excel or JSON), "preview" to check it
        without saving, "skip_errors" to import the valid rows when some
        fail. Files with many rows run as a task when the task backend
        runs in the background: the response is the job (202), and
        "job" instead of "file" imports a previewed job's file. Gated
        by add or change permission; each row by the permission it needs.
        """
        from .importing import (
            DONE,
            ImportFileError,
            Importer,
            create_job,
            detect_format,
            file_max_rows,
            is_importable,
            public_state,
            read_rows,
            restart_job,
            runs_in_background,
        )

        if not is_importable(self._admin_model):
            raise NotFound("This model cannot be imported.")

        preview = _is_true(request.data.get("preview"))
        skip_errors = _is_true(request.data.get("skip_errors"))
        job_id = request.data.get("job")

        if job_id:
            state = self._get_import_job(job_id)

            if state["status"] != DONE or not state["preview"]:
                raise ValidationError("This import was not previewed.")

            if preview:
                return Response({"job": public_state(state)})

            return Response(
                {"job": public_state(restart_job(state, skip_errors=skip_errors))},
                status=202,
            )

        file = request.FILES.get("file")

        if file is None:
            raise ValidationError({"file": ["No file was submitted."]})

        max_size = cs_settings.IMPORT_MAX_SIZE

        if max_size is not None and file.size > max_size:
            from django.template.defaultfilters import filesizeformat

            raise ValidationError(
                {
                    "file": [
                        _("The file is too large; it can be %(size)s at most.")
                        % {"size": filesizeformat(max_size)}
                    ]
                }
            )

        try:
            file_format = detect_format(file.name)
            content = file.read()
            # Stops at the first row too many, before parsing the rest.
            headers, rows = read_rows(content, file_format, file_max_rows())
        except ImportFileError as error:
            raise ValidationError({"file": [str(error)]})

        task_rows = cs_settings.IMPORT_TASK_ROWS
        max_rows = cs_settings.IMPORT_MAX_ROWS
        background = runs_in_background()

        if background and (
            (task_rows is not None and len(rows) >= task_rows)
            or (max_rows is not None and len(rows) > max_rows)
        ):
            state = create_job(
                request,
                self._admin_model,
                content,
                file_format,
                file.name,
                len(rows),
                preview=preview,
                skip_errors=skip_errors,
            )
            return Response({"job": public_state(state)}, status=202)

        if max_rows is not None and len(rows) > max_rows:
            raise ValidationError(
                {
                    "file": [
                        _(
                            "The file has %(count)s rows; at most %(max)s can "
                            "be imported at once. Split it into smaller files."
                        )
                        % {"count": f"{len(rows):,}", "max": f"{max_rows:,}"}
                    ]
                }
            )

        importer = Importer(self, headers, rows, file_format)

        return Response(
            {"result": importer.run(preview=preview, skip_errors=skip_errors)}
        )

    @action(
        methods=["get", "delete"],
        detail=False,
        url_path="import/(?P<job_id>[^/]+)",
    )
    def import_status(self, request, job_id):
        """
        An import job's progress and, once done, its result. DELETE
        discards a checked file that will not be imported.
        """
        from .importing import DONE, FAILED, discard_job, public_state

        state = self._get_import_job(job_id)

        if request.method == "DELETE":
            # Only a check that finished: a running job still needs its
            # file, and an import that ran removed it already.
            if state["status"] in (DONE, FAILED):
                discard_job(state)

            return Response(status=204)

        return Response({"job": public_state(state)})

    def _get_import_job(self, job_id):
        """An import job of this model, started by the request's user."""
        from .importing import is_importable, load_state

        if not is_importable(self._admin_model):
            raise NotFound("This model cannot be imported.")

        state = load_state(job_id)

        if (
            state is None
            or state.get("user") != str(request_user_pk(self.request))
            or state.get("model") != self._model._meta.label_lower
            or state.get("tenant") != self.request.headers.get("x-dcs-tenant")
        ):
            raise NotFound("Unknown import.")

        return state

    def _get_export_format(self, params):
        export_format = params.get("export_format") or "csv"

        if export_format not in get_export_formats():
            raise ValidationError(
                f"Unknown or unavailable export format {export_format!r}."
            )

        return export_format

    @action(methods=["post"], detail=True, url_path="restore")
    @locks_row
    def restore(self, request, id):
        """
        Restore a soft-deleted object: clears the soft delete field and
        moves the object back into the lists. Restoring is a change, and
        is gated by change permission on the object.
        """
        soft_delete_field = self._admin_model.soft_delete

        if not soft_delete_field:
            raise NotFound("This model has no trash.")

        instance = self.get_object()
        setattr(instance, soft_delete_field, None)

        # A unique constraint that only holds among live objects (a
        # condition on the soft delete field) refuses the restore when a
        # live object took the value meanwhile: a conflict, not a crash.
        try:
            with transaction.atomic(using=router.db_for_write(instance.__class__)):
                instance.save(update_fields=[soft_delete_field])
        except IntegrityError:
            logger.warning(
                "Restoring %s hit a database constraint.",
                instance._meta.label,
                exc_info=True,
            )
            raise ValidationError(
                _(
                    "The object could not be restored: it conflicts with an "
                    "existing object."
                )
            )

        record_change(self.request, instance, RESTORED, "Restored from trash.")

        return Response({"id": instance.pk, "__str__": str(instance)})

    @action(methods=["post"], detail=True, url_path="publishing")
    @locks_row
    def publishing(self, request, id):
        """
        Change the object's publishing, for the Publishing card:
        {"action": "publish" | "schedule" | "unpublish" |
        "set_unpublish_at" | "publish_changes" | "discard_changes",
        "at": ..., "unpublish_at": ...}. Needs the studio's
        has_publish_permission on the object; discarding unpublished
        changes needs change permission. Answers with the object's new
        state and dates.

        Unpublished changes (pending_changes) are published with
        publish_changes, and saved to the object when it stops being
        live (unpublish, schedule), so the draft keeps them, or when an
        object that was not live with them is published again.
        """
        from . import pending as pending_changes
        from .publishing import PUBLISHED, apply, get_publishing, serialize_state

        config = get_publishing(self._admin_model)

        if config is None:
            raise NotFound("This model has no publishing.")

        instance = self.get_object()
        data = request.data if hasattr(request.data, "get") else {}
        action_name = str(data.get("action") or "")
        uses_pending = pending_changes.uses_pending_changes(self._admin_model)

        if action_name == "discard_changes":
            if not uses_pending:
                raise ValidationError("This model has no unpublished changes.")

            if not self._admin_model.has_change_permission(request, instance):
                raise PermissionDenied()

            pending_changes.discard(request, instance)
            self._withdraw_live_review(request, instance)

            return Response(
                {
                    **serialize_state(config, instance),
                    "has_pending": False,
                    "message": pending_changes.MESSAGE_DISCARDED,
                }
            )

        if not self._admin_model.has_publish_permission(request, instance):
            raise PermissionDenied()

        from .review import get_review, review_enabled

        with_review = review_enabled(self._admin_model)

        if (
            with_review
            and get_review(self._admin_model).required
            and action_name in ("publish", "schedule", "publish_changes")
        ):
            raise ValidationError(
                _("This model is published after review: submit it for review.")
            )

        using = router.db_for_write(self._model)

        if action_name == "publish_changes":
            if not uses_pending:
                raise ValidationError("This model has no unpublished changes.")

            with transaction.atomic(using=using):
                snapshot = self._review_snapshot(instance) if with_review else None
                published = pending_changes.publish(self, instance)

                if published and with_review:
                    from .review.core import close_on_publish

                    close_on_publish(
                        self._admin_model, request, instance, snapshot=snapshot
                    )

            if not published:
                raise ValidationError(_("There are no unpublished changes."))

            return Response(
                {
                    **serialize_state(config, instance),
                    "has_pending": False,
                    "message": "Published changes.",
                }
            )

        was_live = pending_changes.holds_changes(self._admin_model, instance)

        try:
            with transaction.atomic(using=using):
                snapshot = (
                    self._review_snapshot(instance)
                    if with_review and action_name in ("publish", "schedule")
                    else None
                )
                result = apply(self._admin_model, request, instance, action_name, data)

                # Publishing settles a request in review.
                if snapshot is not None:
                    from .review.core import close_on_publish

                    close_on_publish(
                        self._admin_model, request, instance, snapshot=snapshot
                    )

                # No longer live: the object takes its unpublished
                # changes, as a draft or scheduled object would. An
                # object that was not live (it expired with them) goes
                # live with the changes its edit page shows.
                if uses_pending and (not was_live or result.state != PUBLISHED):
                    instance.refresh_from_db()
                    pending_changes.publish(self, instance)
        except DjangoValidationError as error:
            raise ValidationError(get_error_detail(error))

        return Response(
            {
                **serialize_state(config, instance),
                "has_pending": bool(
                    uses_pending and pending_changes.get_pending(instance)
                ),
                "message": result.message,
            }
        )

    def _review_snapshot(self, instance, with_pending=True):
        """The object's values as review compares them: the edit page's
        (with unpublished changes when with_pending), without the
        publishing dates."""
        from .publishing import get_publishing

        data = self.get_serializer(instance).data

        if with_pending:
            data = self._with_pending(data, instance)

        snapshot = self._snapshot(data) or {}
        config = get_publishing(self._admin_model)

        for name in config.field_names if config else ():
            snapshot.pop(name, None)

        return snapshot

    def _withdraw_live_review(self, request, instance):
        """Discarding unpublished changes withdraws their review."""
        from .review import review_enabled

        if not review_enabled(self._admin_model):
            return

        from .review.core import get_current, withdraw

        review = get_current(instance)

        if review is not None and review.live:
            withdraw(self._admin_model, request, instance, review)

    @action(methods=["get", "post"], detail=True, url_path="review")
    def review(self, request, id):
        """
        Review before publishing (the review app). GET answers with the
        current request, the object's version and what changed: against
        the live version (unpublished changes), else against the last
        approved values; ?include=reviewers adds who may be picked.

        POST {"action": "submit" | "withdraw" | "approve" |
        "request_changes", "note", "reviewer", "version", "at",
        "unpublish_at"}: submit needs change permission; approve and
        request_changes need Can publish (and not being the submitter,
        unless self_approval); approve names the version the reviewer
        saw and publishes now, or schedules at "at".
        """
        from . import pending as pending_changes
        from .publishing import PUBLISHED, apply, get_publishing, get_state
        from .publishing import serialize_state
        from .review import review_enabled
        from .review import core as reviewing

        studio = self._admin_model

        if not review_enabled(studio):
            raise NotFound("This model has no review.")

        instance = self.get_object()
        config = get_publishing(studio)
        current = reviewing.get_current(instance)
        snapshot = self._review_snapshot(instance)
        version = reviewing.fingerprint(snapshot)

        def answer(review, message=""):
            return Response(
                {
                    "review": reviewing.serialize(studio, request, instance, review),
                    "publishing": serialize_state(config, instance),
                    "message": message,
                }
            )

        if request.method == "GET":
            live = get_state(config, instance) == PUBLISHED
            pending = (
                pending_changes.get_pending(instance)
                if pending_changes.uses_pending_changes(studio)
                else None
            )

            if live:
                base = "live"
                before = self._review_snapshot(instance, with_pending=False)
            else:
                approved = reviewing.last_approved(instance)
                base = "approved" if approved else None
                before = approved.approved_snapshot if approved else None

            fields = reviewing.changed_fields(before, snapshot)
            result = {
                "review": reviewing.serialize(studio, request, instance, current),
                "version": version,
                "changes": {
                    "base": base,
                    "fields": fields,
                    "before": {name: (before or {}).get(name) for name in fields},
                    "after": {name: snapshot.get(name) for name in fields},
                },
                "has_pending": pending is not None,
                "changed_since_submitted": (
                    reviewing.changed_fields(current.snapshot, snapshot)
                    if current is not None and current.version != version
                    else []
                ),
            }

            if request.query_params.get("include") == "reviewers":
                if not reviewing.may_submit(studio, request, instance):
                    raise PermissionDenied()

                config_review = reviewing.get_review(studio)
                result["reviewers"] = [
                    reviewing.describe(user, request)
                    for user in reviewing.get_reviewers(
                        studio,
                        instance,
                        reviewing.tenant_of(instance),
                        exclude=(None if config_review.self_approval else request.user),
                    )
                ]

            return Response(result)

        data = request.data if hasattr(request.data, "get") else {}
        action_name = str(data.get("action") or "")
        note = data.get("note") or ""

        if not isinstance(note, str):
            raise ValidationError({"note": ["Enter a note."]})

        try:
            if action_name == "submit":
                if not reviewing.may_submit(studio, request, instance):
                    raise PermissionDenied()

                live = get_state(config, instance) == PUBLISHED

                if live and not pending_changes.get_pending(instance):
                    raise ValidationError(
                        _("There are no unpublished changes to review.")
                    )

                reviewer = None

                if data.get("reviewer") not in (None, ""):
                    reviewer = next(
                        (
                            user
                            for user in reviewing.get_reviewers(
                                studio, instance, reviewing.tenant_of(instance)
                            )
                            if str(user.pk) == str(data.get("reviewer"))
                        ),
                        None,
                    )

                    if reviewer is None:
                        raise ValidationError(
                            {"reviewer": [_("This person cannot review it.")]}
                        )

                review = reviewing.submit(
                    studio,
                    request,
                    instance,
                    snapshot=snapshot,
                    live=live,
                    note=note,
                    reviewer=reviewer,
                )

                return answer(review, reviewing.MESSAGE_SUBMITTED)

            if current is None:
                raise ValidationError(_("This object is not in review."))

            if action_name == "withdraw":
                if not reviewing.may_withdraw(studio, request, instance, current):
                    raise PermissionDenied()

                reviewing.withdraw(studio, request, instance, current)

                return answer(None, reviewing.MESSAGE_WITHDRAWN)

            if action_name not in ("approve", "request_changes"):
                raise ValidationError(
                    _("Unknown review action %(action)s.") % {"action": action_name}
                )

            if not reviewing.may_approve(studio, request, instance, current):
                raise PermissionDenied()

            if action_name == "request_changes":
                if not note.strip():
                    raise ValidationError({"note": [_("Say what to change.")]})

                with transaction.atomic(using=router.db_for_write(self._model)):
                    review = reviewing.request_changes(
                        studio, request, instance, current, note
                    )

                return answer(review, reviewing.MESSAGE_CHANGES_REQUESTED)

            # Approve: what the reviewer saw is what goes live.
            if str(data.get("version") or "") != version:
                raise ValidationError(
                    {
                        "version": [
                            _(
                                "It changed since you opened it. Look at the "
                                "changes again."
                            )
                        ]
                    }
                )

            uses_pending = pending_changes.uses_pending_changes(studio)
            was_live = pending_changes.holds_changes(studio, instance)
            schedule = data.get("at") not in (None, "")

            if was_live and schedule:
                raise ValidationError(
                    {"at": [_("Live content is approved to publish now.")]}
                )

            with transaction.atomic(using=router.db_for_write(self._model)):
                if was_live:
                    pending_changes.publish(self, instance)
                else:
                    apply(
                        studio,
                        request,
                        instance,
                        "schedule" if schedule else "publish",
                        data,
                    )

                    if uses_pending:
                        instance.refresh_from_db()
                        pending_changes.publish(self, instance)

                review = reviewing.approve(
                    studio, request, instance, current, note=note, snapshot=snapshot
                )
        except reviewing.ReviewError as error:
            raise ValidationError(error.message)
        except DjangoValidationError as error:
            raise ValidationError(get_error_detail(error))

        instance.refresh_from_db()

        return answer(None, reviewing.MESSAGE_APPROVED)

    @action(methods=["post"], detail=True, url_path="preview")
    def preview(self, request, id):
        """
        The link of the edit page's Preview button (and View on site, per
        content language): {"language": ...} gives {"url": ...}, the
        object's page with a staff preview token while it is not live,
        the plain page URL when it is. Needs view permission.
        """
        from .previews import preview_url

        instance = self.get_object()
        language = self._preview_language(request)
        url = preview_url(self._admin_model, instance, request.user, language)

        if url is None:
            raise NotFound("This object has no page on the site.")

        return Response({"url": url})

    def _preview_language(self, request):
        from .translations import get_translation_config

        data = request.data if hasattr(request.data, "get") else {}
        language = data.get("language") or None
        config = get_translation_config(self._admin_model)

        if language is None or config is None:
            return None

        if language not in config.codes:
            raise ValidationError({"language": [_("Unknown language.")]})

        return language

    def _shared_link_studio(self, request, instance):
        from .previews import is_live, links_installed, preview_enabled

        if not links_installed() or not preview_enabled(self._admin_model):
            raise NotFound("This model has no shared draft links.")

        if not self._admin_model.has_share_permission(request, instance):
            raise PermissionDenied()

        return is_live(self._admin_model, instance)

    @action(methods=["get", "post"], detail=True, url_path="preview-links")
    def preview_links(self, request, id):
        """
        The object's shared draft links that still work (GET), or a new
        one (POST {"expires_at": ISO date, null for none, a week when left
        out; "language", "note"}),
        which answers with its URL, shown once. Needs the studio's
        has_share_permission; only content that is not live is shared.
        """
        from django.contrib.admin.models import CHANGE, LogEntry
        from django.contrib.contenttypes.models import ContentType
        from django.utils.dateparse import parse_datetime

        from .previews import (
            active_links,
            default_expiry,
            page_url,
            share,
            with_token,
        )

        instance = self.get_object()
        live = self._shared_link_studio(request, instance)
        created = None

        if request.method == "POST":
            if live:
                raise ValidationError(
                    _("This is live: copy its link instead of sharing a draft link.")
                )

            data = request.data if hasattr(request.data, "get") else {}
            language = self._preview_language(request)
            url = page_url(self._admin_model, instance, language)

            if url is None:
                raise NotFound("This object has no page on the site.")

            # Left out: a week; null: no expiry.
            expires_at = data.get("expires_at", "week")

            if expires_at == "week":
                expires_at = default_expiry(7)
            elif expires_at:
                expires_at = parse_datetime(str(expires_at))

                if expires_at is None:
                    raise ValidationError({"expires_at": [_("Enter a valid date.")]})

                if timezone.is_naive(expires_at):
                    expires_at = timezone.make_aware(expires_at)

                if expires_at <= timezone.now():
                    raise ValidationError(
                        {"expires_at": [_("Pick a date in the future.")]}
                    )
            else:
                expires_at = None

            note = str(data.get("note") or "")[:200]
            link, key = share(
                self._admin_model,
                instance,
                request.user,
                expires_at=expires_at,
                language=language,
                note=note,
            )
            LogEntry.objects.create(
                user=request.user,
                action_flag=CHANGE,
                content_type=ContentType.objects.get_for_model(instance),
                object_id=instance.pk,
                object_repr=str(instance)[:200],
                change_message="Shared a draft link.",
            )
            created = {**self._serialize_link(link), "url": with_token(url, key)}

        links = [self._serialize_link(link) for link in active_links(instance)]

        if created is not None:
            return Response({"created": created, "links": links}, status=201)

        return Response({"links": links})

    @staticmethod
    def _serialize_link(link):
        def iso(value):
            return value.isoformat() if value is not None else None

        user = link.created_by

        return {
            "id": link.pk,
            "note": link.note,
            "language": link.language or None,
            "created_by": (
                (user.get_full_name() or user.get_username())
                if user is not None
                else None
            ),
            "created_at": iso(link.created_at),
            "expires_at": iso(link.expires_at),
            "opens": link.opens,
            "last_opened_at": iso(link.last_opened_at),
        }

    @action(
        methods=["delete"],
        detail=True,
        url_path=r"preview-links/(?P<link_id>\d+)",
    )
    def revoke_preview_link(self, request, id, link_id):
        """Revoke one of the object's shared draft links: it stops at once."""
        from django.contrib.admin.models import CHANGE, LogEntry
        from django.contrib.contenttypes.models import ContentType

        from .previews.models import PreviewLink

        instance = self.get_object()
        self._shared_link_studio(request, instance)
        deleted, _rows = PreviewLink.objects.filter(
            pk=link_id,
            content_type=ContentType.objects.get_for_model(
                instance, for_concrete_model=False
            ),
            object_id=str(instance.pk),
        ).delete()

        if not deleted:
            raise NotFound()

        LogEntry.objects.create(
            user=request.user,
            action_flag=CHANGE,
            content_type=ContentType.objects.get_for_model(instance),
            object_id=instance.pk,
            object_repr=str(instance)[:200],
            change_message="Revoked a draft link.",
        )

        return Response(status=204)

    @action(methods=["post"], detail=True, url_path="password")
    def password(self, request, id):
        """
        Set a user's password, on the user model's studio only. Gated by
        change permission on the user; a superuser's password is only
        set by a superuser, and the own password is changed on the
        profile page. Setting it signs the user out everywhere.
        """
        from .users import can_set_password, set_password

        if not is_user_model(self._model):
            raise NotFound()

        instance = self.get_object()

        if not can_set_password(self._admin_model, request, instance):
            raise PermissionDenied()

        password = request.data.get("password")
        errors = set_password(instance, password if isinstance(password, str) else "")

        if errors:
            raise ValidationError({"password": errors})

        record_change(request, instance, UPDATED, "Set password.")

        return Response(status=204)

    @action(methods=["post"], detail=True, url_path="password-link")
    def password_link(self, request, id):
        """
        Email a user a link to set their password: an invite when they
        never logged in, else a reset. Gated like setting the password.
        """
        from .password_links import INVITE, get_email, send_link
        from .users import can_send_password_link

        if not is_user_model(self._model):
            raise NotFound()

        instance = self.get_object()

        if not can_send_password_link(self._admin_model, request, instance):
            raise PermissionDenied()

        kind = send_link(instance, request)
        record_change(
            request,
            instance,
            UPDATED,
            "Sent an invite." if kind == INVITE else "Sent a password link.",
        )

        return Response({"kind": kind, "email": get_email(instance)})

    @action(methods=["post"], detail=True, url_path="two-factor/reset")
    def reset_two_factor(self, request, id):
        """
        Reset a user's two-factor login, for one who lost their phone:
        it is off, their sessions end and they get an email. Gated like
        setting the password.
        """
        from .users import can_reset_two_factor

        if not is_user_model(self._model):
            raise NotFound()

        instance = self.get_object()

        if not can_reset_two_factor(self._admin_model, request, instance):
            raise PermissionDenied()

        from .contrib.two_factor.service import reset

        reset(instance, request)
        record_change(request, instance, UPDATED, "Reset two-factor login.")

        return Response(status=204)

    @action(methods=["get"], detail=False, url_path="permissions/(?P<field_name>[^/]+)")
    def permission_options(self, request, field_name):
        """
        The options of a many-to-many field to auth.Permission, grouped
        by app and model for the permission matrix; each says whether
        the editor may grant it (only what they have themselves, unless
        they are a superuser), and on a model with groups (the user
        model) which groups give it. Seeing the model is enough: the
        list only names the permissions and the groups' ids.
        """
        from .permission_matrix import (
            get_permission_options,
            group_field_name,
            is_permission_field,
        )

        try:
            field = self._model._meta.get_field(field_name)
        except FieldDoesNotExist:
            raise NotFound()

        if not is_permission_field(field):
            raise NotFound()

        # A user's matrix also marks what their groups give: per
        # permission, the groups that give it.
        with_groups = group_field_name(self._model) is not None

        return Response(get_permission_options(request.user, with_groups))

    @action(methods=["delete"], detail=True, url_path="destroy")
    def destroy_permanently(self, request, id):
        """
        Delete a soft-deleted object permanently, bypassing the trash.
        Gated by delete permission on the object.
        """
        soft_delete_field = self._admin_model.soft_delete

        if not soft_delete_field:
            raise NotFound("This model has no trash.")

        instance = self.get_object()

        if getattr(instance, soft_delete_field) is None:
            # Only the trash skips it: a live object goes through the
            # regular delete, which moves it to the trash first.
            raise ValidationError("The object is not in the trash.")

        self._delete(instance)

        return Response(status=204)

    @action(methods=["post"], detail=True, url_path="move")
    def move(self, request, id):
        """
        Move an object to another position in its list: {"after": id},
        {"before": id} or {"position": "first" | "last" | "up" |
        "down"}. The target is resolved among the objects the list shows
        in obj's scope; up and down step past the neighbor in the list as
        filtered by the query parameters, also across pages. The
        studio's reorder hook does the move. Only exists when the
        studio configures reorder_field; gated by change permission on
        the object.
        """
        admin_model = self._admin_model

        if not admin_model.reorder_field:
            raise NotFound("This model cannot be reordered.")

        given = [key for key in ("after", "before", "position") if key in request.data]

        if len(given) != 1:
            raise ValidationError(
                "A move requires exactly one of after, before or position."
            )

        instance = self.get_object()

        # The objects the list shows next to obj: not trashed, in the
        # request's tenant and in obj's scope, in the list's order.
        siblings = self.get_queryset().filter(
            **{
                attname: getattr(instance, attname)
                for attname in get_reorder_scope(admin_model)
            }
        )

        after = before = None
        key = given[0]
        value = request.data[key]

        if key == "position" and value in ("up", "down"):
            # The neighbor in the list the editor sees: filters apply.
            pks = list(self.filter_queryset(siblings).values_list("pk", flat=True))
            index = pks.index(instance.pk) if instance.pk in pks else -1
            neighbor = index + (1 if value == "down" else -1)

            if index != -1 and 0 <= neighbor < len(pks):
                target = siblings.get(pk=pks[neighbor])
                if value == "down":
                    after = target
                else:
                    before = target
        elif key == "position":
            if value not in ("first", "last"):
                raise ValidationError("The position must be first, last, up or down.")

            # Already in place: nothing to move.
            edge = siblings.first() if value == "first" else siblings.last()
            others = siblings.exclude(pk=instance.pk)

            if edge is None or edge.pk == instance.pk:
                pass
            elif value == "first":
                before = others.first()
            else:
                after = others.last()
        else:
            try:
                target = siblings.filter(
                    pk=self._model._meta.pk.to_python(value)
                ).first()
            except DjangoValidationError:
                target = None

            if target is None:
                raise ValidationError("The target is not in this list.")

            if key == "after":
                after = target
            else:
                before = target

        target = after if after is not None else before

        if target is not None and target.pk != instance.pk:
            moved = admin_model.reorder(request, instance, after=after, before=before)
        else:
            moved = False

        if moved is not False:
            record_change(self.request, instance, REORDERED, "Moved.")

        return Response({"id": instance.pk, "__str__": str(instance)})

    def get_object(self):
        """
        We overwrite this method to add support for singletons.
        If a singleton doesn't exist it will raise a NotFound exception.
        """
        if self.is_singleton:
            singleton = self.get_queryset().first()

            if singleton is None:
                raise NotFound()

            self.check_object_permissions(self.request, singleton)

            return singleton

        return super().get_object()

    @action(
        methods=["get"], detail=True, url_path="components/(?P<component_id>[^/.]+)"
    )
    def get_component(self, request, id, component_id):
        component = self._find_component(component_id)

        # A button's state: whether this request may see and run it on
        # the object.
        if isinstance(component, Button):
            obj = self.get_object()
            visible = component.is_allowed(self._admin_model, obj, request)

            return Response({"visible": visible})

        # Components without a request handler (like ActivityLog) have no
        # endpoint of their own.
        if not component or not callable(getattr(component, "handle_request", None)):
            raise NotFound()

        return component.handle_request(obj=self.get_object(), request=request)

    @action(
        methods=["post"],
        detail=True,
        url_path="components/(?P<component_id>[^/.]+)/run",
    )
    def run_component(self, request, id, component_id):
        """
        Run a button on the object. Seeing the object is the gate here;
        the button checks its own allowed_permissions and visibility.
        """
        component = self._find_component(component_id)

        if not isinstance(component, Button):
            raise NotFound()

        obj = self.get_object()

        if not component.is_allowed(self._admin_model, obj, request):
            raise PermissionDenied()

        # The values of the button's dialog, validated like a save of
        # the object.
        data = None
        form = component.get_form(self._model)
        if form is not None:
            data = form.clean(
                request,
                self.get_serializer(instance=obj),
                request.data.get("data") if hasattr(request.data, "get") else None,
            )

        try:
            result = component.run(obj, request, data)
        except DjangoValidationError as error:
            raise ValidationError(get_error_detail(error))

        return Response(result.serialize())

    @action(
        methods=["post"],
        detail=False,
        url_path="conditions/(?P<condition_id>[^/.]+)",
    )
    def condition(self, request, condition_id):
        """
        The answer of a server-side Condition of the edit page for the
        form's values, {"values": {...}}: {"result": true}. The values
        are the editor's unsaved input; nothing is stored. Only the
        condition's own fields reach its check().
        """
        condition = self._find_condition(condition_id)

        if condition is None:
            raise NotFound()

        values = request.data.get("values") if hasattr(request.data, "get") else None

        if not isinstance(values, dict):
            raise ValidationError("The form values must be an object.")

        from .conditions import normalize

        return Response(
            {
                "result": condition.run(
                    {name: normalize(values.get(name)) for name in condition.fields},
                    request,
                )
            }
        )

    @action(methods=["post"], detail=False, url_path="fallbacks")
    def fallbacks(self, request):
        """
        The values the edit form's empty relation fields fall back to
        (ModelStudio.fallbacks) for its values, {"values": {...}, "id":
        <the edited object, if saved>, "fields": [...]}: {"<field>":
        {"value": <related object>, "source": "..."} or null}. The
        values are the editor's unsaved input; nothing is stored.
        """
        from .fallbacks import resolve_values

        data = request.data if hasattr(request.data, "get") else {}
        values = data.get("values")

        if not isinstance(values, dict):
            raise ValidationError("The form values must be an object.")

        studio = self._fallback_studio()

        if studio is None:
            return Response({})

        names = data.get("fields")
        if not isinstance(names, list):
            names = None

        instance = None
        object_id = data.get("id")

        if object_id not in (None, ""):
            try:
                instance = self.get_queryset().filter(pk=object_id).first()
            except (ValueError, TypeError, DjangoValidationError):
                instance = None

            if instance is not None and not self._admin_model.has_view_permission(
                request, instance
            ):
                instance = None

        return Response(resolve_values(studio, values, request, instance, names))

    def _fallback_studio(self):
        """The studio whose fallbacks the edit form shows: an inline
        editor shows the inline model's own studio's form."""
        from .fallbacks import get_fallbacks

        if get_fallbacks(self._admin_model):
            return self._admin_model

        if getattr(self, "parent_model", None) is not None:
            model_studio = cs_settings.ADMIN_SITE._registry.get(self._model)

            if model_studio is not None and get_fallbacks(model_studio):
                return model_studio

        return None

    def _find_condition(self, condition_id):
        from .admin import iter_conditions

        studios = [self._admin_model]

        # Inline editors show the inline model's own studio's layout.
        if getattr(self, "parent_model", None) is not None:
            model_studio = cs_settings.ADMIN_SITE._registry.get(self._model)

            if model_studio is not None:
                studios.append(model_studio)

        for studio in studios:
            for condition in iter_conditions(studio):
                if str(condition.condition_id) == condition_id:
                    return condition

        return None

    def _find_component(self, component_id):
        try:
            component_uuid = uuid.UUID(component_id)
        except ValueError:
            raise NotFound()

        component = self._admin_model.get_component(component_uuid)

        # An inline object's editor shows the layout of the inline
        # model's own studio, with the inline studio's header: its
        # components are reached through the inline endpoints too. The
        # inline studio's permissions still apply.
        if component is None and getattr(self, "parent_model", None) is not None:
            model_studio = cs_settings.ADMIN_SITE._registry.get(self._model)

            if model_studio is not None:
                component = model_studio.get_component(component_uuid)

        return component

    @action(methods=["get"], detail=True, url_path="activity")
    def activity(self, request, id):
        """
        The object's history: the activity log entries recorded for it,
        most recent first. The studio's equivalent of the Django admin's
        history view, gated by view permission on the object like
        retrieve.
        """
        obj = self.get_object()

        entries = (
            LogEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(obj),
                object_id=obj.pk,
            )
            .select_related("user", "content_type")
            .order_by("-action_time")
        )
        data = LogEntrySerializer(entries, many=True).data

        # With the history app, entries that kept a version open it.
        versioned = set()

        if apps.is_installed("content_studio.history"):
            from .history.models import Version

            versioned = set(
                Version.objects.filter(
                    log_entry__in=[entry["id"] for entry in data]
                ).values_list("log_entry_id", flat=True)
            )

        return Response(
            [{**entry, "has_version": entry["id"] in versioned} for entry in data]
        )

    @action(
        methods=["get"],
        detail=True,
        url_path=r"activity/(?P<entry_id>[0-9]+)",
    )
    def activity_version(self, request, id, entry_id):
        """
        The version kept with one of the object's activity log entries
        (the history app): the object's values after the change, the
        fields it changed and their values before it. Only the fields
        the editor sees on the object now are answered.
        """
        obj = self.get_object()

        if not apps.is_installed("content_studio.history"):
            raise NotFound()

        from .history.models import Version

        version = (
            Version.objects.filter(
                log_entry_id=entry_id,
                content_type=ContentType.objects.get_for_model(obj),
                object_id=str(obj.pk),
            )
            .select_related("log_entry__user", "log_entry__content_type")
            .first()
        )

        if version is None:
            raise NotFound()

        visible = {
            name
            for name, field in self.get_serializer(obj).fields.items()
            if not field.write_only
        } & get_tracked_field_names(self._model, self._admin_model)

        return Response(
            {
                **LogEntrySerializer(version.log_entry).data,
                "fields": [name for name in version.fields if name in visible],
                "previous": {
                    name: value
                    for name, value in version.previous.items()
                    if name in visible
                },
                "data": {
                    name: value
                    for name, value in version.data.items()
                    if name in visible
                },
            }
        )

    @action(methods=["get"], detail=False, url_path="presence")
    def presence_list(self, request):
        """
        Who else has the listed objects open: ?id=1&id=2, answered as
        {"<id>": [users]} for the objects someone else has open. Only
        objects the user may view, in the list's tenant, are answered;
        the others are left out.
        """
        self._check_presence_enabled()

        pks = []

        for raw in request.query_params.getlist("id")[:MAX_OBJECTS]:
            try:
                pks.append(self._model._meta.pk.to_python(raw))
            except DjangoValidationError:
                continue

        found = get_presence(request, self._model, [str(pk) for pk in pks])

        if not found:
            return Response({})

        presence = {}

        for obj in self.get_queryset().filter(pk__in=pks):
            users = found.get(str(obj.pk))

            if users and self._admin_model.has_view_permission(request, obj):
                presence[str(obj.pk)] = users

        return Response(presence)

    @action(methods=["post", "delete"], detail=True, url_path="presence")
    def presence(self, request, id):
        """
        The edit page's heartbeat: POST {"session": ..., "state":
        "viewing" | "editing"} records that the user has the object open
        and answers who else does ({"users": [...]}) and, with conflict
        detection, the object's latest save ("saved"); DELETE
        ?session=... records that the page was left.
        """
        self._check_presence_enabled()

        obj = self.get_object()
        source = request.data if request.method == "POST" else request.query_params
        session = source.get("session")

        if (
            not isinstance(session, str)
            or not session
            or len(session) > MAX_SESSION_LENGTH
        ):
            raise ValidationError("A session id is required.")

        if request.method == "DELETE":
            leave(request, obj, session)

            return Response(status=204)

        state = request.data.get("state")

        if state not in STATES:
            raise ValidationError(f"The state must be one of {', '.join(STATES)}.")

        body = {"users": heartbeat(request, obj, session, state)}

        from .conflicts import get_saved, is_conflict_detection_enabled

        if is_conflict_detection_enabled(self._admin_model):
            # The latest save, so the page learns of newer ones.
            body["saved"] = get_saved(request, self._model, obj.pk)

        return Response(body)

    def _check_presence_enabled(self):
        # Inline viewsets carry their parent: inline objects are edited
        # on the parent's edit page.
        if getattr(self, "parent_model", None) is not None or not is_presence_enabled(
            self._admin_model
        ):
            raise NotFound()

    @action(methods=["post"], detail=True, url_path="table-edit")
    @locks_row
    def table_edit(self, request, id):
        """
        Save table cells edited in place: {"values": {key: value},
        "base": {key: value}}, the keys being table_edit names or a
        translated name's language columns. base holds the values the
        list showed; a cell whose value changed since is refused (409)
        rather than overwriting someone else's change. The save goes
        through the update path of the edit page: the studio's save
        hooks, model validation, the activity log and history. Answers
        with the saved values as the list shows them. A calendar view's
        drag saves its date (and end) fields through here too, and a
        board's drag its field.
        """
        from .table_edit import comparable, get_cell_keys

        data = request.data if hasattr(request.data, "get") else {}
        values = data.get("values")
        base = data.get("base") or {}

        if not isinstance(values, dict) or not values or not isinstance(base, dict):
            raise ValidationError("A table edit requires a non-empty values object.")

        from .list_views import get_drag_fields

        # The cells of table_edit, and the fields a calendar or board
        # drag saves.
        keys = {
            **get_cell_keys(self._admin_model, request),
            **{name: name for name in get_drag_fields(self._admin_model, request)},
        }
        unknown = sorted(key for key in values if key not in keys)

        if unknown:
            raise ValidationError(
                {key: ["This column cannot be edited in the table."] for key in unknown}
            )

        instance = self.get_object()
        serializer = self.get_serializer(instance, data=values, partial=True)
        writable = {field.field_name for field in serializer._writable_fields}
        unwritable = sorted(key for key in values if key not in writable)

        if unwritable:
            raise ValidationError(
                {
                    key: ["This column cannot be edited in the table."]
                    for key in unwritable
                }
            )

        current = serializer.to_representation(instance)
        conflicts = {
            key: [_("Changed by someone else since you loaded the list.")]
            for key in values
            if key in base and comparable(current.get(key)) != comparable(base[key])
        }

        if conflicts:
            return Response(
                {
                    "conflicts": conflicts,
                    "current": {k: current.get(k) for k in conflicts},
                },
                status=409,
            )

        serializer.is_valid(raise_exception=True)

        # A live object of a studio with pending_changes keeps the edit
        # as its unpublished changes, as its edit page would: the list
        # goes on showing the published values, marked as changed.
        from .pending import holds_changes
        from .pending import save as save_pending

        if holds_changes(self._admin_model, instance):
            try:
                with transaction.atomic(using=router.db_for_write(self._model)):
                    pending = save_pending(
                        request, self._admin_model, serializer, instance
                    )
            except DjangoValidationError as error:
                raise ValidationError(get_error_detail(error))

            saved = self._with_pending(self.get_serializer(instance).data, instance)

            return Response(
                {
                    "id": instance.pk,
                    "__str__": str(instance),
                    "values": {key: saved.get(key) for key in values},
                    "has_pending": pending is not None,
                }
            )

        self.perform_update(serializer)
        saved = serializer.data

        return Response(
            {
                "id": instance.pk,
                "__str__": str(instance),
                "values": {key: saved.get(key) for key in values},
            }
        )

    @action(methods=["post"], detail=False, url_path="bulk")
    def bulk(self, request):
        """
        Run a bulk action on the selected rows: {"action": id,
        "ids": [...]}. The action resolves per request — permissions
        included — and runs on the ids within the list's queryset:
        tenant-scoped and without trashed objects. The handler's return value becomes the response: an
        int is a count, a str a message.
        """
        action_id = request.data.get("action")
        ids = request.data.get("ids")

        if not action_id or not isinstance(ids, list) or not ids:
            raise ValidationError(
                "A bulk action requires an action and a non-empty ids list."
            )

        actions = {
            action.id: action for action in get_bulk_actions(self._admin_model, request)
        }
        action = actions.get(action_id)

        # A row action or an edit page action runs here too, on its one
        # object.
        if action is None and len(ids) == 1:
            action = next(
                (
                    action
                    for action in get_single_object_actions(self._admin_model, request)
                    if action.id == action_id
                ),
                None,
            )

        if action is None:
            raise NotFound("Unknown or unauthorized bulk action.")

        try:
            ids = [self._model._meta.pk.to_python(pk) for pk in ids]
        except DjangoValidationError:
            raise ValidationError("The ids must be primary keys of this model.")

        if action.id == EXPORT_ACTION_ID and action.formats is not None:
            # The export writes the selected rows as the list shows them:
            # not trashed, in the list's (or the requested) order.
            self._get_export_format(request.data)
            queryset = self.filter_queryset(self.get_queryset()).filter(pk__in=ids)
        else:
            queryset = self.get_queryset().filter(pk__in=ids)

        # The resolution above gates on model-level permissions; the
        # selection must also pass them per object.
        check_object_permissions(self._admin_model, request, action.meta, queryset)

        # The built-in bulk edit saves each object through the update
        # path of the edit page, all or nothing.
        if action.id == EDIT_ACTION_ID and action.bulk_edit is not None:
            from .bulk_edit import run as run_bulk_edit

            return Response(
                run_bulk_edit(self, request, queryset, request.data.get("data"))
            )

        # The values of the action's dialog, validated like a save.
        data = None
        if action.form is not None:
            data = action.form.clean(
                request, self.get_serializer(), request.data.get("data")
            )

        # A delete (the built-in one or a custom action's) blocked by
        # on_delete=PROTECT or RESTRICT is a conflict, not a crash.
        try:
            result = action.run(request, queryset, data)
        except (models.ProtectedError, models.RestrictedError) as error:
            raise DeleteConflict.from_error(error)
        except DjangoValidationError as error:
            # A refusal, such as from the studio's delete_queryset.
            raise ValidationError(get_error_detail(error))

        # A response, such as the export's download, is returned as is.
        if isinstance(result, HttpResponseBase):
            return result

        if isinstance(result, str):
            return Response({"message": result})

        if isinstance(result, int):
            return Response({"count": result})

        return Response({})

    @action(methods=["get"], detail=False, url_path="unique-check")
    def unique_check(self, request):
        """
        Whether another object already uses a value for a unique field:
        ?field=slug&value=hello-world&exclude=<id>. Only single fields
        with unique=True that the studio does not exclude qualify: the
        check would otherwise reveal the values of fields the form never
        shows. The lookup is tenant-scoped like the list, but includes
        trashed objects: they still occupy the value in the database.
        The conflicting object is only described when the user may view
        it.

        A combination of fields (unique_together or a UniqueConstraint
        over several fields) is checked with ?set=<id>&values=<json>,
        the values of the form by field name; see uniqueness.py.
        """
        if "set" in request.query_params:
            return self._unique_set_check(request)

        field_name = request.query_params.get("field", "")
        value = request.query_params.get("value", "")
        exclude = request.query_params.get("exclude")

        try:
            field = self._model._meta.get_field(field_name)
        except FieldDoesNotExist:
            raise ValidationError("Unknown field.")

        if (
            not getattr(field, "concrete", False)
            or field.many_to_many
            or field.primary_key
            or not field.unique
            or field.name in self._excluded_fields()
        ):
            raise ValidationError("Only fields with unique=True can be checked.")

        # A value the field cannot hold, or an empty one, conflicts with
        # nothing.
        try:
            value = field.to_python(value)
        except DjangoValidationError:
            return Response({"exists": False})

        if value in field.empty_values:
            return Response({"exists": False})

        # get_queryset scopes to the tenant and leaves trashed objects
        # in for this action.
        qs = self.get_queryset().filter(**{field.attname: value})

        if exclude:
            try:
                qs = qs.exclude(pk=self._model._meta.pk.to_python(exclude))
            except DjangoValidationError:
                pass

        return self._unique_check_response(request, qs.first())

    def _unique_set_check(self, request):
        set_id = request.query_params.get("set", "")
        unique_set = next(
            (s for s in get_unique_sets(self._model) if s.id == set_id), None
        )

        # A combination with an excluded field is not checked either: the
        # form cannot supply the field, and the check would reveal it.
        if unique_set is None or self._excluded_fields().intersection(
            unique_set.fields
        ):
            raise ValidationError("Unknown unique set.")

        try:
            values = json.loads(request.query_params.get("values", "{}"))
        except ValueError:
            values = None

        if not isinstance(values, dict):
            raise ValidationError("The values must be a JSON object.")

        # get_queryset scopes to the tenant and leaves trashed objects
        # in for this action. The object being edited supplies the values
        # the form does not hold.
        qs = self.get_queryset()
        instance = None
        exclude = request.query_params.get("exclude")

        if exclude:
            try:
                instance = qs.filter(pk=self._model._meta.pk.to_python(exclude)).first()
            except DjangoValidationError:
                pass

        obj = find_duplicate(
            unique_set,
            self._model,
            qs,
            values,
            instance=instance,
            tenant=request.headers.get("x-dcs-tenant"),
        )

        return self._unique_check_response(request, obj)

    def _excluded_fields(self):
        return set(self._admin_model.exclude or [])

    def _unique_check_response(self, request, obj):
        if obj is None:
            return Response({"exists": False})

        if not self._admin_model.has_view_permission(request, obj):
            return Response({"exists": True})

        display = get_relation_display_for(self._model, obj, request)
        data = {"exists": True, "id": obj.pk, "__str__": display.title}

        soft_delete_field = self._admin_model.soft_delete
        if soft_delete_field and getattr(obj, soft_delete_field) is not None:
            data["trashed"] = True

        return Response(data)

    @action(
        methods=["post"],
        detail=False,
        url_path="uploads/(?P<field_name>[^/]+)",
        parser_classes=[MultiPartParser],
    )
    def upload(self, request, field_name):
        """
        A file picked in a FileWidget, kept until the object is saved:
        the token the editor sends as the field's value to attach it
        (see uploads.py). Only for file fields the edit page writes.
        """
        from .admin import get_form_field_names, get_readonly_field_names
        from .uploads import save_upload

        model = self.queryset.model

        try:
            model_field = model._meta.get_field(field_name)
        except FieldDoesNotExist:
            raise ValidationError("File field not found.")

        if (
            not isinstance(model_field, models.FileField)
            or field_name not in get_form_field_names(self._admin_model, request)
            or field_name in get_readonly_field_names(self._admin_model, request)
        ):
            raise ValidationError("File field not found.")

        file = request.FILES.get("file")

        if file is None:
            raise ValidationError({"file": "No file was submitted."})

        try:
            upload = save_upload(request, model, model_field, file)
        except ValidationError as error:
            # Keyed by the file, like the media library's upload errors.
            raise ValidationError({"file": error.detail})

        return Response(upload, status=201)

    @action(
        methods=["get"],
        detail=False,
        url_path="filters/(?P<filter_name>[^/]+)/options",
    )
    def filter_options(self, request, filter_name):
        """
        The options of a custom list filter (a ListFilter or Django
        SimpleListFilter in list_filter), built for this request.
        """
        list_filter = get_custom_filter(self._admin_model, filter_name)

        if list_filter is None:
            raise NotFound("Filter not found.")

        return Response(
            [
                {"value": value, "label": label}
                for value, label in serialize_options(list_filter.get_options(request))
            ]
        )

    @action(
        methods=["get"],
        detail=False,
        url_path="filters/(?P<filter_path>[^/]+)/values",
    )
    def filter_values(self, request, filter_path):
        """
        The values a text field filter offers (a field or path in
        list_filter without choices): the distinct values in the list,
        which leaves out other tenants and trashed objects, narrowed by
        ?search=. At most DISTINCT_VALUES_LIMIT, with "more" when the
        editor should search for the rest.
        """
        spec = get_filter_field_path(self._admin_model, filter_path)

        if spec is None or get_filter_control(spec.field) != "distinct":
            raise NotFound("Filter not found.")

        search = request.query_params.get("search", "").strip()
        # django-taggit's tags offer their names.
        path = (
            f"{filter_path}__name"
            if third_party.is_taggable_manager(spec.field)
            else filter_path
        )

        return Response(get_distinct_values(self.get_queryset(), path, search))

    @action(
        methods=["get"],
        detail=False,
        url_path="tags/(?P<field_name>[^/]+)",
    )
    def tag_suggestions(self, request, field_name):
        """
        The tags a TagWidget(suggestions=True) suggests while typing:
        the tags saved in the field (a TagField or django-taggit's
        TaggableManager) on the objects in the list, which leaves out
        other tenants and trashed objects, the most used first, narrowed
        to those containing ?search=. Only for fields the edit page
        renders.
        """
        from .admin import get_form_field_names
        from .tags import get_tag_suggestions, is_tag_field

        try:
            model_field = self.queryset.model._meta.get_field(field_name)
        except FieldDoesNotExist:
            raise NotFound("Tag field not found.")

        if not is_tag_field(model_field) or field_name not in get_form_field_names(
            self._admin_model, request
        ):
            raise NotFound("Tag field not found.")

        search = request.query_params.get("search", "").strip()

        return Response(
            {"tags": get_tag_suggestions(self.get_queryset(), model_field, search)}
        )

    @action(methods=["post"], detail=False, url_path="relations/(?P<field_name>[^/]+)")
    def get_related_objects(self, request, field_name):
        """
        Endpoint for retrieving related objects.

        The user needs view permission on the related model, mirroring
        the Django admin's requirement for related object popups.
        """
        search = request.data.get("search", "")

        parent_model = self.queryset.model

        # A list filter across relations ("author__company") offers the
        # objects of the relation its path ends in; only paths declared
        # in list_filter, which pass the filter path checks.
        is_filter_path = "__" in field_name

        try:
            if is_filter_path:
                spec = get_filter_field_path(self._admin_model, field_name)
                if spec is None:
                    raise FieldDoesNotExist(field_name)
                related_field = spec.field
            else:
                related_field = get_relation_field(parent_model, field_name)
        except (FieldDoesNotExist, KeyError):
            raise ValidationError("Related field not found.")

        if not related_field.is_relation or related_field.related_model is None:
            raise ValidationError("Related field not found.")

        related_model = related_field.related_model

        self._check_related_permission(request, related_model)

        custom_filter_method = (
            None
            if is_filter_path
            else getattr(self._admin_model, f"get_related_{field_name}", None)
        )

        if custom_filter_method:
            qs = custom_filter_method(
                search=search,
                form_data=request.data.get("form", {}),
                related_model=related_model,
                request=request,
            )

        else:
            qs = self._get_related_search_queryset(related_model, search, request)

        # Related objects of tenant-scoped models come from the request's
        # tenant only, like any list.
        if isinstance(qs, models.QuerySet):
            qs = get_tenant_scoped_queryset(request, related_model, qs)
        # Options that depend on other values of the form
        # (limit_choices_to): narrowed for the values the picker sends.
        if not is_filter_path and isinstance(qs, models.QuerySet):
            qs = self._limit_related(request, field_name, related_model, qs)
        # One object the picker just created or edited: its option, or
        # none when it is outside what the picker offers.
        pk = request.data.get("pk")
        if pk is not None:
            qs = self._filter_related_pk(related_model, qs, pk)
        # The chosen objects of a many-to-many field that still fit,
        # once another value of the form changed.
        pks = request.data.get("pks")
        limit = 20
        if isinstance(pks, list):
            qs = self._filter_related_pks(related_model, qs, pks[:MAX_RELATED_PKS])
            limit = MAX_RELATED_PKS
        items = []
        for obj in qs[:limit]:
            display = get_relation_display_for(related_model, obj, request)
            item = {"id": obj.pk, "__str__": display.title}

            if display.description:
                item["description"] = display.description

            if display.icon:
                item["icon"] = display.icon

            if display.initials:
                item["initials"] = display.initials

            if display.avatar:
                item["avatar"] = display.avatar

            items.append(item)

        serializer = RelatedItemSerializer(items, many=True)

        return Response(data=serializer.data)

    def _limit_related(self, request, field_name, related_model, qs):
        """
        The related objects narrowed by the field's limit_choices_to for
        the form values the picker sends ("depends", else the whole
        "form"); unchanged for a field without one.
        """
        from .admin import get_dependent_fields
        from .dependent_choices import DependentChoices, filter_queryset

        if "." in field_name:
            limit = get_block_limit(self.queryset.model, field_name)
        elif self._admin_model is not None:
            limit = get_dependent_fields(self._admin_model, request).get(field_name)
        else:
            limit = None

        if limit is None or isinstance(limit, DependentChoices):
            return qs

        values = request.data.get("depends")
        if not isinstance(values, dict):
            values = request.data.get("form")
        if not isinstance(values, dict):
            values = {}

        try:
            narrowed = filter_queryset(limit, qs, values, request)
            # Evaluated here, so a value of the wrong type for a lookup
            # offers nothing instead of failing later.
            narrowed.exists()
        except (ValueError, TypeError, DjangoValidationError):
            return related_model._default_manager.none()

        return narrowed

    def _filter_related_pks(self, related_model, qs, pks):
        """The related objects narrowed to these primary keys."""
        valid = []

        for pk in pks:
            try:
                valid.append(related_model._meta.pk.to_python(normalize_pk(pk)))
            except DjangoValidationError:
                continue

        if isinstance(qs, models.QuerySet):
            return qs.filter(pk__in=valid)

        return [obj for obj in qs if obj.pk in valid]

    def _filter_related_pk(self, related_model, qs, pk):
        """
        The related objects (a queryset, or the list a get_related_<field>
        hook returns) narrowed to the one with this primary key.
        """
        try:
            pk = related_model._meta.pk.to_python(pk)
        except DjangoValidationError:
            return related_model._default_manager.none()

        if isinstance(qs, models.QuerySet):
            return qs.filter(pk=pk)

        return [obj for obj in qs if obj.pk == pk]

    def _check_related_permission(self, request, related_model):
        """
        Require view permission on the related model. Uses the model's
        registered model studio when present, so custom permission
        overrides apply; otherwise falls back to Django's view
        permission.
        """
        related_admin = cs_settings.ADMIN_SITE._registry.get(related_model)

        if related_admin is not None:
            if not related_admin.has_view_permission(request):
                raise PermissionDenied("View permission required.")

        elif not request.user.has_perm(
            f"{related_model._meta.app_label}.view_{related_model._meta.model_name}"
        ):
            raise PermissionDenied("View permission required.")

    def _get_related_search_queryset(self, related_model, search, request):
        """
        Search the related model by the related model studio's
        search_fields. Without search_fields nothing is searchable, so a
        search term matches nothing: other fields (such as the user
        model's password) are never searched. Trashed objects are never
        offered when the related model studio configures soft_delete.
        """
        related_admin = cs_settings.ADMIN_SITE._registry.get(related_model)
        qs = (
            related_admin.get_queryset(request)
            if related_admin is not None
            else related_model._default_manager.all()
        )

        soft_delete_field = related_admin.soft_delete if related_admin else None
        if soft_delete_field:
            qs = qs.filter(**{f"{soft_delete_field}__isnull": True})

        if not search:
            return qs

        search_fields = get_search_fields(related_admin) if related_admin else None

        if not search_fields:
            return related_model._default_manager.none()

        queries = [Q(**{f"{field}__icontains": search}) for field in search_fields]
        combined_query = reduce(operator.or_, queries)

        return qs.filter(combined_query)


def get_relation_field(model, field_name):
    """
    A model field, or a field of a block in a BlockField, named as
    "<block field>.<block type>.<field>", and so on for blocks inside
    blocks: "<block field>.<block type>.<block field>.<block type>.<field>".
    """
    from .blocks import BlockField

    name, *block_path = field_name.split(".")
    field = model._meta.get_field(name)

    if len(block_path) % 2:
        raise FieldDoesNotExist(field_name)

    for block_type, block_field in zip(block_path[::2], block_path[1::2]):
        if not isinstance(field, BlockField):
            raise FieldDoesNotExist(field_name)

        field = field.block_types[block_type].get_fields()[block_field]

    return field


def get_block_limit(model, field_name):
    """
    The limit_choices_to of a block's field named as get_relation_field
    names it, from its block's Meta.limit_choices_to; None for a model
    field or a block field without one.
    """
    from .blocks import BlockField

    name, *block_path = field_name.split(".")

    if not block_path or len(block_path) % 2:
        return None

    field = model._meta.get_field(name)
    block = None

    for block_type, block_field in zip(block_path[::2], block_path[1::2]):
        if not isinstance(field, BlockField):
            return None

        block = field.block_types[block_type]
        field = block.get_fields()[block_field]

    return block._meta.limit_choices_to.get(block_path[-1]) if block else None

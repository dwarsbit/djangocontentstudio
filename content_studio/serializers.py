import copy
import inspect
import json
import posixpath

from django.contrib.auth import get_user_model
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.fields import SkipField
from rest_framework.relations import RelatedField

from content_studio import custom_components, postgres, third_party
from content_studio.formats import CustomFormat
from content_studio.permission_matrix import (
    check_permission_changes,
    is_permission_field,
)
from content_studio.settings import cs_settings
from content_studio.uniqueness import get_unique_sets
from content_studio.validators import ColorValidator
from content_studio.widgets import CustomWidget
from content_studio.utils import (
    as_instance,
    get_tenant_field_name,
    get_tenant_scoped_queryset,
    is_jsonable,
)


def represent_related(value, request):
    """The admin's representation of a related object."""
    from .admin import get_relation_display_for

    admin_site = cs_settings.ADMIN_SITE
    display = get_relation_display_for(value.__class__, value, request)
    data = {"id": value.pk, "__str__": display.title}

    if display.description:
        data["description"] = display.description

    if display.icon:
        data["icon"] = display.icon

    if display.initials:
        data["initials"] = display.initials

    if display.avatar:
        data["avatar"] = display.avatar

    # Add file URL and media type if the model is a media library model.
    if value.__class__ is cs_settings.MEDIA_LIBRARY_MODEL:
        data["file"] = value.file.url
        data["type"] = value.type
        data["thumbnail"] = admin_site.get_thumbnail(value)
        # The media widgets show the item's name and size.
        data["name"] = getattr(value, "name", "") or ""
        data["size"] = getattr(value, "size", None)

    return data


def studio_queryset(request, model, queryset):
    """
    The queryset of model's registered studio for the request, or
    queryset when the model is not registered: related objects can only
    be picked from what the editor may see.
    """
    studio = cs_settings.ADMIN_SITE._registry.get(model)

    if studio is None:
        return queryset

    # Narrow the field's own queryset (limit_choices_to) to the
    # studio's: both apply.
    return queryset.filter(pk__in=studio.get_queryset(request).values("pk"))


class ContentRelatedField(RelatedField):

    def to_representation(self, value):
        return represent_related(value, self.context.get("request"))

    def get_queryset(self):
        """
        Related objects of tenant-scoped models can only be picked from
        the request's tenant.
        """
        queryset = super().get_queryset()
        request = self.context.get("request")

        if request is None or queryset is None:
            return queryset

        return get_tenant_scoped_queryset(
            request, queryset.model, studio_queryset(request, queryset.model, queryset)
        )

    def to_internal_value(self, data):
        from django.core.exceptions import ObjectDoesNotExist
        from django.core.exceptions import ValidationError as DjangoValidationError

        try:
            return self.get_queryset().get(pk=data["id"])
        except (TypeError, KeyError, ValueError, DjangoValidationError):
            raise serializers.ValidationError(
                "A related item must be given as {'id': ...}."
            )
        except ObjectDoesNotExist:
            current = self._current_value(data["id"])

            if current is not None:
                return current

            raise serializers.ValidationError("Unknown related item.")

    def _current_value(self, pk):
        """
        The edited object's current related object with the given pk,
        if any: a relation the editor could not pick (outside the
        studio's queryset) is kept when the form sends it unchanged.
        Tenant scoping is not relaxed: the object is matched among the
        request's tenant.
        """
        # A many-to-many field wraps this field: its source names the
        # relation and its parent is the serializer.
        field = self
        source = None

        while field is not None and not isinstance(field, serializers.Serializer):
            if not source and field.source and field.source != "*":
                source = field.source
            field = field.parent

        serializer = field
        instance = getattr(serializer, "instance", None)

        if instance is None or not source or isinstance(instance, list):
            return None

        try:
            current = getattr(instance, source)
        except Exception:
            return None

        if isinstance(current, models.Manager):
            current = current.all()
        elif current is None:
            return None
        else:
            current = [current]

        queryset = super().get_queryset()
        request = self.context.get("request")

        if request is not None and queryset is not None:
            queryset = get_tenant_scoped_queryset(request, queryset.model, queryset)

        for obj in current:
            if str(obj.pk) == str(pk):
                if queryset is None or queryset.filter(pk=obj.pk).exists():
                    return obj
                return None

        return None


class BlockSerializerField(serializers.JSONField):
    """
    A BlockField in the admin: relations in blocks travel in the same
    shape as a model's relations, and errors are keyed by block index.
    """

    def __init__(self, *args, block_field, **kwargs):
        self.block_field = block_field
        super().__init__(*args, **kwargs)

    def get_related_queryset(self, model):
        """Blocks can only refer to objects of the request's tenant."""
        request = self.context.get("request")
        queryset = model._default_manager.all()

        if request is None:
            return queryset

        return get_tenant_scoped_queryset(request, model, queryset)

    def to_internal_value(self, data):
        from django.core.exceptions import ValidationError as DjangoValidationError

        from .blocks import BlockErrors

        value = super().to_internal_value(data)

        try:
            self.block_field.validate(value, None)
            return self.block_field.clean_blocks(
                value, self.get_related_queryset, self.context.get("request")
            )
        except DjangoValidationError as e:
            raise serializers.ValidationError(e.messages)
        except BlockErrors as e:
            # The errors mirror the value: body.<index>.data.<field>, and
            # so on for blocks inside blocks.
            raise serializers.ValidationError(e.as_data())

    def to_representation(self, value):
        from .blocks import iter_blocks

        value = super().to_representation(value)

        if not isinstance(value, list):
            return value

        # A copy, whose block data takes the related objects' representation.
        value = copy.deepcopy(list(value))
        request = self.context.get("request")

        # The primary keys per related model, so each model takes one query,
        # for the blocks inside blocks too.
        wanted: dict[type[models.Model], set] = {}

        for block, data in iter_blocks(value, self.block_field):
            for name, field in block.get_fields().items():
                if field.is_relation and data.get(name) is not None:
                    wanted.setdefault(field.related_model, set()).add(data[name])

        objects = {
            model: {
                str(obj.pk): represent_related(obj, request)
                for obj in self.get_related_queryset(model).filter(pk__in=pks)
            }
            for model, pks in wanted.items()
        }

        for block, data in iter_blocks(value, self.block_field):
            for name, field in block.get_fields().items():
                if field.is_relation and data.get(name) is not None:
                    # Missing objects (deleted, or of another tenant) show
                    # as empty.
                    data[name] = objects[field.related_model].get(str(data[name]))

        return value


class ContentFileField(serializers.Field):
    """
    A FileField or ImageField: {"name", "url"} out, plus "thumbnail"
    for an ImageField (None without a file). In, {"upload": token} attaches a temporary upload (see
    uploads.py), None clears the field, and anything else, such as the
    value as it was sent out, leaves the file unchanged: a path is never
    taken from the editor.
    """

    def __init__(self, *, model_field, **kwargs):
        self.model_field = model_field
        super().__init__(**kwargs)

    def to_representation(self, value):
        if not value:
            return None

        try:
            url = value.url
        except ValueError:
            url = None

        data = {"name": posixpath.basename(value.name), "url": url}

        # An image also gets a small thumbnail, for tables and previews;
        # None when thumbnails are off or the image cannot be read.
        if isinstance(self.model_field, models.ImageField):
            from .thumbnails import get_thumbnail_url

            data["thumbnail"] = get_thumbnail_url(value, "small")

        return data

    def to_internal_value(self, data):
        from .uploads import open_upload

        if isinstance(data, dict) and isinstance(data.get("upload"), str):
            return open_upload(
                self.context.get("request"),
                self.parent.Meta.model,
                self.model_field.name,
                data["upload"],
            )

        raise SkipField()


class WriteOnlyCharField(serializers.CharField):
    """
    A field with a write-only PasswordWidget: its value never leaves the
    server. Out, only whether it is set; in, a new value replaces it, an
    empty one clears it and the value as it was sent out keeps it.
    """

    def to_representation(self, value):
        return {"is_set": bool(value)}

    def to_internal_value(self, data):
        if isinstance(data, dict):
            raise SkipField()

        return super().to_internal_value(data)


class RangeSerializerField(serializers.Field):
    """
    A PostgreSQL range field (IntegerRangeField, DecimalRangeField, ...)
    as {"lower": ..., "upper": ...}, None for an open end. Integer and
    date ranges have an inclusive upper bound here (1-5 is stored as
    [1, 6)); decimal and datetime ranges keep it exclusive. Both ends
    empty is no value.
    """

    default_error_messages = {
        "invalid": _("Enter a range as a start and an end."),
        "order": _("The start must not be after the end."),
        "order_exclusive": _("The start must be before the end."),
    }

    def __init__(self, model_field, **kwargs):
        self.model_field = model_field
        self.kind = postgres.range_kind(model_field)
        super().__init__(**kwargs)

        if self.kind == postgres.DECIMAL:
            self.child = serializers.DecimalField(max_digits=None, decimal_places=None)
        elif self.kind == postgres.DATE:
            self.child = serializers.DateField()
        elif self.kind == postgres.DATETIME:
            self.child = serializers.DateTimeField()
        else:
            self.child = serializers.IntegerField()

        self.child.bind(field_name="", parent=self)

    def to_representation(self, value):
        bounds = postgres.range_to_bounds(self.model_field, value)

        if bounds is None:
            return None

        lower, upper = (
            None if bound is None else self.child.to_representation(bound)
            for bound in bounds
        )
        return {"lower": lower, "upper": upper}

    def to_internal_value(self, data):
        if isinstance(data, str):
            # A cell of an import: the range as JSON.
            try:
                data = json.loads(data)
            except ValueError:
                self.fail("invalid")

        if not isinstance(data, dict):
            self.fail("invalid")

        lower = self.bound(data.get("lower"))
        upper = self.bound(data.get("upper"))

        if lower is None and upper is None:
            if self.allow_null:
                return None

            self.fail("required")

        if lower is not None and upper is not None:
            if self.kind in postgres.DISCRETE_KINDS:
                if lower > upper:
                    self.fail("order")
            elif lower >= upper:
                self.fail("order_exclusive")

        return postgres.bounds_to_range(self.model_field, lower, upper)

    def bound(self, value):
        if value is None or value == "":
            return None

        return self.child.run_validation(value)


class ThumbnailListSerializer(serializers.ListSerializer):
    """
    A list that reads the thumbnail states of its rows' files at once
    (thumbnails.preloaded()), instead of one cache call per file.
    """

    thumbnail_sizes = ("small",)

    def to_representation(self, data):
        from .thumbnails import files_of, preloaded

        items = list(
            data.all() if isinstance(data, models.manager.BaseManager) else data
        )

        with preloaded(files_of(items), self.thumbnail_sizes):
            return super().to_representation(items)


class ContentSerializer(serializers.ModelSerializer):
    __str__ = serializers.CharField(read_only=True)
    serializer_related_field = ContentRelatedField

    # The model properties a studio names explicitly (table columns, form
    # fields, read-only fields). Only these are added to an "__all__" or
    # exclude field list: properties are never serialized implicitly, so a
    # computed value stays out of the admin unless a studio asks for it.
    named_properties: frozenset[str] = frozenset()

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # A list of rows reads its thumbnail states at once; the studios'
        # serializers declare a Meta of their own.
        meta = cls.__dict__.get("Meta")

        if meta is not None and not hasattr(meta, "list_serializer_class"):
            meta.list_serializer_class = ThumbnailListSerializer

    # The fields edited with a write-only PasswordWidget: their values
    # are never serialized, in any view.
    write_only_fields: frozenset[str] = frozenset()

    def get_fields(self):
        fields = super().get_fields()

        for name in self.write_only_fields:
            field = fields.get(name)

            if isinstance(field, serializers.CharField):
                fields[name] = WriteOnlyCharField(*field._args, **field._kwargs)

        self._add_translation_fields(fields)

        return fields

    def _translation_config(self):
        from .translations import get_translation_config

        return get_translation_config(self.Meta.model)

    def _add_translation_fields(self, fields):
        """
        Translated fields: proxies are read-only (modeltranslation's
        original field writes the active language), and values kept
        outside the model's columns (parler) travel as <field>__<code>.
        """
        config = self._translation_config()

        if config is None:
            return

        for name in config.adapter.readonly_fields():
            if name in fields:
                fields[name].read_only = True

        listed = getattr(self.Meta, "fields", None)

        for column, (name, code) in config.virtual_columns().items():
            if listed != "__all__" and name not in (listed or ()):
                continue

            model_field = config.adapter.model_field(name)

            if model_field is not None:
                fields[column] = build_translation_field(
                    self, config, model_field, column, name, code
                )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        # Staff who are not superusers grant only what they have.
        instance = self.instance if isinstance(self.instance, models.Model) else None
        request = self.context.get("request")
        check_permission_changes(self.Meta.model, instance, attrs, request)
        self._check_rich_text_links(instance, attrs, request)
        self._check_required_languages(instance, attrs)

        return attrs

    def _check_required_languages(self, instance, attrs):
        """
        The languages a studio requires (the default one by default)
        must have every translated field the model requires.
        """
        from .translations import is_empty

        config = self._translation_config()

        if config is None:
            return

        errors = {}

        for name, per_language in config.columns().items():
            model_field = config.adapter.model_field(name)

            if model_field is None or model_field.blank:
                continue

            for code in config.required:
                column = per_language.get(code)

                if column is None or (column not in attrs and instance is not None):
                    continue

                value = attrs[column] if column in attrs else None

                if is_empty(value):
                    errors[column] = [
                        serializers.Field.default_error_messages["required"]
                    ]

        if errors:
            raise serializers.ValidationError(errors)

    def _check_rich_text_links(self, instance, attrs, request):
        """
        New links in rich text must point at objects the editor may see,
        or the rendered page would reveal their URLs.
        """
        from .rich_text import check_links

        if request is None or getattr(request, "user", None) is None:
            return

        errors = {}

        for name, value in attrs.items():
            if not isinstance(value, (str, dict, list)):
                continue

            previous = getattr(instance, name, None) if instance is not None else None
            field_errors = check_links(request, value, previous)

            if field_errors:
                errors[name] = sorted(set(field_errors))

        if errors:
            raise serializers.ValidationError(errors)

    def save(self, **kwargs):
        from .uploads import TemporaryUpload, discard_upload

        # What the server sets itself (the tenant, the creator) is
        # validated with the fields the serializer writes.
        self._server_set_fields = frozenset(kwargs)
        instance = super().save(**kwargs)

        # Attached uploads were copied to the field's own storage.
        for value in (self.validated_data or {}).values():
            if isinstance(value, TemporaryUpload):
                discard_upload(value)

        return instance

    def create(self, validated_data):
        serializers.raise_errors_on_nested_writes("create", self, validated_data)

        return self._validate_and_save(None, validated_data)

    def update(self, instance, validated_data):
        serializers.raise_errors_on_nested_writes("update", self, validated_data)

        return self._validate_and_save(instance, validated_data)

    def _validate_and_save(self, instance, validated_data):
        """
        Like the classic admin's form save: the values are set on the
        object, the model's validation runs (clean(), the unique checks
        and the constraints), then the studio's save_model saves it and
        save_related sets its many-to-many fields. Without a studio, the
        object is saved as ModelSerializer would.
        """
        from .fallbacks import apply_on_save, apply_on_save_many
        from .validation import full_clean, uses_plain_create

        studio = self.context.get("studio")
        model = self.Meta.model
        many_to_many = {field.name for field in model._meta.many_to_many}
        config = self._translation_config()
        virtual = config.virtual_columns() if config else {}
        # Translations kept outside the model's columns (parler) are set
        # through the adapter; the model's save stores them.
        translated = {
            name: validated_data.pop(name)
            for name in list(validated_data)
            if name in virtual
        }
        values = {
            name: value
            for name, value in validated_data.items()
            if name not in many_to_many
        }
        change = instance is not None

        if instance is None:
            instance = model(**values)
        else:
            for name, value in values.items():
                setattr(instance, name, value)

        for column, value in translated.items():
            field_name, code = virtual[column]
            config.adapter.set_value(instance, field_name, code, value)

        # Empty fields with an on_save fallback take its value.
        apply_on_save(studio, instance)
        apply_on_save_many(studio, instance, validated_data)
        full_clean(self, instance, getattr(self, "_server_set_fields", ()))

        if studio is not None:
            request = self.context.get("request")
            data = dict(validated_data)
            studio.save_model(request, instance, data, change)
            studio.save_related(request, instance, data, change)

            return instance

        if change or uses_plain_create(model):
            instance.save(force_insert=not change)
        else:
            # The manager's own create() (a singleton updates the existing
            # object), with the values as clean() left them.
            instance = model._default_manager.create(
                **{name: getattr(instance, name) for name in values}
            )

        for name, value in validated_data.items():
            if name in many_to_many:
                getattr(instance, name).set(value)

        return instance

    def check_values(self, instance):
        """
        Validate the serializer's values against a copy of instance as
        a save would (the values set on it, then the model's clean(),
        unique checks and constraints), without saving anything: for
        unpublished changes, which are validated when saved and stored
        apart from the object (see content_studio.pending). Returns the
        copy, with the values set.
        """
        from .fallbacks import apply_on_save
        from .validation import full_clean

        model = self.Meta.model
        many_to_many = {field.name for field in model._meta.many_to_many}
        config = self._translation_config()
        virtual = config.virtual_columns() if config else {}
        candidate = copy.copy(instance)

        for name, value in self.validated_data.items():
            if name in many_to_many:
                continue

            if name in virtual:
                field_name, code = virtual[name]
                config.adapter.set_value(candidate, field_name, code, value)
            else:
                setattr(candidate, name, value)

        apply_on_save(self.context.get("studio"), candidate)
        full_clean(self, candidate)

        return candidate

    def get_field_names(self, declared_fields, info):
        fields = list(super().get_field_names(declared_fields, info))

        # django-taggit's managers are left out of "__all__" by DRF
        # (they do not serialize); the admin edits them like any field.
        if getattr(self.Meta, "fields", None) in (serializers.ALL_FIELDS, None):
            excluded = set(getattr(self.Meta, "exclude", None) or ())

            for manager in third_party.taggable_managers(self.Meta.model):
                if manager.name not in fields and manager.name not in excluded:
                    fields.append(manager.name)

        for name in self._get_named_properties():
            if name not in fields and name not in declared_fields:
                fields.append(name)

        return fields

    def _get_named_properties(self) -> list[str]:
        """
        The named properties that are public properties of the model.
        """
        model = self.Meta.model

        return [
            name
            for name in sorted(self.named_properties)
            if not name.startswith("_")
            and isinstance(inspect.getattr_static(model, name, None), property)
        ]

    def build_property_field(self, field_name, model_class):
        """
        Create a ReadOnlyField for property attributes.
        """
        return serializers.ReadOnlyField, {}

    def build_standard_field(self, field_name, model_field):
        from .blocks import BlockField

        field_class, field_kwargs = super().build_standard_field(
            field_name, model_field
        )

        if isinstance(model_field, BlockField):
            field_class = BlockSerializerField
            field_kwargs["block_field"] = model_field

        if isinstance(model_field, models.FileField):
            field_class = ContentFileField
            field_kwargs = {
                key: value
                for key, value in field_kwargs.items()
                if key in ("required", "read_only", "label", "help_text")
            }
            field_kwargs["model_field"] = model_field
            # A blank file field can be cleared.
            field_kwargs["allow_null"] = model_field.blank

        if third_party.is_money_field(model_field):
            field_class = third_party.MoneySerializerField
            field_kwargs = {
                key: value
                for key, value in field_kwargs.items()
                if key in ("required", "read_only", "label", "help_text", "allow_null")
            }
            field_kwargs["model_field"] = model_field

        if third_party.is_country_field(model_field) and issubclass(
            field_class, serializers.ChoiceField
        ):
            field_class = third_party.CountrySerializerField

        if third_party.is_multiple_country_field(model_field):
            field_class = third_party.MultipleCountrySerializerField
            field_kwargs = {
                key: value
                for key, value in field_kwargs.items()
                if key in ("required", "read_only", "label", "help_text")
            }
            field_kwargs["model_field"] = model_field

        if postgres.is_range_field(model_field):
            field_class = RangeSerializerField
            field_kwargs = {
                key: value
                for key, value in field_kwargs.items()
                if key in ("required", "read_only", "label", "help_text", "allow_null")
            }
            field_kwargs["model_field"] = model_field

        return field_class, field_kwargs

    def build_field(self, field_name, info, model_class, nested_depth):
        """
        Override to handle property fields.
        """
        # django-taggit's tags: a list of names (DRF skips the manager).
        for manager in third_party.taggable_managers(model_class):
            if manager.name == field_name:
                return third_party.TagListSerializerField, {
                    "model_field": manager,
                    "label": manager.verbose_name,
                    "required": False,
                }

        # A translated attribute of a parler model is a proxy of the
        # active language, not a model field.
        parler_meta = getattr(model_class, "_parler_meta", None)

        if parler_meta is not None and field_name in parler_meta.get_all_fields():
            return serializers.ReadOnlyField, {}

        # Check if this is a property
        if hasattr(model_class, field_name):
            attr = getattr(model_class, field_name)
            if isinstance(attr, property):
                return self.build_property_field(field_name, model_class)

        # Fall back to default behavior for regular fields
        return super().build_field(field_name, info, model_class, nested_depth)


def build_translation_field(serializer, config, model_field, column, name, code):
    """
    A serializer field for a translation kept outside the model's
    columns: read and written through the adapter.
    """
    field_class, kwargs = serializer.build_standard_field(column, model_field)
    required = code in config.required and not model_field.blank
    kwargs.pop("required", None)
    kwargs["required"] = required
    kwargs["label"] = f"{model_field.verbose_name} ({config.language_name(code)})"

    if issubclass(field_class, serializers.CharField) and not required:
        kwargs["allow_blank"] = True

    if not required:
        kwargs["allow_null"] = True

    adapter = config.adapter

    class TranslationValueField(field_class):
        def get_attribute(self, instance):
            return adapter.get_value(instance, name, code)

    return TranslationValueField(**kwargs)


class RelatedItemSerializer(serializers.Serializer):
    """
    Serializer for use in the relations endpoint. The id is PK-agnostic:
    models are free to use integer or string primary keys. The display of an
    item is resolved through the related model admin's
    get_relation_display: description and icon are present when customized.
    """

    id = serializers.CharField()
    __str__ = serializers.CharField()
    description = serializers.CharField(required=False)
    icon = serializers.CharField(required=False)
    initials = serializers.CharField(required=False)
    avatar = serializers.CharField(required=False)


def session_user_field_names(user_model) -> list[str]:
    """
    The session user fields: id, the username field, and the optional
    name fields when the user model has them (custom user models may
    not).
    """
    fields = ["id", "username"]

    for name in ("first_name", "last_name"):
        try:
            user_model._meta.get_field(name)
        except FieldDoesNotExist:
            continue
        fields.append(name)

    return fields


_session_user_serializers: dict = {}


def get_session_user_serializer():
    """
    Build the session user serializer lazily: get_user_model() cannot be
    called at import time (the app registry may not be ready yet), and
    custom user models may lack the name fields.
    """
    user_model = get_user_model()

    if user_model in _session_user_serializers:
        return _session_user_serializers[user_model]

    class SessionUserSerializer(serializers.ModelSerializer):
        class Meta:
            model = user_model
            fields = session_user_field_names(user_model)

    if user_model.USERNAME_FIELD != "username":
        # A declared field is needed when the username field has
        # another name; a redundant source is rejected by DRF.
        SessionUserSerializer._declared_fields["username"] = serializers.CharField(
            source=user_model.USERNAME_FIELD
        )

    _session_user_serializers[user_model] = SessionUserSerializer
    return SessionUserSerializer


def serialize_array_field(field, data: dict) -> dict:
    """
    The model info of an ArrayField: its base field (the type of the
    items) and its size, the most items it takes. Items with choices
    are picked from them in a multi-select.
    """
    base = field.base_field
    base_data: dict = {"type": base.__class__.__name__}

    if getattr(base, "max_length", None) is not None:
        base_data["max_length"] = base.max_length

    extra: dict = {"base_field": base_data}

    if field.size is not None:
        extra["size"] = field.size

    if getattr(base, "choices", None) and not getattr(field, "choices", None):
        extra["choices"] = base.choices

        if "widget_class" not in data:
            extra["widget_class"] = "MultiSelectWidget"

    return extra


class ModelSerializer:
    def __init__(self, model: type[models.Model]):
        self.model = model

    def serialize(self):
        model = self.model

        tenant_field = get_tenant_field_name(self.model)

        return {
            "label": model._meta.label_lower,
            "verbose_name": model._meta.verbose_name,
            "verbose_name_plural": model._meta.verbose_name_plural,
            "fields": self.get_fields(),
            "tenant_field": tenant_field,
            # Combinations of fields the editor checks for duplicates.
            "unique_sets": [
                unique_set.serialize() for unique_set in get_unique_sets(model)
            ],
        }

    def get_fields(self):
        fields = {
            "__str__": {
                "type": "CharField",
                "readonly": True,
            }
        }
        standard_fields = self.model._meta.fields
        m2m_fields = self.model._meta.many_to_many

        tenant_field = get_tenant_field_name(self.model)

        for field in standard_fields + m2m_fields:
            fields[field.name] = self.get_field(field)

            # The tenant is set from the selected tenant, never edited.
            if field.name == tenant_field:
                fields[field.name]["readonly"] = True

        # django-money's currency columns are edited with their amount.
        for name in third_party.currency_field_names(self.model):
            if name in fields:
                fields[name]["readonly"] = True

        self.add_translation_fields(fields)

        return fields

    def add_translation_fields(self, fields):
        """
        Translation columns are labelled with their language, and
        translations kept outside the model's columns (parler) are
        described by the translations model's fields.
        """
        from .translations import get_translation_config

        config = get_translation_config(self.model)

        if config is None:
            return

        for name, per_language in config.columns().items():
            model_field = config.adapter.model_field(name)

            if model_field is None:
                continue

            # With a column for every language (title_en, title_nl) the
            # default language's column describes the field, but its
            # label is the field's own.
            label = (
                model_field.verbose_name
                if model_field.name == name
                else name.replace("_", " ")
            )

            if name not in fields:
                fields[name] = {**self.get_field(model_field), "verbose_name": label}

            for code, column in per_language.items():
                data = dict(fields.get(column) or self.get_field(model_field))
                # modeltranslation's columns are Translation* subclasses;
                # the frontend picks widgets by the original field's type.
                for key in ("type", "widget_class"):
                    if key in fields[name]:
                        data[key] = fields[name][key]
                # The field itself keeps its own label: the editor shows
                # it with a language badge.
                if column != name:
                    data["verbose_name"] = f"{label} ({config.language_name(code)})"
                # Only the required languages must be complete.
                data["required"] = code in config.required and not model_field.blank

                if column == name:
                    data.pop("readonly", None)

                fields[column] = data

            if name in config.adapter.readonly_fields():
                fields[name]["readonly"] = True

    def get_field(self, field):
        data = {
            "verbose_name": field.verbose_name,
            # Match Django admin semantics: blank controls whether a
            # value must be provided.
            "required": not field.blank,
            "type": field.__class__.__name__,
        }

        if hasattr(field, "widget_class"):
            data["widget_class"] = field.widget_class.__name__

            # A custom widget needs its component and script too.
            if custom_components.custom_kind(field.widget_class, CustomWidget):
                data["widget_class"] = "CustomWidget"
                data["widget"] = as_instance(field.widget_class).serialize()
        elif is_permission_field(field):
            # Permissions are picked in a matrix of models and actions.
            data["widget_class"] = "PermissionMatrixWidget"

        if is_permission_field(field):
            # The matrix marks what the groups picked in this field give.
            from .permission_matrix import group_field_name

            groups_field = group_field_name(self.model)

            if groups_field:
                data["groups_field"] = groups_field

        if hasattr(field, "format_class"):
            data["format_class"] = field.format_class.__name__

            if custom_components.custom_kind(field.format_class, CustomFormat):
                data["format_class"] = "CustomFormat"
                data["format"] = as_instance(field.format_class).serialize()

        if field.help_text:
            data["help_text"] = field.help_text

        if is_jsonable(field.default):
            data["default"] = field.default

        # The user model's create form defaults (a new user is staff).
        from .users import CREATE_DEFAULTS, is_user_model

        if is_user_model(self.model) and field.name in CREATE_DEFAULTS:
            data["default"] = CREATE_DEFAULTS[field.name]

        if not field.editable:
            data["readonly"] = True

        if field.primary_key:
            data["primary_key"] = True
            data["readonly"] = True

        # Unique fields get a duplicate check while editing; the primary
        # key is read-only and never checked.
        if field.unique and not field.primary_key:
            data["unique"] = True

        # django-taggit's tags are names typed in a tag input, not a
        # picker of related objects.
        if field.is_relation and not third_party.is_taggable_manager(field):
            data["related_model"] = field.related_model._meta.label_lower

        if third_party.is_money_field(field):
            data.update(third_party.money_info(field))

        if third_party.is_multiple_country_field(field):
            data["multiple"] = True

        if getattr(field, "choices", None) is not None:
            # Callable choices (django-countries' CountryField among them)
            # come as an iterator that the JSON encoder turns into an
            # object; the frontend reads a list of [value, label] pairs.
            data["choices"] = (
                field.choices
                if isinstance(field.choices, (list, tuple))
                else list(field.choices)
            )

        if getattr(field, "max_length", None) is not None:
            data["max_length"] = field.max_length

        if postgres.is_array_field(field):
            data.update(serialize_array_field(field, data))

        if postgres.is_range_field(field):
            data["range_kind"] = postgres.range_kind(field)

        # A plain field with a ColorValidator gets the color picker's
        # notation from the validator; a ColorField sets its own below.
        color_validator = next(
            (v for v in field.validators if isinstance(v, ColorValidator)), None
        )
        if color_validator is not None:
            data["color_format"] = color_validator.color_format or "hex"
            data["alpha"] = color_validator.alpha

        if getattr(field, "cs_get_field_attributes", None):
            data.update(field.cs_get_field_attributes())

        return data

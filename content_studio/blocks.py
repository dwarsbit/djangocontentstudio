import contextvars
import copy
import json
import re
import uuid
from types import SimpleNamespace
from typing import Any

from django.apps import apps
from django.contrib.staticfiles import finders
from django.core import checks
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models.query_utils import DeferredAttribute
from django.template.loader import render_to_string
from django.utils.text import camel_case_to_spaces
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from . import custom_components
from .settings import cs_settings

__all__ = [
    "Block",
    "BlockField",
    "CustomBlockPreview",
]

###
# Blocks are the building parts of a BlockField: an ordered list of
# content blocks that editors add, reorder and remove freely. A block
# declares its fields as plain (unbound) Django model fields, which pick
# the widget and validate the block's data. Blocks are not models: they
# have no table, and all block data lives in the BlockField's JSON column.
###

META_OPTIONS = {
    "name",
    "verbose_name",
    "description",
    "icon",
    "template_name",
    "limit_choices_to",
    "layout",
    "title_field",
    "preview",
}

# Meta.layout values: how the editor lays out a block's block fields.
LAYOUTS = (None, "columns")

# Meta.preview's built-in values: how the editor shows a block.
PREVIEWS = (None, "line", "image", "text")


class CustomBlockPreview:
    """
    A block preview of your own for the block editor: a React component
    in a static JavaScript file that shows the block in the editor. Set
    it as a block's Meta.preview. Subclass it and set component, the name
    the file registers the component under (registerBlockPreview from
    "@content-studio/admin"), and js, the file's path in your static
    files. The admin loads the file the first time a page shows the
    block. Options from get_options() reach the component as its options
    prop.
    """

    # The name the script registers the component under, such as
    # "acme.CalloutPreview".
    component: str | None = None
    # The script's path in your static files.
    js: str | None = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        custom_components.check_class(cls)

    def get_options(self) -> dict[str, Any]:
        """The preview's options for the admin, as JSON-safe values."""
        return {}

    def serialize(self) -> dict[str, Any]:
        return custom_components.serialize(self, "CustomBlockPreview")


def custom_preview(preview) -> type | None:
    """The CustomBlockPreview class of a Meta.preview, or None."""
    return custom_components.custom_kind(preview, CustomBlockPreview)


def serialize_preview(preview):
    """A block's Meta.preview, as the admin needs it."""
    cls = custom_preview(preview)

    if cls is None or cls is CustomBlockPreview or not cls.component or not cls.js:
        # A bad preview is reported by E075; the block shows as a card.
        return preview if preview in PREVIEWS else None

    instance = preview if isinstance(preview, CustomBlockPreview) else cls()
    return instance.serialize()


def preview_errors(block) -> list[str]:
    """Why a block's Meta.preview cannot work (E075)."""
    preview = block._meta.preview
    cls = custom_preview(preview)
    owner = f"{block.__name__}.Meta.preview"

    if cls is None:
        if preview in PREVIEWS:
            return []
        return [
            f"{owner} must be None, 'line', 'image', 'text' or a "
            f"CustomBlockPreview subclass, not {preview!r}."
        ]

    if cls is CustomBlockPreview or not cls.component or not cls.js:
        return [
            f"{owner}: use a subclass of CustomBlockPreview that sets "
            "component and js."
        ]

    if not finders.find(cls.js):
        return [
            f"{owner}: {cls.__name__}.js names the static file {cls.js!r}, "
            "which no static files finder has."
        ]

    return []


# While a BlockField serializes its blocks for the admin: the level of the
# block list being serialized and the field's max_depth. Blocks may hold
# their own type, so serializing stops at the deepest level they can be.
_serializing: contextvars.ContextVar[tuple[int, int] | None] = contextvars.ContextVar(
    "content_studio_blocks_serializing", default=None
)

# Field kinds a block cannot store as a JSON value.
UNSUPPORTED_FIELDS = (
    models.ManyToManyField,
    models.FileField,
    models.AutoField,
    models.BigAutoField,
    models.SmallAutoField,
)


class BlockOptions:
    def __init__(self, cls, meta):
        unknown = set(vars(meta)) - META_OPTIONS if meta else set()
        unknown = {key for key in unknown if not key.startswith("_")}

        if unknown:
            raise TypeError(
                f"{cls.__name__}.Meta has invalid attribute(s): "
                f"{', '.join(sorted(unknown))}"
            )

        base_name = re.sub(r"Block$", "", cls.__name__) or cls.__name__

        self.name = getattr(meta, "name", None) or camel_case_to_spaces(
            base_name
        ).replace(" ", "_")
        self.verbose_name = getattr(meta, "verbose_name", None) or (
            camel_case_to_spaces(base_name).capitalize()
        )
        self.description = getattr(meta, "description", "")
        self.icon = getattr(meta, "icon", None)
        self.template_name = getattr(meta, "template_name", None)
        # The options of the block's fields by other values of the block,
        # as Field(limit_choices_to=...) takes them: {"city":
        # Q(country=F("country"))}. F() names a field of the same block.
        self.limit_choices_to = dict(getattr(meta, "limit_choices_to", None) or {})
        # "columns": the editor puts the block's lists, or the blocks of
        # its one list, side by side.
        self.layout = getattr(meta, "layout", None)
        # A short text field the editor shows in the block's header, such
        # as the title of a collapsible block.
        self.title_field = getattr(meta, "title_field", None)
        # How the block editor shows the block: "line" (a divider), "image"
        # (its first image), "text" (its first text), a CustomBlockPreview,
        # or None for a card with a one-line summary.
        self.preview = getattr(meta, "preview", None)

        from . import dependent_choices

        for name, limit in self.limit_choices_to.items():
            dependent_choices.validate(
                limit, f"{cls.__name__}.Meta.limit_choices_to[{name!r}]"
            )


class BlockMeta(type):
    """
    Collects the declared model fields, like a model's metaclass but
    without a table: the fields are never bound to a model.
    """

    def __new__(mcs, name, bases, attrs):
        meta = attrs.pop("Meta", None)
        declared = {
            key: value
            for key, value in attrs.items()
            if isinstance(value, models.Field)
        }

        for key in declared:
            attrs.pop(key)

        cls = super().__new__(mcs, name, bases, attrs)

        base_fields = {}
        for base in reversed(cls.__mro__[1:]):
            base_fields.update(getattr(base, "base_fields", {}))

        for key, field in declared.items():
            field.set_attributes_from_name(key)
            base_fields[key] = field

        cls.base_fields = base_fields
        cls._meta = BlockOptions(cls, meta)

        return cls


class Block(metaclass=BlockMeta):
    """
    A block type of a BlockField. Declare its fields as model fields:

        class ImageBlock(Block):
            image = MediaField()
            caption = models.CharField(max_length=200, blank=True)

            class Meta:
                verbose_name = "Image"
                icon = "ph-bold ph-image"
    """

    @classmethod
    def get_fields(cls) -> dict[str, models.Field]:
        """The block's fields, with lazy relations resolved."""
        for field in cls.base_fields.values():
            remote_field = getattr(field, "remote_field", None)

            if remote_field is not None and isinstance(remote_field.model, str):
                remote_field.model = apps.get_model(remote_field.model)

        return cls.base_fields

    @classmethod
    def get_template_name(cls) -> str:
        """
        Meta.template_name, or "<app_label>/blocks/<name>.html" for the
        app that defines the block.
        """
        if cls._meta.template_name:
            return cls._meta.template_name

        app_config = apps.get_containing_app_config(cls.__module__)
        prefix = f"{app_config.label}/" if app_config else ""

        return f"{prefix}blocks/{cls._meta.name}.html"

    @classmethod
    def get_context(cls, block: "BoundBlock") -> dict:
        """The template context of a block; override to add to it."""
        return {"block": block, "value": block.value}

    @classmethod
    def clean(
        cls, data, get_queryset=None, request=None, *, level=0, max_depth=None
    ) -> dict:
        """
        Validates the block's data and returns it as stored: declared
        fields only, relations as primary keys, JSON-serializable values.
        Raises BlockErrors with a dict of field errors; the errors of a
        block field in the block are that field's BlockErrors.

        With get_queryset (the admin's save), the values of fields in
        Meta.limit_choices_to must also fit the block's other values.
        `level` is the level of the list the block is in (0 for the
        model field's own list); block fields in the block below
        max_depth take no blocks.
        """
        if not isinstance(data, dict):
            data = {}

        cleaned, errors = {}, {}

        for name, field in cls.get_fields().items():
            if isinstance(field, BlockField):
                value = data.get(name)
                value = field.get_default() if value is None else value

                if max_depth is not None and level + 1 > max_depth:
                    # Too deep for blocks: the list stays empty.
                    if value:
                        errors[name] = [too_deep_message(max_depth)]
                    else:
                        cleaned[name] = []
                    continue

                try:
                    field.validate(value, None)
                    cleaned[name] = field.clean_blocks(
                        value,
                        get_queryset,
                        request,
                        level=level + 1,
                        max_depth=max_depth,
                    )
                except ValidationError as e:
                    errors[name] = e.messages
                except BlockErrors as e:
                    errors[name] = e.errors

                continue

            try:
                if field.is_relation:
                    value = clean_relation(field, data.get(name), get_queryset)
                elif name in data:
                    value = field.clean(data[name], None)
                else:
                    value = field.clean(field.get_default(), None)
            except ValidationError as e:
                errors[name] = e.messages
                continue

            cleaned[name] = to_json(value)

        if get_queryset is not None:
            errors.update(cls._dependent_errors(cleaned, errors, request))

        if errors:
            raise BlockErrors(errors)

        return cleaned

    @classmethod
    def _dependent_errors(cls, cleaned, errors, request) -> dict:
        """The fields whose values do not fit the block's other values."""
        from .dependent_choices import allows, error_message, referenced_fields

        fields = cls.get_fields()
        found = {}

        for name, limit in cls._meta.limit_choices_to.items():
            field = fields.get(name)
            names = referenced_fields(limit)

            if field is None or name in errors or any(n in errors for n in names):
                continue

            if not allows(limit, field, cleaned.get(name), cleaned, request):
                labels = [fields[n].verbose_name if n in fields else n for n in names]
                found[name] = [error_message(None, labels)]

        return found

    @classmethod
    def serialize(cls) -> dict:
        from .dependent_choices import serialize as serialize_limit
        from .serializers import ModelSerializer

        serializer = ModelSerializer(model=None)

        return {
            "name": cls._meta.name,
            "verbose_name": cls._meta.verbose_name,
            "description": cls._meta.description,
            "icon": cls._meta.icon,
            # The same shape as a model field, so the admin renders block
            # fields with the regular widgets.
            "fields": {
                name: serializer.get_field(field)
                for name, field in cls.get_fields().items()
            },
            "layout": cls._meta.layout,
            "title_field": cls._meta.title_field,
            "preview": serialize_preview(cls._meta.preview),
            "limit_choices_to": {
                name: serialize_limit(limit)
                for name, limit in cls._meta.limit_choices_to.items()
            },
        }


def block_editor_css_paths() -> list[str]:
    """The BLOCK_EDITOR_CSS setting as a list of paths (one may be a string)."""
    value = cs_settings.BLOCK_EDITOR_CSS

    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [path for path in value if isinstance(path, str) and path]


def block_editor_css_urls() -> list[str]:
    """The URLs of the block editor's stylesheets, for the admin's page."""
    from django.templatetags.static import static

    return [static(path) for path in block_editor_css_paths()]


def block_editor_css_errors() -> list[str]:
    """Why the BLOCK_EDITOR_CSS setting cannot work (E076)."""
    value = cs_settings.BLOCK_EDITOR_CSS

    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)) or not all(
        isinstance(path, str) and path for path in value
    ):
        return [
            "The BLOCK_EDITOR_CSS setting must be a list of paths in your "
            f"static files, not {cs_settings.BLOCK_EDITOR_CSS!r}."
        ]
    return [
        f"The BLOCK_EDITOR_CSS setting names the static file {path!r}, which "
        "no static files finder has."
        for path in value
        if not finders.find(path)
    ]


# The data-block-* attributes the block editor sets itself.
RESERVED_STYLE_NAMES = ("type", "id")


def styled_by_value(field) -> bool:
    """
    Whether the block editor puts a field's value on its block as
    data-block-<field>, for BLOCK_EDITOR_CSS: fields with choices and
    BooleanFields, whose values are small and stable.
    """
    return isinstance(field, models.BooleanField) or bool(
        getattr(field, "choices", None)
    )


def style_attribute_name(name: str) -> str:
    """
    A field's data-block-* name (without the prefix): lowercase, with
    underscores as dashes. frontend block-editor/schema.ts
    styleAttributeOf keeps the same rules.
    """
    return name.lower().replace("_", "-")


def too_deep_message(max_depth: int) -> str:
    return ngettext(
        "Blocks go at most %(depth)d level deep.",
        "Blocks go at most %(depth)d levels deep.",
        max_depth,
    ) % {"depth": max_depth}


def clean_relation(field, value, get_queryset=None):
    """
    A related object is given as {"id": ...} (the admin's shape) or as a
    bare primary key, and stored as its primary key.
    """
    if isinstance(value, dict):
        value = value.get("id")

    if value in field.empty_values:
        if not field.blank:
            raise ValidationError(field.error_messages["blank"], code="blank")
        return None

    model = field.related_model
    queryset = get_queryset(model) if get_queryset else model._default_manager.all()

    try:
        pk = model._meta.pk.to_python(value)
        queryset.get(pk=pk)
    except (ValidationError, ValueError, TypeError, ObjectDoesNotExist):
        raise ValidationError(_("Unknown related item."), code="invalid")

    return pk


def to_json(value):
    """Dates, decimals and UUIDs are stored the way Django encodes them."""
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


class BlockErrors(Exception):
    """
    Errors of a list of blocks: either a list of messages about the whole
    list, or per block (by index) a dict of field errors. A field's errors
    are a list of messages, or for a block field in the block, its own
    BlockErrors' errors.
    """

    def __init__(self, errors: list | dict):
        self.errors = errors
        super().__init__(errors)

    def as_validation_error(self) -> ValidationError:
        """One message per error, prefixed with where it is."""
        return ValidationError(
            [
                f"{', '.join(map(str, path))}: {message}" if path else message
                for path, message in self.messages(self.errors)
            ]
        )

    @classmethod
    def messages(cls, errors, path=()):
        if isinstance(errors, list):
            for message in errors:
                yield path, message
            return

        for index, fields in errors.items():
            number = index + 1
            block = (
                _("block %(number)s") % {"number": number}
                if path
                else _("Block %(number)s") % {"number": number}
            )

            for name, field_errors in fields.items():
                yield from cls.messages(field_errors, (*path, block, name))

    def as_data(self):
        """The errors keyed like the value: <index>.data.<field>."""
        return as_data(self.errors)


def as_data(errors):
    if isinstance(errors, list):
        return errors

    return {
        str(index): {"data": {name: as_data(e) for name, e in fields.items()}}
        for index, fields in errors.items()
    }


def iter_blocks(value, field):
    """
    The (Block, data) of every block in a list of blocks, the blocks of
    block fields in those blocks included. Skips what is not a block of
    a known type.
    """
    if not isinstance(value, list):
        return

    block_types = field.block_types

    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("data"), dict):
            continue

        block = block_types.get(item.get("type"))

        if block is None:
            continue

        yield block, item["data"]

        for name, sub_field in block.get_fields().items():
            if isinstance(sub_field, BlockField):
                yield from iter_blocks(item["data"].get(name), sub_field)


class BoundBlock:
    """
    One block of a page, for templates: its id, its type, the Block class
    and its value, a dict of the block's fields as Python values (related
    objects instead of primary keys, dates instead of strings).
    """

    def __init__(self, id, type, block, value):
        self.id = id
        self.type = type
        self.block = block
        self.value = value

    def __repr__(self):
        return f"<BoundBlock {self.type} {self.id}>"

    def render(self, context=None, request=None) -> str:
        return render_to_string(
            self.block.get_template_name(),
            {**(context or {}), **self.block.get_context(self)},
            request,
        )


class BlockList(list):
    """
    The value of a BlockField: the stored list of blocks, which also knows
    its block types. `blocks` gives the blocks as BoundBlocks.
    """

    def __init__(self, value, field):
        super().__init__(value)
        self.field = field

    @property
    def blocks(self) -> list[BoundBlock]:
        """
        The blocks, ready for templates. Related objects take one query per
        related model, for the blocks inside blocks too; blocks of a type
        the field no longer has are left out.
        """
        bound = getattr(self, "_bound", None)

        if bound is not None:
            return bound

        wanted: dict[type[models.Model], set] = {}

        for block, data in iter_blocks(self, self.field):
            for name, field in block.get_fields().items():
                pk = related_pk(field, data.get(name))
                if pk is not None:
                    wanted.setdefault(field.related_model, set()).add(pk)

        objects = {
            model: model._default_manager.in_bulk(pks) for model, pks in wanted.items()
        }

        return self._bind(objects)

    def _bind(self, objects) -> list[BoundBlock]:
        block_types = self.field.block_types
        bound = []

        for item in self:
            if not isinstance(item, dict) or item.get("type") not in block_types:
                continue

            block = block_types[item["type"]]
            data = item.get("data") if isinstance(item.get("data"), dict) else {}
            value = {}

            for name, field in block.get_fields().items():
                if isinstance(field, BlockField):
                    # Blocks inside the block, bound with the same objects.
                    raw = data.get(name)
                    nested = BlockList(raw if isinstance(raw, list) else [], field)
                    nested._bound = nested._bind(objects)
                    value[name] = nested
                elif field.is_relation:
                    pk = related_pk(field, data.get(name))
                    value[name] = (
                        objects[field.related_model].get(pk) if pk is not None else None
                    )
                elif name not in data:
                    value[name] = field.get_default()
                else:
                    try:
                        value[name] = field.to_python(data[name])
                    except ValidationError:
                        value[name] = data[name]

            bound.append(BoundBlock(item.get("id"), item["type"], block, value))

        return bound


def related_pk(field, value):
    """The primary key a block stores for a relation, or None."""
    if not field.is_relation or value in (None, ""):
        return None

    try:
        return field.related_model._meta.pk.to_python(value)
    except ValidationError:
        return None


class BlockDescriptor(DeferredAttribute):
    """
    Gives a BlockField's value as a BlockList, which knows its blocks. A
    data descriptor (it defines __set__), like Django's FileDescriptor, so
    reads always pass through it.
    """

    def __get__(self, instance, cls=None):
        if instance is None:
            return self

        value = super().__get__(instance, cls)

        if isinstance(value, list) and not isinstance(value, BlockList):
            value = BlockList(value, self.field)
            instance.__dict__[self.field.attname] = value

        return value

    def __set__(self, instance, value):
        instance.__dict__[self.field.attname] = value


class BlockField(models.JSONField):
    description = "An ordered list of content blocks."
    descriptor_class = BlockDescriptor

    def __init__(
        self,
        *args,
        blocks=(),
        min_num=None,
        max_num=None,
        text_block=None,
        max_depth=None,
        **kwargs,
    ):
        self.blocks = list(blocks)
        self.min_num = min_num
        self.max_num = max_num
        # The block that text between blocks is saved as: one of blocks,
        # with one HTMLField. The editor then shows the field as a
        # document of text and blocks.
        self.text_block = text_block
        # How deep blocks may sit inside blocks; None: BLOCK_MAX_DEPTH.
        # Only the model field's own max_depth counts.
        self.max_depth = max_depth

        kwargs.setdefault("default", list)

        super().__init__(*args, **kwargs)

    @property
    def block_types(self) -> dict[str, type[Block]]:
        return {block._meta.name: block for block in self.blocks}

    @property
    def text_block_name(self) -> str | None:
        block = self.text_block

        if isinstance(block, type) and issubclass(block, Block):
            return block._meta.name

        return None

    def get_max_depth(self) -> int:
        """max_depth, or else the BLOCK_MAX_DEPTH setting."""
        depth = (
            self.max_depth
            if self.max_depth is not None
            else cs_settings.BLOCK_MAX_DEPTH
        )

        # E075 reports a bad value; until then, blocks go one level deep.
        if not isinstance(depth, int) or isinstance(depth, bool) or depth < 0:
            return 1

        return depth

    def clean_blocks(
        self,
        value,
        get_queryset=None,
        request=None,
        *,
        level=0,
        max_depth=None,
    ) -> list[dict] | None:
        """
        Validates a list of blocks and returns it as stored. Raises
        BlockErrors. `get_queryset(model)` limits which related objects
        blocks may refer to; request is the admin's, for ChoiceFilter.
        `level` is the list's level below the model field's own list,
        max_depth the model field's.
        """
        if value is None:
            return None

        if max_depth is None:
            max_depth = self.get_max_depth()

        if not isinstance(value, list):
            raise BlockErrors([_("Enter a list of blocks.")])

        block_types = self.block_types
        errors, ids = [], set()

        for index, item in enumerate(value):
            number = index + 1

            if not isinstance(item, dict) or not isinstance(item.get("type"), str):
                errors.append(
                    _("Block %(number)s is not a valid block.") % {"number": number}
                )
            elif item["type"] not in block_types:
                errors.append(
                    _("Block %(number)s has an unknown type: %(type)s.")
                    % {"number": number, "type": item["type"]}
                )
            elif item.get("id") is not None and item["id"] in ids:
                errors.append(
                    _("Block %(number)s has the same id as another block.")
                    % {"number": number}
                )
            else:
                ids.add(item.get("id"))

        count = len(value)

        if self.min_num is not None and count < self.min_num:
            errors.append(
                ngettext(
                    "Add at least %(num)d block.",
                    "Add at least %(num)d blocks.",
                    self.min_num,
                )
                % {"num": self.min_num}
            )

        if self.max_num is not None and count > self.max_num:
            errors.append(
                ngettext(
                    "Use at most %(num)d block.",
                    "Use at most %(num)d blocks.",
                    self.max_num,
                )
                % {"num": self.max_num}
            )

        if errors:
            raise BlockErrors(errors)

        cleaned, block_errors = [], {}

        for index, item in enumerate(value):
            block = block_types[item["type"]]

            try:
                data = block.clean(
                    item.get("data"),
                    get_queryset,
                    request,
                    level=level,
                    max_depth=max_depth,
                )
            except BlockErrors as e:
                block_errors[index] = e.errors
                continue

            cleaned.append(
                {
                    "id": str(item.get("id") or uuid.uuid4()),
                    "type": item["type"],
                    "data": data,
                }
            )

        if block_errors:
            raise BlockErrors(block_errors)

        return cleaned

    def clean(self, value, model_instance):
        value = self.to_python(value)
        self.validate(value, model_instance)

        try:
            value = self.clean_blocks(value)
        except BlockErrors as e:
            raise e.as_validation_error()

        self.run_validators(value)

        return value

    def pre_save(self, model_instance, add):
        """
        Runs each block field's own save-time normalization, such as the
        HTMLField sanitizer, on the block data.
        """
        value = super().pre_save(model_instance, add)

        if not isinstance(value, list):
            return value

        saved = self.pre_save_blocks(value, add)
        setattr(model_instance, self.attname, saved)

        return saved

    def pre_save_blocks(self, value, add):
        block_types = self.block_types
        saved = []

        for item in value:
            block = (
                block_types.get(item.get("type")) if isinstance(item, dict) else None
            )

            if block is None or not isinstance(item.get("data"), dict):
                saved.append(item)
                continue

            data = dict(item["data"])

            for name, field in block.get_fields().items():
                if name not in data or field.is_relation:
                    continue

                if isinstance(field, BlockField):
                    if isinstance(data[name], list):
                        data[name] = field.pre_save_blocks(data[name], add)
                else:
                    holder = SimpleNamespace(**{field.attname: data[name]})
                    data[name] = to_json(field.pre_save(holder, add))

            saved.append({**item, "data": data})

        return saved

    def check(self, **kwargs):
        found = [*super().check(**kwargs), *self._check_max_depth()]
        found += self._check_blocks(level=0, max_depth=self.get_max_depth())
        unique = []

        # A block used in several lists is checked once per list.
        for message in found:
            if not any(
                message.id == other.id and message.msg == other.msg for other in unique
            ):
                unique.append(message)

        return unique

    def _check_max_depth(self):
        if self.max_depth is not None:
            depth, owner = self.max_depth, "max_depth"
        else:
            depth, owner = cs_settings.BLOCK_MAX_DEPTH, "The BLOCK_MAX_DEPTH setting"

        if isinstance(depth, int) and not isinstance(depth, bool) and depth >= 0:
            return []

        return [
            checks.Error(
                f"{owner} must be a non-negative integer.",
                obj=self,
                id="content_studio.E075",
            )
        ]

    def _check_blocks(self, prefix="", level=0, max_depth=1, obj=None):
        errors = []

        def error(msg):
            errors.append(
                checks.Error(
                    f"{prefix}{msg}", obj=obj or self, id="content_studio.E018"
                )
            )

        def editor_error(msg):
            errors.append(
                checks.Error(
                    f"{prefix}{msg}", obj=obj or self, id="content_studio.E075"
                )
            )

        if not self.blocks:
            error("BlockField needs at least one block in blocks.")

        names = set()

        for block in self.blocks:
            if not (isinstance(block, type) and issubclass(block, Block)):
                error(f"{block!r} in blocks is not a Block subclass.")
                continue

            if block._meta.name in names:
                error(f"Two blocks are named {block._meta.name!r}.")
            names.add(block._meta.name)

            for name, field in block.base_fields.items():
                if (
                    styled_by_value(field)
                    and style_attribute_name(name) in RESERVED_STYLE_NAMES
                    and block_editor_css_paths()
                ):
                    attribute = style_attribute_name(name)
                    errors.append(
                        checks.Warning(
                            f"{prefix}{block.__name__}.{name}: the block editor "
                            f"sets data-block-{attribute} itself, so this field's "
                            "value is not on the block for BLOCK_EDITOR_CSS.",
                            hint="Rename the field to style blocks by its value.",
                            obj=obj or self,
                            id="content_studio.W049",
                        )
                    )
                if isinstance(field, BlockField):
                    if level + 1 > max_depth:
                        # Too deep for blocks: fine when the list may stay
                        # empty, such as a block that holds its own type.
                        if not field.blank:
                            editor_error(
                                f"{block.__name__}.{name}: blocks go at most "
                                f"{max_depth} level(s) deep, so this block field "
                                "can hold no blocks here. Give it blank=True or "
                                "raise max_depth."
                            )
                    else:
                        errors.extend(
                            field._check_blocks(
                                prefix=f"{block.__name__}.{name}: ",
                                level=level + 1,
                                max_depth=max_depth,
                                obj=obj or self,
                            )
                        )
                elif isinstance(field, UNSUPPORTED_FIELDS):
                    error(
                        f"{block.__name__}.{name}: a "
                        f"{field.__class__.__name__} cannot be used in a block."
                    )
                elif field.is_relation:
                    try:
                        block.get_fields()
                    except (LookupError, ValueError):
                        error(
                            f"{block.__name__}.{name}: the related model "
                            f"{field.remote_field.model!r} is not installed."
                        )

            errors.extend(self._check_block_limits(block, obj or self, prefix))

            for message in self._check_block_editor_options(block):
                editor_error(message)

        for option in ("min_num", "max_num"):
            num = getattr(self, option)
            if num is not None and (
                not isinstance(num, int) or isinstance(num, bool) or num < 0
            ):
                error(f"{option} must be a non-negative integer.")

        if (
            isinstance(self.min_num, int)
            and isinstance(self.max_num, int)
            and self.min_num > self.max_num
        ):
            error("min_num cannot be greater than max_num.")

        if self.text_block is not None:
            for message in self._check_text_block():
                editor_error(message)

        return errors

    def _check_text_block(self):
        from .fields import HTMLField

        block = self.text_block

        if not (isinstance(block, type) and issubclass(block, Block)):
            return [f"text_block {block!r} is not a Block subclass."]

        if block not in self.blocks:
            return [f"text_block {block.__name__} is not one of the field's blocks."]

        fields = list(block.base_fields.values())

        if len(fields) != 1 or not isinstance(fields[0], HTMLField):
            return [
                f"text_block {block.__name__} must have exactly one field, an "
                "HTMLField: text between blocks is saved as that field."
            ]

        return []

    @staticmethod
    def _check_block_editor_options(block):
        """E075 for a block's Meta.layout and Meta.title_field."""
        messages = []
        meta = block._meta
        fields = block.base_fields

        if meta.layout not in LAYOUTS:
            messages.append(
                f"{block.__name__}.Meta.layout must be None or 'columns', "
                f"not {meta.layout!r}."
            )
        elif meta.layout == "columns" and not any(
            isinstance(field, BlockField) for field in fields.values()
        ):
            messages.append(
                f"{block.__name__}.Meta.layout is 'columns', but the block has "
                "no BlockField to lay out in columns."
            )

        title = meta.title_field

        if title is not None and not (
            isinstance(fields.get(title), models.CharField)
            and not fields[title].choices
        ):
            messages.append(
                f"{block.__name__}.Meta.title_field must name a CharField of the "
                f"block without choices, not {title!r}."
            )

        messages.extend(preview_errors(block))
        return messages

    @staticmethod
    def _check_block_limits(block, obj, prefix=""):
        """E071 for a block's Meta.limit_choices_to (dependent choices)."""
        from .checks import limit_errors

        if not block._meta.limit_choices_to:
            return []

        try:
            fields = block.get_fields()
        except (LookupError, ValueError):
            # E018 reports a related model that is not installed.
            return []

        messages = []

        for name, limit in block._meta.limit_choices_to.items():
            owner = f"{prefix}{block.__name__}.Meta.limit_choices_to[{name!r}]"
            field = fields.get(name)

            if field is None:
                found = [f"{owner}: {name!r} is not a field of the block."]
            else:
                found = limit_errors(owner, limit, field, fields)

            messages.extend(
                checks.Error(message, obj=obj, id="content_studio.E071")
                for message in found
            )

        return messages

    def cs_get_field_attributes(self):
        state = _serializing.get()
        level, max_depth = state if state else (0, self.get_max_depth())

        if level > max_depth:
            # Deeper than blocks may go: the list takes none.
            return {
                "blocks": [],
                "min_num": self.min_num,
                "max_num": self.max_num,
                "text_block": None,
                "too_deep": True,
            }

        token = _serializing.set((level + 1, max_depth))

        try:
            blocks = [
                block.serialize()
                for block in self.blocks
                if isinstance(block, type) and issubclass(block, Block)
            ]
        finally:
            _serializing.reset(token)

        attributes = {
            "blocks": blocks,
            "min_num": self.min_num,
            "max_num": self.max_num,
            "text_block": self.text_block_name,
        }

        if level == 0:
            attributes["max_depth"] = max_depth

        return attributes

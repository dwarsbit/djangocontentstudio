__all__ = [
    "BaseWidget",
    "BlockEditorWidget",
    "BlockListWidget",
    "BlockWidget",
    "CheckboxWidget",
    "CodeWidget",
    "ColorPickerWidget",
    "CountryWidget",
    "CoverImageWidget",
    "CustomWidget",
    "DateRangeWidget",
    "DateTimeWidget",
    "DateWidget",
    "DurationWidget",
    "EmailWidget",
    "EmbedWidget",
    "FileWidget",
    "ForeignKeyWidget",
    "IconPickerWidget",
    "InputWidget",
    "JSONSchemaWidget",
    "JSONWidget",
    "KeyValueWidget",
    "ListWidget",
    "ManyMediaWidget",
    "ManyToManyWidget",
    "MapWidget",
    "MarkdownWidget",
    "MediaWidget",
    "MoneyWidget",
    "MonthWidget",
    "MultiSelectWidget",
    "PasswordWidget",
    "PermissionMatrixWidget",
    "PhoneWidget",
    "RadioButtonWidget",
    "RangeWidget",
    "RatingWidget",
    "RichTextWidget",
    "SelectWidget",
    "SliderWidget",
    "SlugWidget",
    "SwitchWidget",
    "TagWidget",
    "TextAreaWidget",
    "TimeWidget",
    "ToggleGroupWidget",
    "URLPathWidget",
    "URLWidget",
]
import datetime
from decimal import Decimal
from typing import Any, Callable, Iterable, Optional, Union

from django.utils import timezone

from . import custom_components
from .colors import parse_color
from ._types import StrOrPromise

###
# Widgets determine what input field is used for a certain
# model field. Each Django model field has a default widget,
# but this can be overridden in the admin model.
#
# A widget is given as a class, or as an instance to pass options:
# widgets.TextAreaWidget(rows=10). A class is the instance without
# options.
###

DateOption = Union[datetime.date, Callable[[], datetime.date], None]

# The rich text editor's features, in toolbar order.
RICH_TEXT_FEATURES = (
    "heading",
    "blockquote",
    "code_block",
    "bold",
    "italic",
    "underline",
    "strike",
    "ordered_list",
    "bullet_list",
    "link",
    "image",
    "table",
)


# The languages CodeWidget highlights.
CODE_LANGUAGES = ("css", "html", "javascript", "json")


class BaseWidget:
    def companion_fields(self) -> list[str]:
        """
        Other model fields the widget fills along with its own, such as
        a map's longitude field. The API writes them with the field the
        widget sits on, though the form does not show them.
        """
        return []

    def get_options(self) -> dict:
        """
        The widget's options for the admin, as JSON-safe values. Unset
        options (None) are left out.
        """
        return {}

    def serialize(self) -> dict[str, Any]:
        return {
            "name": self.__class__.__name__,
            "options": {
                key: value
                for key, value in self.get_options().items()
                if value is not None
            },
        }


def is_aspect_ratio(value) -> bool:
    """Whether value is an aspect ratio of two positive ints, like "16:9"."""
    if not isinstance(value, str):
        return False

    parts = value.split(":")

    return len(parts) == 2 and all(
        part.isascii() and part.isdigit() and int(part) > 0 for part in parts
    )


def as_number(value):
    """A number option as a JSON number; decimals become floats."""
    return float(value) if isinstance(value, Decimal) else value


def check_number(owner: str, name: str, value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise TypeError(f"{owner} {name} must be a number; got {value!r}.")


def check_bool(owner: str, name: str, value):
    if not isinstance(value, bool):
        raise TypeError(f"{owner} {name} must be True or False; got {value!r}.")


def check_counter(owner: str, show_count, recommended_length):
    """
    The character counter's options: show_count None shows it once the
    text nears its limit, True always, False never; recommended_length
    is a soft limit, such as 60 for an SEO title.
    """
    if show_count is not None:
        check_bool(owner, "show_count", show_count)

    if recommended_length is not None and (
        isinstance(recommended_length, bool)
        or not isinstance(recommended_length, int)
        or recommended_length < 1
    ):
        raise ValueError(
            f"{owner} recommended_length must be a positive int; "
            f"got {recommended_length!r}."
        )


def serialize_date_option(value: DateOption) -> Optional[str]:
    """
    A date option as an ISO date. Callables are evaluated on every
    request, so date.today stays current; datetimes count by their
    local date.
    """
    if callable(value):
        value = value()

    if value is None:
        return None

    if isinstance(value, datetime.datetime):
        value = timezone.localdate(value) if timezone.is_aware(value) else value.date()

    return value.isoformat()


class InputWidget(BaseWidget):
    """
    A single-line input. min_value, max_value and step turn it into a
    number input; prefix and suffix are shown inside the box, around
    the value (a currency or a unit).

    A field with a max_length shows a character counter once the text
    reaches 80% of it; show_count=True shows it always, False never.
    recommended_length is a soft limit the counter warns about.
    """

    def __init__(
        self,
        *,
        placeholder: StrOrPromise | None = None,
        prefix: StrOrPromise | None = None,
        suffix: StrOrPromise | None = None,
        min_value: Union[int, float, Decimal] | None = None,
        max_value: Union[int, float, Decimal] | None = None,
        step: Union[int, float, Decimal] | None = None,
        show_count: bool | None = None,
        recommended_length: int | None = None,
    ):
        check_counter("InputWidget", show_count, recommended_length)

        for name, value in (
            ("min_value", min_value),
            ("max_value", max_value),
            ("step", step),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float, Decimal))
            ):
                raise TypeError(f"InputWidget {name} must be a number; got {value!r}.")

        if step is not None and step <= 0:
            raise ValueError(f"InputWidget step must be positive; got {step!r}.")

        if min_value is not None and max_value is not None and min_value > max_value:
            raise ValueError(
                f"InputWidget min_value {min_value!r} is greater than "
                f"max_value {max_value!r}."
            )

        self.placeholder = placeholder
        self.prefix = prefix
        self.suffix = suffix
        self.min_value = min_value
        self.max_value = max_value
        self.step = step
        self.show_count = show_count
        self.recommended_length = recommended_length

    def get_options(self) -> dict[str, Any]:
        return {
            "placeholder": self.placeholder,
            "prefix": self.prefix,
            "suffix": self.suffix,
            # Decimals (for a DecimalField) as JSON numbers.
            "min_value": as_number(self.min_value),
            "max_value": as_number(self.max_value),
            "step": as_number(self.step),
            "show_count": self.show_count,
            "recommended_length": self.recommended_length,
        }


class TextAreaWidget(BaseWidget):
    """
    A multi-line input that grows with its text; rows sets the height
    it starts at. show_count and recommended_length work as on
    InputWidget.
    """

    def __init__(
        self,
        *,
        rows: int | None = None,
        placeholder: StrOrPromise | None = None,
        show_count: bool | None = None,
        recommended_length: int | None = None,
    ):
        owner = type(self).__name__
        check_counter(owner, show_count, recommended_length)

        if rows is not None and (
            isinstance(rows, bool) or not isinstance(rows, int) or rows < 1
        ):
            raise ValueError(f"{owner} rows must be a positive int; got {rows!r}.")

        self.rows = rows
        self.placeholder = placeholder
        self.show_count = show_count
        self.recommended_length = recommended_length

    def get_options(self) -> dict[str, Any]:
        return {
            "rows": self.rows,
            "placeholder": self.placeholder,
            "show_count": self.show_count,
            "recommended_length": self.recommended_length,
        }


class MarkdownWidget(TextAreaWidget):
    """
    Markdown typed as text, for a TextField that stores Markdown: a
    toolbar for headings, bold, italic, links and lists, and a Preview
    tab that shows it rendered (raw HTML is not). Takes the options of
    TextAreaWidget. Not used by default.
    """


class CodeWidget(BaseWidget):
    """
    A code editor with line numbers, for embed codes and snippets.
    language ("css", "html", "javascript" or "json") turns on syntax
    highlighting; without it the code is plain text. Not used by
    default.
    """

    def __init__(self, *, language: str | None = None):
        if language is not None and language not in CODE_LANGUAGES:
            raise ValueError(
                f"CodeWidget language must be one of {', '.join(CODE_LANGUAGES)}; "
                f"got {language!r}."
            )

        self.language = language

    def get_options(self) -> dict[str, Any]:
        return {"language": self.language}


class IconPickerWidget(BaseWidget):
    """
    A Phosphor icon picked from a searchable grid, for a CharField. The
    value is the icon's class, such as "ph-bold ph-star", as Callout's
    icon option and block icons take it. Not used by default.
    """


class KeyValueWidget(BaseWidget):
    """
    A dict of strings, edited as rows of a key and a value: a JSONField,
    or a PostgreSQL HStoreField (the default there). A key that is
    empty or used twice keeps the form from saving.
    """


class ListWidget(BaseWidget):
    """
    A list edited as rows that can be added, removed and dragged into
    order: a JSONField list of strings, or a PostgreSQL ArrayField
    (the default there), whose rows take numbers or dates when its base
    field does and stop at its size.
    """


class RangeWidget(BaseWidget):
    """
    Two number boxes, from and to, for a PostgreSQL IntegerRangeField,
    BigIntegerRangeField or DecimalRangeField, and two date and time
    pickers for a DateTimeRangeField (the default for them). Either can
    stay empty for an open end. For integer ranges "to" is the last
    number in the range: 1 to 5 is stored as [1, 6); decimal and
    datetime ranges keep their end out of the range.
    """


class RatingWidget(BaseWidget):
    """
    Stars for a small integer, from 1 to max_value. Clicking the
    current star again clears an optional field. Not used by default.
    """

    def __init__(self, *, max_value: int = 5):
        if (
            isinstance(max_value, bool)
            or not isinstance(max_value, int)
            or not 1 < max_value <= 10
        ):
            raise ValueError(
                f"RatingWidget max_value must be an int from 2 to 10; got {max_value!r}."
            )

        self.max_value = max_value

    def get_options(self) -> dict[str, Any]:
        return {"max_value": self.max_value}


class PlaceholderWidget(BaseWidget):
    """Base of the typed inputs: an optional placeholder."""

    def __init__(self, *, placeholder: StrOrPromise | None = None):
        if placeholder is not None and not isinstance(placeholder, str):
            raise TypeError(
                f"{self.__class__.__name__} placeholder must be a string; "
                f"got {placeholder!r}."
            )

        self.placeholder = placeholder

    def get_options(self) -> dict[str, Any]:
        return {"placeholder": self.placeholder}


class EmailWidget(PlaceholderWidget):
    """An email input with a button that writes to the address."""


class URLWidget(PlaceholderWidget):
    """A URL input with a button that opens the link in a new tab."""


class PhoneWidget(PlaceholderWidget):
    """
    A phone number input: the phone keyboard on mobile devices. The
    number is kept as typed.
    """


class EmbedWidget(PlaceholderWidget):
    """
    A URL input for a video, song or post on an oEmbed provider, such
    as YouTube, Vimeo, Spotify or SoundCloud. The admin shows a preview
    (the title and thumbnail) that the server fetches from the
    provider; the value stays the URL as typed. The providers are set
    with the OEMBED_PROVIDERS setting.
    """


# The zoom levels of a web map: 0 shows the world, 19 a street.
MAP_MAX_ZOOM = 19


def check_coordinates(owner: str, name: str, value):
    """A (latitude, longitude) pair, as a list or tuple of two numbers."""
    if (
        isinstance(value, (str, bytes))
        or not isinstance(value, (list, tuple))
        or len(value) != 2
    ):
        raise ValueError(
            f"{owner} {name} must be a (latitude, longitude) pair; got {value!r}."
        )

    lat, lng = value
    check_number(owner, name, lat)
    check_number(owner, name, lng)

    if not -90 <= lat <= 90 or not -180 <= lng <= 180:
        raise ValueError(
            f"{owner} {name} must be a latitude from -90 to 90 and a "
            f"longitude from -180 to 180; got {value!r}."
        )


class MapWidget(BaseWidget):
    """
    A location picked on a map: click or drag the pin, search for an
    address, or type the latitude and longitude. On a JSONField the
    value is {"lat": 52.37, "lng": 4.89}. On a number field holding the
    latitude, lng_field names the number field holding the longitude,
    which the widget fills in too.

    center and zoom are where the map starts while the field is empty:
    the world by default, or your country or city.
    """

    def __init__(
        self, *, lng_field: str | None = None, center=None, zoom: int | None = None
    ):
        if lng_field is not None and (not isinstance(lng_field, str) or not lng_field):
            raise TypeError(
                f"MapWidget lng_field must be a field name; got {lng_field!r}."
            )

        if center is not None:
            check_coordinates("MapWidget", "center", center)

        if zoom is not None and (
            isinstance(zoom, bool)
            or not isinstance(zoom, int)
            or not 0 <= zoom <= MAP_MAX_ZOOM
        ):
            raise ValueError(
                f"MapWidget zoom must be an int from 0 to {MAP_MAX_ZOOM}; "
                f"got {zoom!r}."
            )

        self.lng_field = lng_field
        self.center = center
        self.zoom = zoom

    def companion_fields(self) -> list[str]:
        return [self.lng_field] if self.lng_field else []

    def get_options(self) -> dict[str, Any]:
        return {
            "lng_field": self.lng_field,
            "center": (
                None
                if self.center is None
                else [as_number(self.center[0]), as_number(self.center[1])]
            ),
            "zoom": self.zoom,
        }


class PasswordWidget(PlaceholderWidget):
    """
    A masked input with a button to show the value, for API keys and
    secrets. write_only=True never sends the saved value to the admin:
    the field shows whether a value is set, and editors type a new one
    to replace it.
    """

    def __init__(
        self, *, write_only: bool = False, placeholder: StrOrPromise | None = None
    ):
        check_bool("PasswordWidget", "write_only", write_only)
        super().__init__(placeholder=placeholder)
        self.write_only = write_only

    def get_options(self) -> dict[str, Any]:
        return {**super().get_options(), "write_only": self.write_only}


class SliderWidget(BaseWidget):
    """
    A slider from min_value to max_value in steps of step, with the
    value next to it; suffix is shown after the value (a unit).
    """

    def __init__(
        self,
        *,
        min_value: Union[int, float, Decimal],
        max_value: Union[int, float, Decimal],
        step: Union[int, float, Decimal] = 1,
        suffix: StrOrPromise | None = None,
    ):
        for name, value in (
            ("min_value", min_value),
            ("max_value", max_value),
            ("step", step),
        ):
            check_number("SliderWidget", name, value)

        if step <= 0:
            raise ValueError(f"SliderWidget step must be positive; got {step!r}.")

        if min_value >= max_value:
            raise ValueError(
                f"SliderWidget min_value {min_value!r} must be less than "
                f"max_value {max_value!r}."
            )

        if suffix is not None and not isinstance(suffix, str):
            raise TypeError(f"SliderWidget suffix must be a string; got {suffix!r}.")

        self.min_value = min_value
        self.max_value = max_value
        self.step = step
        self.suffix = suffix

    def get_options(self) -> dict[str, Any]:
        return {
            "min_value": as_number(self.min_value),
            "max_value": as_number(self.max_value),
            "step": as_number(self.step),
            "suffix": self.suffix,
        }


class DurationWidget(BaseWidget):
    """
    Hours, minutes and seconds boxes for a DurationField. show_days
    adds a days box; show_seconds=False leaves out the seconds.
    """

    def __init__(self, *, show_days: bool = False, show_seconds: bool = True):
        check_bool("DurationWidget", "show_days", show_days)
        check_bool("DurationWidget", "show_seconds", show_seconds)
        self.show_days = show_days
        self.show_seconds = show_seconds

    def get_options(self) -> dict[str, Any]:
        return {"show_days": self.show_days, "show_seconds": self.show_seconds}


class FileWidget(BaseWidget):
    """
    A file picker for a FileField or ImageField, with drag and drop. A
    picked file is uploaded right away and attached when the object is
    saved; an ImageField shows a preview.
    """


class SwitchWidget(BaseWidget):
    pass


class ToggleGroupWidget(BaseWidget):
    pass


class CheckboxWidget(BaseWidget):
    pass


class DateLimitsWidget(BaseWidget):
    """
    Base of the date pickers: min_date and max_date limit the days they
    offer; pass a callable such as date.today for a limit that moves
    with time.
    """

    def __init__(
        self, *, min_date: DateOption | None = None, max_date: DateOption | None = None
    ):
        for name, value in (("min_date", min_date), ("max_date", max_date)):
            if value is not None and not (
                callable(value) or isinstance(value, datetime.date)
            ):
                raise TypeError(
                    f"{self.__class__.__name__} {name} must be a date or a "
                    f"callable returning one; got {value!r}."
                )

        if (
            isinstance(min_date, datetime.date)
            and isinstance(max_date, datetime.date)
            and serialize_date_option(min_date) > serialize_date_option(max_date)
        ):
            raise ValueError(
                f"{self.__class__.__name__} min_date {min_date!r} is after "
                f"max_date {max_date!r}."
            )

        self.min_date = min_date
        self.max_date = max_date

    def get_options(self) -> dict[str, Any]:
        return {
            "min_date": serialize_date_option(self.min_date),
            "max_date": serialize_date_option(self.max_date),
        }


class DateWidget(DateLimitsWidget):
    """A date picker."""


class DateTimeWidget(DateLimitsWidget):
    """A date and time picker."""


class MonthWidget(DateLimitsWidget):
    """
    A month and year picker: a grid of months with a year stepper, and
    a grid of years for larger jumps. The default for MonthField; on a
    plain DateField it saves the first day of the picked month.
    min_date and max_date limit the months it offers to those with a
    day in that range.
    """


# The presets a DateRangeWidget offers, by name: each picks a range of
# days relative to today in the editor's browser.
DATE_RANGE_PRESETS = (
    "today",
    "yesterday",
    "tomorrow",
    "this_week",
    "last_week",
    "next_week",
    "this_month",
    "last_month",
    "next_month",
    "last_7_days",
    "last_30_days",
    "next_7_days",
    "next_30_days",
    "this_year",
)

# The presets of a DateRangeWidget that sets none: forms mostly plan
# ahead.
DEFAULT_DATE_RANGE_PRESETS = (
    "today",
    "tomorrow",
    "this_week",
    "next_week",
    "this_month",
    "next_month",
)


class DateRangeWidget(DateLimitsWidget):
    """
    A range of days picked in one popover: presets on the left, two
    months on the right; the first click picks the first day, the
    second the last. Both days are part of the range.

    On a DateField, end_field names the DateField holding the last day:
    the widget sits on the first day's field and fills both. Leave the
    end field out of the form. Without end_field the widget edits one
    range value, {"lower": "2026-12-03", "upper": "2026-12-09"}, such as
    a Postgres DateRangeField; an empty end is an open range.

    presets lists names from DATE_RANGE_PRESETS, in order; unset, the
    DEFAULT_DATE_RANGE_PRESETS; an empty list shows none. min_date and
    max_date limit the days it offers.
    """

    def __init__(
        self,
        *,
        end_field: str | None = None,
        presets: Iterable[str] | None = None,
        min_date: DateOption | None = None,
        max_date: DateOption | None = None,
    ):
        super().__init__(min_date=min_date, max_date=max_date)

        if end_field is not None and (not isinstance(end_field, str) or not end_field):
            raise TypeError(
                f"DateRangeWidget end_field must be a field name; got {end_field!r}."
            )

        if presets is None:
            presets = DEFAULT_DATE_RANGE_PRESETS
        elif isinstance(presets, str):
            raise TypeError(
                "DateRangeWidget presets must be a list of preset names, not a "
                f"string; got {presets!r}."
            )

        presets = list(presets)
        unknown = [name for name in presets if name not in DATE_RANGE_PRESETS]

        if unknown:
            raise ValueError(
                f"DateRangeWidget has unknown presets {unknown!r}; choose from "
                f"{list(DATE_RANGE_PRESETS)!r}."
            )

        self.end_field = end_field
        self.presets = presets

    def companion_fields(self) -> list[str]:
        return [self.end_field] if self.end_field else []

    def get_options(self) -> dict[str, Any]:
        return {
            **super().get_options(),
            "end_field": self.end_field,
            "presets": self.presets,
        }


class TimeWidget(BaseWidget):
    pass


class RichTextWidget(BaseWidget):
    """
    A rich text editor. features limits the editor to the listed
    formatting (see RICH_TEXT_FEATURES); anything else is left out of
    the toolbar and stripped from pasted text. heading_levels limits
    the heading levels offered.

    link_models limits the objects links can point to (model labels,
    such as "blog.article"); unset, every model with a URL (see
    ModelStudio.get_link_url). image_sizes limits the sizes of
    IMAGE_SIZES an image can have, the first being the default; unset,
    every size, and images start at their original size. "original" in
    the list offers the image's own file.
    """

    def __init__(
        self,
        *,
        features: Iterable[str] | None = None,
        heading_levels: Iterable[int] | None = None,
        link_models: Iterable[str] | None = None,
        image_sizes: Iterable[str] | None = None,
    ):
        if features is not None:
            if isinstance(features, str):
                raise TypeError(
                    "RichTextWidget features must be a list of feature names, "
                    f"not a string; got {features!r}."
                )

            features = list(features)
            unknown = [f for f in features if f not in RICH_TEXT_FEATURES]

            if unknown:
                raise ValueError(
                    f"RichTextWidget has unknown features {unknown!r}; choose "
                    f"from {list(RICH_TEXT_FEATURES)!r}."
                )

        if heading_levels is not None:
            heading_levels = sorted(set(heading_levels))

            if not heading_levels or not all(
                isinstance(level, int)
                and not isinstance(level, bool)
                and 1 <= level <= 6
                for level in heading_levels
            ):
                raise ValueError(
                    "RichTextWidget heading_levels must be one or more of 1-6; "
                    f"got {heading_levels!r}."
                )

        for name, value in (("link_models", link_models), ("image_sizes", image_sizes)):
            if value is not None and (
                isinstance(value, str)
                or not all(isinstance(entry, str) for entry in value)
            ):
                raise TypeError(
                    f"RichTextWidget {name} must be a list of names, got {value!r}."
                )

        self.features = features
        self.heading_levels = heading_levels
        self.link_models = (
            [label.lower() for label in link_models]
            if link_models is not None
            else None
        )
        self.image_sizes = list(image_sizes) if image_sizes is not None else None

    def get_options(self) -> dict[str, Any]:
        return {
            "features": self.features,
            "heading_levels": self.heading_levels,
            "link_models": self.link_models,
            "image_sizes": self.image_sizes,
        }


class RadioButtonWidget(BaseWidget):
    pass


class SelectWidget(BaseWidget):
    pass


class MultiSelectWidget(BaseWidget):
    pass


class URLPathWidget(BaseWidget):
    pass


class SlugWidget(BaseWidget):
    pass


class RelationWidget(BaseWidget):
    """
    A picker of related objects. With allow_create (the default) it also
    creates them: when the related model is registered with a studio and
    the user may add to it, the picker ends with "New <model>", which
    opens that studio's create form in a dialog and chooses the object
    saved there. Chosen objects open in the same dialog to edit them.
    allow_create=False turns both off for the field.
    """

    def __init__(self, *, allow_create: bool = True):
        check_bool(type(self).__name__, "allow_create", allow_create)
        self.allow_create = allow_create

    def get_options(self) -> dict[str, Any]:
        # Only the opt-out is sent: creating is the picker's default.
        return {"allow_create": None if self.allow_create else False}


class ForeignKeyWidget(RelationWidget):
    pass


class ManyToManyWidget(RelationWidget):
    pass


class PermissionMatrixWidget(BaseWidget):
    """
    A matrix of models and actions (add, change, view, delete, then the
    model's own permissions) for a many-to-many field to
    auth.Permission. The default for those fields.
    """


class JSONSchemaWidget(BaseWidget):
    pass


class JSONWidget(BaseWidget):
    """
    A JSONField's value in a JSON editor. JSON that does not parse is
    underlined and keeps the form from saving. The default for
    JSONField.
    """


class MediaWidget(BaseWidget):
    pass


class ManyMediaWidget(BaseWidget):
    pass


class CoverImageWidget(BaseWidget):
    """
    A single image shown large, in a 16:9 frame, for a MediaField: with
    upload by drag and drop, the media item's alt text and its focal
    point. Not used by default.

    aspect_ratio ("21:9", "1:1", ...) sets the frame's shape. min_width
    and min_height (pixels) warn editors about an image that is too
    small; they do not reject it.
    """

    def __init__(
        self,
        *,
        aspect_ratio: str | None = None,
        min_width: int | None = None,
        min_height: int | None = None,
    ):
        if aspect_ratio is not None and not is_aspect_ratio(aspect_ratio):
            raise ValueError(
                "CoverImageWidget aspect_ratio must be two positive whole "
                f'numbers like "16:9"; got {aspect_ratio!r}.'
            )

        for name, value in (("min_width", min_width), ("min_height", min_height)):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value < 1
            ):
                raise ValueError(
                    f"CoverImageWidget {name} must be a positive int (pixels); "
                    f"got {value!r}."
                )

        self.aspect_ratio = aspect_ratio
        self.min_width = min_width
        self.min_height = min_height

    def get_options(self) -> dict[str, Any]:
        return {
            "aspect_ratio": self.aspect_ratio,
            "min_width": self.min_width,
            "min_height": self.min_height,
        }


class ColorPickerWidget(BaseWidget):
    """
    A color swatch that opens a color picker. show_input adds a text
    input to type or paste a color; swatches are colors offered below
    the picker, such as a brand palette.
    """

    def __init__(
        self, *, show_input: bool = True, swatches: Iterable[str] | None = None
    ):
        if not isinstance(show_input, bool):
            raise TypeError(
                f"ColorPickerWidget show_input must be True or False; got {show_input!r}."
            )

        if swatches is not None:
            if isinstance(swatches, str):
                raise TypeError(
                    "ColorPickerWidget swatches must be a list of colors, not a "
                    f"string; got {swatches!r}."
                )

            swatches = list(swatches)
            invalid = [swatch for swatch in swatches if parse_color(swatch) is None]

            if invalid:
                raise ValueError(
                    f"ColorPickerWidget swatches {invalid!r} are not hex, rgb() "
                    "or hsl() colors."
                )

        self.show_input = show_input
        self.swatches = swatches

    def get_options(self) -> dict[str, Any]:
        return {"show_input": self.show_input, "swatches": self.swatches}


class TagWidget(BaseWidget):
    """
    Tags as pills, typed freely: Enter, Tab or a comma adds one. With
    suggestions=True, typing suggests the tags already saved in the
    field (the most used first); new tags can still be typed. The
    default for TagField (without suggestions) and for django-taggit's
    TaggableManager (with them).
    """

    def __init__(self, *, suggestions: bool = False):
        check_bool("TagWidget", "suggestions", suggestions)
        self.suggestions = suggestions

    def get_options(self) -> dict[str, Any]:
        return {"suggestions": self.suggestions or None}


class MoneyWidget(BaseWidget):
    """
    A django-money MoneyField's amount with its currency beside it: a
    searchable picker of the field's currency_choices, or the currency
    as a label when the field allows only one. The default for
    MoneyField.
    """


class CountryWidget(BaseWidget):
    """
    A searchable picker of a django-countries CountryField's countries,
    each with its flag; with multiple=True, several countries as pills.
    The default for CountryField.
    """


class BlockWidget(BaseWidget):
    """
    A BlockField's default widget: the block editor (BlockEditorWidget)
    when the field has a text_block, else the list of cards
    (BlockListWidget).
    """


class BlockEditorWidget(BaseWidget):
    """
    A BlockField as one document: text between blocks, "/" to add a
    block, blocks with block fields edited in place. Without a
    text_block, its lists hold blocks only.
    """


class BlockListWidget(BaseWidget):
    """
    A BlockField as a list of cards, each opening to its fields: for a
    list of items without text between them, such as slides.
    """


class CustomWidget(BaseWidget):
    """
    A widget of your own: a React component in a static JavaScript file.
    Subclass it and set component, the name the file registers the
    component under (registerWidget from "@content-studio/admin"), and
    js, the file's path in your static files. The admin loads the file
    the first time a page shows the widget.

    Options from get_options() reach the component as its options prop.
    The value is saved through the model field as usual, so the field's
    validation still applies.
    """

    # The name the script registers the component under, such as
    # "acme.StarMap".
    component: str | None = None
    # The script's path in your static files, such as
    # "blog/studio/star-map.js".
    js: str | None = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        custom_components.check_class(cls)

    def serialize(self) -> dict[str, Any]:
        return custom_components.serialize(self, "CustomWidget")

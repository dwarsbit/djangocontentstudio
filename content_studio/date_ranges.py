"""
Ranges of days kept in two date fields: the edit page's
DateRangeWidget(end_field=...), the DateRangeFormat columns that show
them, and the check that a range does not end before it starts.
"""

import datetime
from typing import Any, Optional

from django.utils.translation import gettext_lazy as _

from . import formats, widgets
from .form import TableColumn


def range_end_fields(studio) -> dict[str, str]:
    """
    The edit page's two-field ranges: the end field of every
    DateRangeWidget(end_field=...), by the name of its start field.
    """
    from .form import Field
    from .utils import as_instance, flatten

    entries = list(getattr(studio, "edit_main", None) or []) + list(
        getattr(studio, "edit_sidebar", None) or []
    )
    flat_fields = flatten(
        [f.get_fields() if hasattr(f, "get_fields") else [f] for f in entries]
    )
    ends = {}

    for field in flat_fields:
        if not isinstance(field, Field) or field.widget is None:
            continue

        widget = as_instance(field.widget)

        if isinstance(widget, widgets.DateRangeWidget) and widget.end_field:
            ends[field.name] = widget.end_field

    return ends


def is_range_format(format) -> bool:
    return format is formats.DateRangeFormat or isinstance(
        format, formats.DateRangeFormat
    )


def column_end_field(studio, column: TableColumn) -> Optional[str]:
    """
    The end field a table column shows its range with: its
    DateRangeFormat's end_field, else, for a column without a format or
    with a DateRangeFormat that names none, the end field of the edit
    page's DateRangeWidget on the column's field.
    """
    format = column.format

    if isinstance(format, formats.DateRangeFormat) and format.end_field:
        return format.end_field

    if format is not None and not is_range_format(format):
        return None

    return range_end_fields(studio).get(column.field)


def serialize_column_format(studio, column: TableColumn) -> Optional[dict[str, Any]]:
    """
    The column's serialized format, a range one where the column shows
    a two-field range: a DateRangeFormat with its end_field filled in.
    """
    end_field = column_end_field(studio, column)

    if end_field is None:
        return column.serialize()["format"]

    format = column.format

    if isinstance(format, formats.DateRangeFormat):
        options = {**format.serialize()["options"], "end_field": end_field}
    else:
        options = formats.DateRangeFormat(end_field=end_field).serialize()["options"]

    return {"name": "DateRangeFormat", "options": options}


def list_row_fields(studio, columns) -> list[str]:
    """The end fields the list rows carry for their range columns."""
    return [
        end_field
        for column in columns
        if (end_field := column_end_field(studio, column)) is not None
    ]


def as_date(value) -> Optional[datetime.date]:
    if isinstance(value, datetime.datetime):
        return value.date()

    return value if isinstance(value, datetime.date) else None


def range_errors(studio, instance, attrs) -> dict[str, list[str]]:
    """
    The edit page's two-field ranges that end before they start, as
    errors on the start field (the one the form shows). A value the
    request does not send is the object's own.
    """
    errors = {}

    for start, end in range_end_fields(studio).items():
        if start not in attrs and end not in attrs:
            continue

        def value(name):
            if name in attrs:
                return as_date(attrs[name])

            return as_date(getattr(instance, name, None)) if instance else None

        first, last = value(start), value(end)

        if first is not None and last is not None and last < first:
            errors[start] = [str(_("The last day can't be before the first day."))]

    return errors

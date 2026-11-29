"""
Django's PostgreSQL fields (django.contrib.postgres): ArrayField,
HStoreField and the range fields.

django.contrib.postgres cannot be imported without psycopg, so it is
imported on first use and every helper answers False (or None) when
it is not available: projects on SQLite or MySQL never need it.

Ranges reach the admin as {"lower": ..., "upper": ...}, None for an
open end. Integer and date ranges are discrete: PostgreSQL stores them
as [lower, upper), and the admin shows the last value that is in the
range, so 1-5 is stored as [1, 6). Decimal and datetime ranges are
continuous and keep their end exclusive.
"""

import datetime
from functools import cache
from typing import Any, Optional

INTEGER = "integer"
DECIMAL = "decimal"
DATE = "date"
DATETIME = "datetime"

DISCRETE_KINDS = (INTEGER, DATE)


@cache
def _fields():
    try:
        from django.contrib.postgres import fields
    except ImportError:
        return None

    return fields


def is_array_field(field) -> bool:
    fields = _fields()
    return fields is not None and isinstance(field, fields.ArrayField)


def is_hstore_field(field) -> bool:
    fields = _fields()
    return fields is not None and isinstance(field, fields.HStoreField)


def is_range_field(field) -> bool:
    return range_kind(field) is not None


def range_kind(field) -> Optional[str]:
    """The kind of values a range field holds, or None for other fields."""
    fields = _fields()

    if fields is None or not isinstance(field, fields.RangeField):
        return None

    if isinstance(field, (fields.IntegerRangeField, fields.BigIntegerRangeField)):
        return INTEGER

    if isinstance(field, fields.DecimalRangeField):
        return DECIMAL

    if isinstance(field, fields.DateRangeField):
        return DATE

    if isinstance(field, fields.DateTimeRangeField):
        return DATETIME

    return None


def _step(kind: str) -> Any:
    return datetime.timedelta(days=1) if kind == DATE else 1


def range_to_bounds(field, value) -> Optional[tuple[Any, Any]]:
    """
    A stored range as (lower, upper), the upper bound inclusive for
    integer and date ranges. None for no value or an empty range.
    """
    if value is None or getattr(value, "isempty", False):
        return None

    kind = range_kind(field)
    lower, upper = value.lower, value.upper

    if kind in DISCRETE_KINDS:
        step = _step(kind)

        if lower is not None and not value.lower_inc:
            lower = lower + step

        if upper is not None and not value.upper_inc:
            upper = upper - step

    return lower, upper


def bounds_to_range(field, lower, upper):
    """The range to store for (lower, upper) as the admin sends them."""
    kind = range_kind(field)

    if kind in DISCRETE_KINDS:
        if upper is not None:
            upper = upper + _step(kind)

        return field.range_type(lower, upper, "[)")

    return field.range_type(lower, upper, getattr(field, "default_bounds", "[)"))


def range_to_dict(field, value) -> Optional[dict[str, Any]]:
    """A stored range as {"lower", "upper"}, as imports read it back."""
    bounds = range_to_bounds(field, value)

    if bounds is None:
        return None

    lower, upper = bounds
    return {"lower": lower, "upper": upper}


def range_text(field, value) -> Optional[str]:
    """A stored range as text: "1–5", "≥ 3" or "≤ 9"."""
    bounds = range_to_bounds(field, value)

    if bounds is None:
        return None

    lower, upper = (None if bound is None else _bound_text(bound) for bound in bounds)

    if lower is None and upper is None:
        return "–"

    if upper is None:
        return f"≥ {lower}"

    if lower is None:
        # A continuous range's end is not in it.
        sign = "≤" if range_kind(field) in DISCRETE_KINDS else "<"
        return f"{sign} {upper}"

    return f"{lower}–{upper}"


def _bound_text(bound) -> str:
    if isinstance(bound, (datetime.date, datetime.datetime)):
        return bound.isoformat()

    return str(bound)

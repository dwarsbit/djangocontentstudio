"""
Tests for MonthField, MonthWidget, MonthFormat and the highlight_past
and highlight_future options of the date formats.
"""

import datetime

import pytest
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import translation
from django.utils.translation import gettext_lazy

from content_studio import formats, widgets
from content_studio.admin import admin_site
from content_studio.fields import MonthField
from content_studio.filters import get_filter_control, serialize_list_filters
from content_studio.serializers import ModelSerializer
from tests.testapp.models import Licence


def options(fmt):
    return fmt.serialize()["options"]


@pytest.mark.parametrize(
    "value, expected",
    [
        ("2026-03", datetime.date(2026, 3, 1)),
        ("2026-3", datetime.date(2026, 3, 1)),
        ("2026-03-17", datetime.date(2026, 3, 1)),
        (datetime.date(2026, 3, 17), datetime.date(2026, 3, 1)),
        (datetime.datetime(2026, 3, 17, 12, 30), datetime.date(2026, 3, 1)),
        (None, None),
    ],
)
def test_month_field_reads_a_month(value, expected):
    assert MonthField().to_python(value) == expected


@pytest.mark.parametrize("value", ["2026-13", "March 2026", "2026-02-30"])
def test_month_field_rejects_what_is_not_a_month(value):
    with pytest.raises(ValidationError):
        MonthField().to_python(value)


@pytest.mark.django_db
def test_month_field_saves_the_first_day_of_the_month():
    licence = Licence.objects.create(name="Fonts", expires=datetime.date(2028, 11, 17))

    assert licence.expires == datetime.date(2028, 11, 1)
    licence.refresh_from_db()
    assert licence.expires == datetime.date(2028, 11, 1)
    assert Licence.objects.filter(expires__year=2028, expires__month=11).exists()


@pytest.mark.django_db
def test_month_field_keeps_empty_values():
    licence = Licence.objects.create(name="Icons", expires=None)

    licence.refresh_from_db()
    assert licence.expires is None


def test_month_field_is_a_date_field_with_its_own_widget_and_format():
    field = Licence._meta.get_field("expires")

    assert isinstance(field, models.DateField)
    assert admin_site.default_widget_mapping[MonthField] is widgets.MonthWidget
    assert admin_site.default_format_mapping[MonthField] is formats.MonthFormat
    assert ModelSerializer(Licence).get_field(field)["type"] == "MonthField"

    # A plain DateField keeps its date picker.
    plain = Licence._meta.get_field("starts")
    assert admin_site.default_widget_mapping[type(plain)] is widgets.DateWidget


def test_month_field_deconstructs_like_a_date_field():
    name, path, args, kwargs = MonthField(null=True, blank=True).deconstruct()

    assert path == "content_studio.fields.MonthField"
    assert kwargs == {"null": True, "blank": True}


def test_month_widget_takes_date_limits():
    widget = widgets.MonthWidget(
        min_date=datetime.date(2026, 1, 1), max_date=datetime.date.today
    )

    assert widget.serialize()["options"] == {
        "min_date": "2026-01-01",
        "max_date": datetime.date.today().isoformat(),
    }

    with pytest.raises(ValueError):
        widgets.MonthWidget(
            min_date=datetime.date(2027, 1, 1), max_date=datetime.date(2026, 1, 1)
        )


EXPIRED = formats.Highlight("red", "Expired")
SCHEDULED = formats.Highlight("blue", "Scheduled")


def test_month_format_options():
    assert options(formats.MonthFormat()) == {}
    assert options(formats.MonthFormat(style="numeric")) == {"style": "numeric"}
    assert options(formats.MonthFormat(highlight_past=EXPIRED)) == {
        "highlight_past": {"color": "red", "label": "Expired"}
    }


@pytest.mark.parametrize(
    "make",
    [
        lambda: formats.MonthFormat(style="medium"),
        lambda: formats.MonthFormat(highlight_past=True),
        lambda: formats.MonthFormat(highlight_future="blue"),
        lambda: formats.DateFormat(highlight_past=True),
        lambda: formats.DateFormat(highlight_future={"color": "blue"}),
        lambda: formats.DateTimeFormat(highlight_past="no"),
        lambda: formats.DateTimeFormat(highlight_future=True),
        lambda: formats.Highlight("orange"),
        lambda: formats.Highlight("destructive", "Expired"),
        lambda: formats.Highlight("red", 3),
    ],
)
def test_month_and_date_formats_reject_invalid_options(make):
    with pytest.raises((TypeError, ValueError)):
        make()


def test_date_formats_highlight_the_past_and_the_future():
    assert options(formats.DateFormat(highlight_past=formats.Highlight("gray"))) == {
        "style": "medium",
        "highlight_past": {"color": "gray"},
    }
    assert options(
        formats.DateTimeFormat(highlight_past=EXPIRED, highlight_future=SCHEDULED)
    ) == {
        "relative": True,
        "style": "medium",
        "highlight_past": {"color": "red", "label": "Expired"},
        "highlight_future": {"color": "blue", "label": "Scheduled"},
    }
    assert options(formats.MonthFormat(highlight_future=SCHEDULED)) == {
        "highlight_future": {"color": "blue", "label": "Scheduled"}
    }


def test_a_highlight_label_is_translated_per_request():
    fmt = formats.DateFormat(
        highlight_past=formats.Highlight("green", gettext_lazy("Published"))
    )

    with translation.override("en"):
        assert options(fmt)["highlight_past"] == {
            "color": "green",
            "label": "Published",
        }


class StubStudio:
    def __init__(self, model, list_filter):
        self.model = model
        self.list_filter = list(list_filter)
        self.exclude = None


def test_a_month_field_filters_on_a_range_of_months():
    assert get_filter_control(Licence._meta.get_field("expires")) == "month"
    assert get_filter_control(Licence._meta.get_field("starts")) == "date"

    controls = {
        entry["name"]: entry["control"]
        for entry in serialize_list_filters(
            StubStudio(Licence, ["expires", "starts"]), None
        )
    }

    assert controls == {"expires": "month", "starts": "date"}


def test_a_date_field_with_month_widget_filters_on_months(monkeypatch):
    field = Licence._meta.get_field("starts")
    monkeypatch.setattr(field, "widget_class", widgets.MonthWidget, raising=False)

    assert get_filter_control(field) == "month"

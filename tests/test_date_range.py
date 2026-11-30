"""
Tests for date ranges: DateRangeWidget, DateRangeFormat and
DateRangeFilter, saving both fields of a two-field range, the list rows
and columns of a range, and the checks (E070).
"""

import datetime
from unittest import mock

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from content_studio import filters, formats, widgets
from content_studio.admin import (
    AdminSerializer,
    admin_site,
    get_form_field_names,
    get_readonly_field_names,
)
from content_studio.checks import check_content_studio
from content_studio.filters import serialize_list_filters
from content_studio.form import Field, TableColumn
from content_studio.table_edit import cell_field_error
from content_studio.token_backends.jwt import create_access_token
from tests.testapp.admin import EventAdmin, FestivalAdmin
from tests.testapp.models import Festival

FESTIVALS = "/api/content/testapp.festival"
DAY = datetime.date


def options(component):
    return component.serialize()["options"]


def errors_with(check_id):
    return [m for m in check_content_studio() if m.id == check_id]


@pytest.fixture
def user(db):
    return User.objects.create_superuser(username="admin", password="x")


@pytest.fixture
def client(user):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")
    return api


@pytest.fixture
def studio():
    return admin_site._registry[Festival]


@pytest.fixture
def request_(user, rf):
    request = rf.get("/")
    request.user = user
    return request


# Widget and format options


def test_date_range_widget_options():
    assert options(widgets.DateRangeWidget(end_field="ends_on")) == {
        "end_field": "ends_on",
        "presets": list(widgets.DEFAULT_DATE_RANGE_PRESETS),
    }
    assert options(
        widgets.DateRangeWidget(
            presets=["last_7_days", "this_year"], min_date=DAY(2026, 1, 1)
        )
    ) == {"min_date": "2026-01-01", "presets": ["last_7_days", "this_year"]}
    assert options(widgets.DateRangeWidget(presets=[]))["presets"] == []


@pytest.mark.parametrize(
    "kwargs, error",
    [
        ({"end_field": ""}, TypeError),
        ({"end_field": 3}, TypeError),
        ({"presets": "today"}, TypeError),
        ({"presets": ["today", "someday"]}, ValueError),
        ({"min_date": DAY(2027, 1, 1), "max_date": DAY(2026, 1, 1)}, ValueError),
    ],
)
def test_date_range_widget_rejects_invalid_options(kwargs, error):
    with pytest.raises(error):
        widgets.DateRangeWidget(**kwargs)


def test_date_range_widget_fills_its_end_field():
    assert widgets.DateRangeWidget(end_field="ends_on").companion_fields() == [
        "ends_on"
    ]
    assert widgets.DateRangeWidget().companion_fields() == []
    assert widgets.MapWidget(lng_field="longitude").companion_fields() == ["longitude"]


def test_date_range_format_options():
    assert options(formats.DateRangeFormat()) == {"style": "medium"}
    assert options(
        formats.DateRangeFormat(end_field="ends_on", style="short", show_length=True)
    ) == {"end_field": "ends_on", "style": "short", "show_length": True}


def test_date_range_format_highlights():
    highlights = {
        "highlight_past": formats.Highlight("gray", "Over"),
        "highlight_future": formats.Highlight("blue"),
        "highlight_current": formats.Highlight("green", "Now"),
    }

    assert options(formats.DateRangeFormat(**highlights)) == {
        "style": "medium",
        "highlight_past": {"color": "gray", "label": "Over"},
        "highlight_future": {"color": "blue"},
        "highlight_current": {"color": "green", "label": "Now"},
    }


@pytest.mark.parametrize(
    "kwargs",
    [
        {"style": "numeric"},
        {"show_length": "yes"},
        {"end_field": ""},
        {"highlight_past": True},
        {"highlight_current": "green"},
    ],
)
def test_date_range_format_rejects_invalid_options(kwargs):
    with pytest.raises((TypeError, ValueError)):
        formats.DateRangeFormat(**kwargs)


# The edit page writes both fields


def test_the_end_field_is_written_with_the_start_field(studio, request_):
    names = get_form_field_names(studio, request_)

    assert {"name", "starts_on", "ends_on"} <= names


def test_a_read_only_start_field_keeps_its_end_field_read_only(studio, request_):
    with mock.patch.object(
        FestivalAdmin,
        "edit_main",
        [
            Field(
                "starts_on",
                readonly=True,
                widget=widgets.DateRangeWidget(end_field="ends_on"),
            )
        ],
    ):
        assert {"starts_on", "ends_on"} <= get_readonly_field_names(studio, request_)


@pytest.mark.django_db
def test_saving_a_range_writes_both_days(client):
    response = client.post(
        FESTIVALS,
        {"name": "Winter market", "starts_on": "2026-11-28", "ends_on": "2026-12-02"},
        format="json",
    )

    assert response.status_code == 201, response.data
    festival = Festival.objects.get()
    assert (festival.starts_on, festival.ends_on) == (
        DAY(2026, 11, 28),
        DAY(2026, 12, 2),
    )


@pytest.mark.django_db
def test_a_range_cannot_end_before_it_starts(client):
    response = client.post(
        FESTIVALS,
        {"name": "Backwards", "starts_on": "2026-12-09", "ends_on": "2026-12-03"},
        format="json",
    )

    assert response.status_code == 400
    assert "starts_on" in response.data
    assert not Festival.objects.exists()


@pytest.mark.django_db
def test_changing_one_end_is_checked_against_the_stored_other(client):
    festival = Festival.objects.create(
        name="Meetup", starts_on=DAY(2026, 12, 3), ends_on=DAY(2026, 12, 9)
    )

    response = client.patch(
        f"{FESTIVALS}/{festival.pk}", {"starts_on": "2026-12-10"}, format="json"
    )

    assert response.status_code == 400
    assert "starts_on" in response.data


@pytest.mark.django_db
def test_an_open_end_and_a_single_day_are_ranges(client):
    for name, ends_on in (("Residency", None), ("Talk", "2026-12-03")):
        response = client.post(
            FESTIVALS,
            {"name": name, "starts_on": "2026-12-03", "ends_on": ends_on},
            format="json",
        )
        assert response.status_code == 201, response.data


# The table column


def test_a_column_on_a_range_widget_field_shows_the_range():
    columns = AdminSerializer(FestivalAdmin).get_table_display()
    by_name = {column["name"]: column for column in columns}

    assert by_name["starts_on"]["format"] == {
        "name": "DateRangeFormat",
        "options": {"end_field": "ends_on", "style": "medium"},
    }
    assert by_name["name"]["format"] is None


def test_a_range_format_without_end_field_takes_the_widgets():
    with mock.patch.object(
        FestivalAdmin,
        "table_display",
        [
            "name",
            TableColumn("starts_on", format=formats.DateRangeFormat(show_length=True)),
        ],
    ):
        column = AdminSerializer(FestivalAdmin).get_table_display()[1]

    assert column["format"]["options"] == {
        "end_field": "ends_on",
        "style": "medium",
        "show_length": True,
    }


def test_another_format_keeps_the_column_a_date():
    with mock.patch.object(
        FestivalAdmin,
        "table_display",
        ["name", TableColumn("starts_on", format=formats.DateFormat)],
    ):
        column = AdminSerializer(FestivalAdmin).get_table_display()[1]

    assert column["format"]["name"] == "DateFormat"


@pytest.mark.django_db
def test_list_rows_carry_the_end_day(client):
    Festival.objects.create(
        name="Meetup", starts_on=DAY(2026, 12, 3), ends_on=DAY(2026, 12, 9)
    )

    row = client.get(FESTIVALS).data["results"][0]

    assert row["starts_on"] == "2026-12-03"
    assert row["ends_on"] == "2026-12-09"


def test_a_range_column_is_not_edited_in_place(studio):
    assert "date range" in cell_field_error(studio, "starts_on")
    assert cell_field_error(studio, "name") is None


# The filter


def test_the_range_filter_is_a_date_control(studio):
    (entry,) = serialize_list_filters(studio, None)

    assert entry["name"] == "starts_on_range"
    assert entry["label"] == "Dates"
    assert entry["control"] == "date"
    assert entry["field"]["type"] == "DateField"


@pytest.fixture
def festivals(db):
    for name, starts_on, ends_on in (
        ("October", DAY(2026, 10, 12), DAY(2026, 10, 14)),
        ("Across", DAY(2026, 11, 28), DAY(2026, 12, 2)),
        ("December", DAY(2026, 12, 3), DAY(2026, 12, 9)),
        ("Open", DAY(2026, 9, 1), None),
        ("Undated", None, None),
    ):
        Festival.objects.create(name=name, starts_on=starts_on, ends_on=ends_on)


def listed(client, **params):
    response = client.get(FESTIVALS, params)
    assert response.status_code == 200, response.data
    return sorted(row["name"] for row in response.data["results"])


def test_the_filter_keeps_ranges_that_overlap_the_days(client, festivals):
    december = {
        "starts_on_range__gte": "2026-12-01",
        "starts_on_range__lte": "2026-12-31",
    }

    assert listed(client, **december) == ["Across", "December", "Open"]
    assert listed(client, starts_on_range__lte="2026-10-31") == ["October", "Open"]
    assert listed(client, starts_on_range__gte="2026-12-05") == ["December", "Open"]
    assert len(listed(client)) == 5


@pytest.mark.parametrize(
    "params",
    [{"starts_on_range__gte": "December"}, {"~starts_on_range__gte": "2026-12-01"}],
)
def test_the_filter_refuses_bad_values(client, festivals, params):
    assert client.get(FESTIVALS, params).status_code == 400


def test_the_range_filter_needs_two_field_names():
    with pytest.raises(TypeError):
        filters.DateRangeFilter("starts_on", "")


# Checks


def test_the_test_studio_passes_the_checks():
    assert [e for e in errors_with("content_studio.E070") if "Festival" in e.msg] == []


@pytest.mark.parametrize(
    "edit_main, message",
    [
        ([Field("day", widget=widgets.DateRangeWidget)], "needs end_field"),
        (
            [Field("day", widget=widgets.DateRangeWidget(end_field="day"))],
            "not another DateField",
        ),
        (
            [Field("day", widget=widgets.DateRangeWidget(end_field="starts_at"))],
            "not another DateField",
        ),
        (
            [Field("starts_at", widget=widgets.DateRangeWidget(end_field="day"))],
            "is not a DateField",
        ),
    ],
)
def test_misconfigured_range_widgets_are_reported(edit_main, message):
    with mock.patch.object(EventAdmin, "edit_main", edit_main):
        errors = errors_with("content_studio.E070")

    assert len(errors) == 1
    assert message in errors[0].msg


def test_a_range_column_without_an_end_is_reported():
    with mock.patch.object(
        EventAdmin,
        "table_display",
        ["title", TableColumn("day", format=formats.DateRangeFormat)],
    ):
        errors = errors_with("content_studio.E070")

    assert len(errors) == 1
    assert "needs end_field" in errors[0].msg


@pytest.mark.parametrize(
    "entry, message",
    [
        (filters.DateRangeFilter("day", "starts_at"), "'starts_at', which is not"),
        (filters.DateRangeFilter("day", "day"), "two different fields"),
        (
            filters.DateRangeFilter("day", "day", parameter_name="status"),
            "already uses",
        ),
    ],
)
def test_misconfigured_range_filters_are_reported(entry, message):
    with mock.patch.object(EventAdmin, "list_filter", ["status", entry]):
        errors = errors_with("content_studio.E070")

    assert any(message in error.msg for error in errors)
    assert errors_with("content_studio.W005") == []

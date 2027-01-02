"""
Tests for the default widgets and formats of the PostgreSQL fields
(ArrayField, HStoreField and the range fields), their model info, the
range serializer field and their export and import. The database tests
only run on PostgreSQL (TEST_POSTGRES_HOST=localhost pytest).
"""

import datetime
import json
from decimal import Decimal

import pytest
from django.contrib.postgres import fields as pg
from django.db import connection, models
from django.db.backends.postgresql.psycopg_any import (
    DateRange,
    DateTimeTZRange,
    NumericRange,
)
from django.test.utils import isolate_apps
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from content_studio import formats, postgres, widgets
from content_studio.admin import ModelStudio, admin_site
from content_studio.export import get_field_value, to_cell
from content_studio.importing import ValueReader, get_raw_value, to_raw_cell
from content_studio.serializers import (
    ContentSerializer,
    ModelSerializer,
    RangeSerializerField,
)

with isolate_apps("tests.testapp"):

    class PgShowcase(models.Model):
        """
        PostgreSQL fields. Not managed and kept out of the app registry:
        SQLite cannot make the table, the tests make it on PostgreSQL.
        """

        name = models.CharField(max_length=50)
        tags = pg.ArrayField(models.CharField(max_length=20), blank=True, default=list)
        scores = pg.ArrayField(models.IntegerField(), size=3, blank=True, default=list)
        days = pg.ArrayField(
            models.CharField(
                max_length=3, choices=[("mon", "Monday"), ("tue", "Tuesday")]
            ),
            blank=True,
            default=list,
        )
        grid = pg.ArrayField(
            pg.ArrayField(models.IntegerField()), blank=True, default=list
        )
        attributes = pg.HStoreField(blank=True, null=True)
        ages = pg.IntegerRangeField(blank=True, null=True)
        seats = pg.BigIntegerRangeField(blank=True, null=True)
        prices = pg.DecimalRangeField(blank=True, null=True)
        season = pg.DateRangeField(blank=True, null=True)
        opening = pg.DateTimeRangeField(blank=True, null=True)

        class Meta:
            app_label = "testapp"
            managed = False

        def __str__(self):
            return self.name


postgresql = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="Needs PostgreSQL."
)


def field(name):
    return PgShowcase._meta.get_field(name)


class PgShowcaseSerializer(ContentSerializer):
    class Meta:
        model = PgShowcase
        fields = "__all__"


def range_field(name, **kwargs):
    serializer_field = RangeSerializerField(model_field=field(name), **kwargs)
    serializer_field.bind(field_name=name, parent=PgShowcaseSerializer())
    return serializer_field


def info(name):
    return ModelSerializer(PgShowcase).get_field(field(name))


# Mapping


@pytest.mark.parametrize(
    "name, widget, format",
    [
        ("tags", widgets.ListWidget, formats.TagFormat),
        ("attributes", widgets.KeyValueWidget, formats.KeyValueFormat),
        ("ages", widgets.RangeWidget, formats.RangeFormat),
        ("seats", widgets.RangeWidget, formats.RangeFormat),
        ("prices", widgets.RangeWidget, formats.RangeFormat),
    ],
)
def test_postgres_fields_have_a_default_widget_and_format(name, widget, format):
    type_name = field(name).__class__.__name__

    assert admin_site.default_widget_mapping[type_name] is widget
    assert admin_site.default_format_mapping[type_name] is format


def test_date_ranges_have_a_picker():
    mapping = admin_site.default_widget_mapping
    format_mapping = admin_site.default_format_mapping

    assert mapping["DateRangeField"] is widgets.DateRangeWidget
    assert format_mapping["DateRangeField"] is formats.DateRangeFormat
    assert mapping["DateTimeRangeField"] is widgets.RangeWidget
    assert format_mapping["DateTimeRangeField"] is formats.RangeFormat


def test_helpers_tell_the_postgres_fields_apart():
    assert postgres.is_array_field(field("tags"))
    assert postgres.is_hstore_field(field("attributes"))
    assert not postgres.is_array_field(field("name"))
    assert [postgres.range_kind(field(name)) for name in ("ages", "seats")] == [
        "integer",
        "integer",
    ]
    assert postgres.range_kind(field("prices")) == "decimal"
    assert postgres.range_kind(field("season")) == "date"
    assert postgres.range_kind(field("opening")) == "datetime"
    assert postgres.range_kind(field("name")) is None


# Model info


def test_array_field_info_has_its_base_field_and_size():
    assert info("tags")["base_field"] == {"type": "CharField", "max_length": 20}
    assert "size" not in info("tags")
    assert info("scores")["base_field"] == {"type": "IntegerField"}
    assert info("scores")["size"] == 3
    assert info("grid")["base_field"] == {"type": "ArrayField"}


def test_array_of_choices_is_a_multi_select():
    data = info("days")

    assert data["choices"] == [("mon", "Monday"), ("tue", "Tuesday")]
    assert data["widget_class"] == "MultiSelectWidget"
    assert "choices" not in info("tags")
    assert "widget_class" not in info("tags")


def test_range_field_info_has_its_kind():
    assert info("ages")["range_kind"] == "integer"
    assert info("prices")["range_kind"] == "decimal"
    assert info("ages")["required"] is False


# Range serializer field


def test_the_serializer_uses_the_range_field_for_ranges():
    fields = PgShowcaseSerializer().get_fields()

    for name in ("ages", "seats", "prices", "season", "opening"):
        assert isinstance(fields[name], RangeSerializerField), name

    assert fields["ages"].allow_null is True
    assert fields["ages"].required is False


@pytest.mark.parametrize(
    "value, expected",
    [
        (NumericRange(1, 6, "[)"), {"lower": 1, "upper": 5}),
        (NumericRange(1, 5, "[]"), {"lower": 1, "upper": 5}),
        (NumericRange(0, 5, "(]"), {"lower": 1, "upper": 5}),
        (NumericRange(18, None, "[)"), {"lower": 18, "upper": None}),
        (NumericRange(None, 10, "[)"), {"lower": None, "upper": 9}),
        (NumericRange(empty=True), None),
        (None, None),
    ],
)
def test_integer_ranges_are_shown_with_an_inclusive_end(value, expected):
    assert range_field("ages").to_representation(value) == expected


def test_integer_ranges_are_stored_half_open():
    stored = range_field("ages").to_internal_value({"lower": 1, "upper": 5})

    assert stored == NumericRange(1, 6, "[)")
    assert range_field("ages").to_internal_value({"lower": "18", "upper": ""}) == (
        NumericRange(18, None, "[)")
    )
    assert range_field("ages").to_internal_value({"lower": 3, "upper": 3}) == (
        NumericRange(3, 4, "[)")
    )


def test_decimal_ranges_keep_an_exclusive_end():
    serializer_field = range_field("prices")
    stored = serializer_field.to_internal_value({"lower": "1.50", "upper": "10"})

    assert stored == NumericRange(Decimal("1.50"), Decimal("10"), "[)")
    assert serializer_field.to_representation(stored) == {
        "lower": "1.50",
        "upper": "10",
    }

    with pytest.raises(ValidationError):
        serializer_field.to_internal_value({"lower": "2", "upper": "2"})


def test_date_ranges_are_shown_with_an_inclusive_end():
    serializer_field = range_field("season")
    value = DateRange(datetime.date(2026, 1, 3), datetime.date(2026, 1, 10), "[)")

    assert serializer_field.to_representation(value) == {
        "lower": "2026-01-03",
        "upper": "2026-01-09",
    }
    assert serializer_field.to_internal_value(
        {"lower": "2026-01-03", "upper": "2026-01-09"}
    ) == DateRange(datetime.date(2026, 1, 3), datetime.date(2026, 1, 10), "[)")


def test_datetime_ranges_keep_an_exclusive_end():
    serializer_field = range_field("opening")
    start = timezone.make_aware(datetime.datetime(2026, 1, 3, 9))
    end = timezone.make_aware(datetime.datetime(2026, 1, 3, 17))
    stored = serializer_field.to_internal_value(
        {"lower": start.isoformat(), "upper": end.isoformat()}
    )

    assert stored == DateTimeTZRange(start, end, "[)")


@pytest.mark.parametrize(
    "data",
    [
        {"lower": 5, "upper": 1},
        {"lower": "one", "upper": 5},
        [1, 5],
        "not json",
        {"lower": 2.5, "upper": 5},
    ],
)
def test_invalid_ranges_are_refused(data):
    with pytest.raises(ValidationError):
        range_field("ages").to_internal_value(data)


def test_a_range_without_ends_is_no_value():
    assert (
        range_field("ages", allow_null=True).to_internal_value(
            {"lower": None, "upper": ""}
        )
        is None
    )

    with pytest.raises(ValidationError):
        range_field("ages", allow_null=False).to_internal_value(
            {"lower": None, "upper": None}
        )


def test_a_range_can_come_as_json():
    assert range_field("ages").to_internal_value('{"lower": 1, "upper": 5}') == (
        NumericRange(1, 6, "[)")
    )


# Export and import


def test_export_shows_ranges_as_text():
    showcase = PgShowcase(
        name="Hall",
        ages=NumericRange(18, None, "[)"),
        seats=NumericRange(1, 101, "[)"),
        prices=NumericRange(None, Decimal("10"), "[)"),
        season=DateRange(datetime.date(2026, 1, 3), datetime.date(2026, 1, 10)),
        days=["mon", "tue"],
    )

    assert get_field_value(showcase, field("ages")) == "≥ 18"
    assert get_field_value(showcase, field("seats")) == "1–100"
    assert get_field_value(showcase, field("prices")) == "< 10"
    assert get_field_value(showcase, field("season")) == "2026-01-03–2026-01-09"
    assert to_cell(get_field_value(showcase, field("days"))) == "Monday, Tuesday"


def test_raw_export_writes_arrays_as_lists_and_the_rest_as_json():
    showcase = PgShowcase(
        tags=["a", "b"],
        attributes={"color": "red"},
        ages=NumericRange(1, 6, "[)"),
        grid=[[1, 2], [3]],
    )

    def cell(name):
        return to_raw_cell(field(name), get_raw_value(field(name), showcase, {}))

    assert cell("tags") == "a, b"
    assert json.loads(cell("attributes")) == {"color": "red"}
    assert json.loads(cell("ages")) == {"lower": 1, "upper": 5}
    assert json.loads(cell("grid")) == [[1, 2], [3]]


def test_import_reads_arrays_hstore_and_ranges():
    reader = ValueReader(ModelStudio(PgShowcase, admin_site), None, "csv")

    assert reader.read(field("tags"), "a, b") == ["a", "b"]
    assert reader.read(field("tags"), "") == []
    assert reader.read(field("scores"), "1, 2") == ["1", "2"]
    assert reader.read(field("days"), "Monday, tue") == ["mon", "tue"]
    assert reader.read(field("attributes"), '{"color": "red"}') == {"color": "red"}
    assert reader.read(field("ages"), '{"lower": 1, "upper": 5}') == {
        "lower": 1,
        "upper": 5,
    }
    assert reader.read(field("ages"), "") is None


# On PostgreSQL


@pytest.fixture
def pg_showcase_table(db):
    from django.contrib.postgres.signals import (
        get_hstore_oids,
        register_type_handlers,
    )

    with connection.cursor() as cursor:
        cursor.execute("CREATE EXTENSION IF NOT EXISTS hstore")

    # The connection looked for hstore when it opened, before the
    # extension existed: look again, as a new connection would.
    get_hstore_oids.cache_clear()
    register_type_handlers(connection)

    with connection.schema_editor() as editor:
        editor.create_model(PgShowcase)

    yield

    with connection.schema_editor() as editor:
        editor.delete_model(PgShowcase)


@postgresql
def test_postgres_fields_round_trip_through_the_serializer(pg_showcase_table):
    serializer = PgShowcaseSerializer(
        data={
            "name": "Hall",
            "tags": ["a", "b"],
            "scores": [1, 2, 3],
            "days": ["mon"],
            "attributes": {"color": "red", "size": ""},
            "ages": {"lower": 18, "upper": None},
            "seats": {"lower": 1, "upper": 100},
            "prices": {"lower": "1.50", "upper": "10.00"},
            "season": {"lower": "2026-01-03", "upper": "2026-01-09"},
            "opening": None,
        }
    )
    assert serializer.is_valid(), serializer.errors
    showcase = serializer.save()
    showcase.refresh_from_db()

    assert showcase.seats == NumericRange(1, 101, "[)")
    assert PgShowcase.objects.filter(seats__contains=100).exists()
    assert not PgShowcase.objects.filter(seats__contains=101).exists()
    assert PgShowcase.objects.filter(
        season__contains=datetime.date(2026, 1, 9)
    ).exists()

    data = PgShowcaseSerializer(showcase).data
    assert data["tags"] == ["a", "b"]
    assert data["scores"] == [1, 2, 3]
    assert data["attributes"] == {"color": "red", "size": ""}
    assert data["ages"] == {"lower": 18, "upper": None}
    assert data["seats"] == {"lower": 1, "upper": 100}
    assert data["prices"] == {"lower": "1.50", "upper": "10.00"}
    assert data["season"] == {"lower": "2026-01-03", "upper": "2026-01-09"}
    assert data["opening"] is None

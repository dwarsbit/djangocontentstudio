"""
Tests for third-party fields: django-money's MoneyField, django-countries'
CountryField and django-taggit's TaggableManager (default widgets and
formats, serializing and saving, filters, search, exports and imports),
and tag suggestions for them and for TagField.
"""

from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from djmoney.money import Money
from rest_framework.test import APIClient

from content_studio import formats, widgets
from content_studio.admin import admin_site
from content_studio.export import get_field_value
from content_studio.filters import get_filter_control, serialize_list_filters
from content_studio.importing import ValueReader, get_raw_value
from content_studio.serializers import ModelSerializer
from content_studio.snapshots import get_tracked_field_names
from content_studio.tags import get_tag_suggestions
from content_studio.token_backends.jwt import create_access_token
from content_studio.views import get_widgets
from tests.testapp.models import Article, Offer

OFFERS = "/api/content/testapp.offer"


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
    return admin_site._registry[Offer]


@pytest.fixture
def request_(user, rf):
    request = rf.get("/")
    request.user = user
    return request


def field(name):
    return Offer._meta.get_field(name)


def make_offer(name="Lamp", tags=(), **values):
    offer = Offer.objects.create(name=name, **values)
    offer.tags.set(list(tags))
    return offer


def ids(response):
    return sorted(row["name"] for row in response.json()["results"])


# Defaults


def test_default_widgets_and_formats_by_name():
    serialized = get_widgets()

    assert serialized["MoneyField"] == {"name": "MoneyWidget", "options": {}}
    assert serialized["CountryField"] == {"name": "CountryWidget", "options": {}}
    assert serialized["TaggableManager"] == {
        "name": "TagWidget",
        "options": {"suggestions": True},
    }
    # TagField keeps free typing.
    assert serialized["TagField"] == {"name": "TagWidget", "options": {}}

    mapping = admin_site.default_format_mapping
    assert mapping["MoneyField"] is formats.MoneyFormat
    assert mapping["CountryField"] is formats.CountryFormat
    assert mapping["TaggableManager"] is formats.TagFormat


def test_widget_and_format_options():
    assert widgets.TagWidget(suggestions=True).serialize()["options"] == {
        "suggestions": True
    }
    assert formats.CountryFormat().serialize()["options"] == {"show": "name"}
    assert formats.CountryFormat(show="code").serialize()["options"] == {"show": "code"}
    assert formats.MoneyFormat(decimals=0, compact=True).serialize()["options"] == {
        "decimals": 0,
        "compact": True,
    }

    with pytest.raises(ValueError):
        formats.CountryFormat(show="names")

    with pytest.raises(TypeError):
        widgets.TagWidget(suggestions="yes")


def test_model_info():
    fields = ModelSerializer(Offer).get_fields()

    assert fields["price"]["type"] == "MoneyField"
    assert fields["price"]["currencies"] == [["EUR", "Euro"], ["USD", "US Dollar"]]
    assert fields["price"]["default_currency"] == "EUR"
    assert fields["price"]["decimal_places"] == 2
    assert fields["price_currency"]["readonly"] is True
    assert fields["markets"]["multiple"] is True
    assert "multiple" not in fields["origin"]
    # CountryField's choices are callable: the schema sends a list of pairs.
    assert isinstance(fields["origin"]["choices"], list)
    assert ("NL", "Netherlands") in fields["origin"]["choices"]
    assert fields["tags"]["type"] == "TaggableManager"
    assert "related_model" not in fields["tags"]


def test_default_form_leaves_out_the_currency_column(studio, request_):
    assert studio.get_fields(request_) == [
        "name",
        "price",
        "fee",
        "origin",
        "markets",
        "labels",
        "tags",
    ]


# Saving and reading


def test_create_and_read(client):
    response = client.post(
        OFFERS,
        {
            "name": "Lamp",
            "price": {"amount": "12.5", "currency": "USD"},
            "fee": {"amount": "1"},
            "origin": "NL",
            "markets": ["NL", "BE"],
            "tags": ["Light", "home", " Light "],
            "labels": ["new"],
        },
        format="json",
    )

    assert response.status_code == 201, response.json()
    offer = Offer.objects.get()
    assert offer.price == Money("12.50", "USD")
    assert offer.price_currency == "USD"
    assert offer.fee == Money("1", "EUR")
    assert offer.origin.code == "NL"
    assert [country.code for country in offer.markets] == ["BE", "NL"]
    assert sorted(offer.tags.names()) == ["Light", "home"]

    data = client.get(f"{OFFERS}/{offer.pk}").json()
    assert data["price"] == {"amount": "12.50", "currency": "USD"}
    assert data["origin"] == "NL"
    assert data["markets"] == ["BE", "NL"]
    assert data["tags"] == ["home", "Light"]


def test_update_changes_the_currency_and_tags(client):
    offer = make_offer(price=Money(5, "EUR"), tags=["a", "b"])

    response = client.patch(
        f"{OFFERS}/{offer.pk}",
        {"price": {"amount": "5.00", "currency": "USD"}, "tags": ["b", "c"]},
        format="json",
    )

    assert response.status_code == 200, response.json()
    offer.refresh_from_db()
    assert offer.price == Money(5, "USD")
    assert sorted(offer.tags.names()) == ["b", "c"]


def test_empty_values(client):
    offer = make_offer(price=Money(5, "EUR"), tags=["a"], markets=["NL"])

    response = client.patch(
        f"{OFFERS}/{offer.pk}",
        {"price": None, "tags": [], "markets": []},
        format="json",
    )

    assert response.status_code == 200, response.json()
    offer.refresh_from_db()
    assert offer.price is None
    assert list(offer.tags.names()) == []
    assert list(offer.markets) == []


@pytest.mark.parametrize(
    "values, field_name",
    [
        ({"price": {"amount": "1", "currency": "GBP"}}, "price"),
        ({"price": {"amount": "abc"}}, "price"),
        ({"price": {"amount": "123456789.00"}}, "price"),
        ({"fee": None}, "fee"),
        ({"markets": ["NL", "XX"]}, "markets"),
        ({"markets": 5}, "markets"),
        ({"origin": "XX"}, "origin"),
        ({"tags": "a, b"}, None),
        ({"tags": [1]}, "tags"),
    ],
)
def test_invalid_values(client, values, field_name):
    offer = make_offer()

    response = client.patch(f"{OFFERS}/{offer.pk}", values, format="json")

    if field_name is None:
        # A string of names is read as an import cell would be.
        assert response.status_code == 200
        return

    assert response.status_code == 400
    assert field_name in response.json()


def test_list_rows_fetch_tags_once(client):
    for index in range(5):
        make_offer(f"Offer {index}", tags=[f"tag {index}", "shared"])

    with CaptureQueriesContext(connection) as few:
        client.get(OFFERS)

    for index in range(5, 15):
        make_offer(f"Offer {index}", tags=[f"tag {index}"])

    with CaptureQueriesContext(connection) as many:
        rows = client.get(OFFERS).json()["results"]

    assert len(many) == len(few)
    assert sorted(rows[0]["tags"]) == rows[0]["tags"]


def test_history_tracks_money_and_tags():
    names = get_tracked_field_names(Offer)

    assert {"price", "fee", "markets", "tags", "labels"} <= names
    assert "price_currency" not in names


# Filters and search


def test_filter_controls():
    assert get_filter_control(field("price")) == "number"
    assert get_filter_control(field("origin")) == "choices"
    assert get_filter_control(field("markets")) == "choices"
    assert get_filter_control(field("tags")) == "distinct"


def test_list_filters_are_serialized(studio, request_):
    controls = {
        entry["name"]: entry["control"]
        for entry in serialize_list_filters(studio, request_)
    }

    assert controls == {
        "price": "number",
        "origin": "choices",
        "markets": "choices",
        "tags": "distinct",
    }


def test_filters(client):
    make_offer("Lamp", price=Money(10, "EUR"), origin="NL", markets=["NL", "BE"])
    make_offer("Desk", price=Money(50, "USD"), origin="BE", tags=["office"])
    make_offer("Chair", price=Money(25, "EUR"), markets=["DE"], tags=["office", "home"])

    assert ids(client.get(f"{OFFERS}?price__gte=20")) == ["Chair", "Desk"]
    assert ids(client.get(f"{OFFERS}?origin=NL,BE")) == ["Desk", "Lamp"]
    assert ids(client.get(f"{OFFERS}?markets=BE")) == ["Lamp"]
    assert ids(client.get(f"{OFFERS}?markets=BE,DE")) == ["Chair", "Lamp"]
    assert ids(client.get(f"{OFFERS}?~markets=BE")) == ["Chair", "Desk"]
    assert ids(client.get(f"{OFFERS}?tags=office")) == ["Chair", "Desk"]
    assert ids(client.get(f"{OFFERS}?tags=home,office")) == ["Chair", "Desk"]
    assert ids(client.get(f"{OFFERS}?search=home")) == ["Chair"]


def test_tag_filter_values(client):
    make_offer("Desk", tags=["office"])
    make_offer("Chair", tags=["office", "home"])

    response = client.get(f"{OFFERS}/filters/tags/values")

    assert response.json() == {"values": ["home", "office"], "more": False}
    assert client.get(f"{OFFERS}/filters/tags/values?search=OFF").json() == {
        "values": ["office"],
        "more": False,
    }


# Tag suggestions


def test_taggit_suggestions(client):
    make_offer("Desk", tags=["office", "wood"])
    make_offer("Chair", tags=["office", "home"])
    make_offer("Lamp", tags=["home", "office"])

    response = client.get(f"{OFFERS}/tags/tags")

    assert response.status_code == 200
    assert response.json() == {"tags": ["office", "home", "wood"]}
    assert client.get(f"{OFFERS}/tags/tags?search=O").json() == {
        "tags": ["office", "home", "wood"]
    }
    assert client.get(f"{OFFERS}/tags/tags?search=wo").json() == {"tags": ["wood"]}


def test_tag_field_suggestions(client):
    make_offer("Desk", labels=["Sale", "new"])
    make_offer("Chair", labels=["new"])
    make_offer("Lamp", labels=["new", " Sale "])

    assert client.get(f"{OFFERS}/tags/labels").json() == {"tags": ["new", "Sale"]}
    assert client.get(f"{OFFERS}/tags/labels?search=sa").json() == {"tags": ["Sale"]}


def test_suggestions_only_for_tag_fields_on_the_form(client):
    assert client.get(f"{OFFERS}/tags/name").status_code == 404
    assert client.get(f"{OFFERS}/tags/missing").status_code == 404
    assert client.get(f"{OFFERS}/tags/price_currency").status_code == 404


def test_suggestions_are_limited(db):
    offer = make_offer(tags=[f"tag {index:02}" for index in range(15)])

    found = get_tag_suggestions(Offer.objects.all(), field("tags"))

    assert len(found) == 10
    assert found[0] == "tag 00"
    assert offer.tags.count() == 15


def test_suggestions_need_view_permission(db):
    staff = User.objects.create_user(username="staff", password="x", is_staff=True)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(staff)}")

    assert api.get(f"{OFFERS}/tags/tags").status_code == 403


# Exports and imports


def test_export_values(db):
    offer = make_offer(
        price=Money("12.50", "USD"), origin="NL", markets=["NL", "BE"], tags=["a"]
    )

    assert get_field_value(offer, field("price")) == "USD 12.50"
    assert get_field_value(offer, field("origin")) == "Netherlands"
    assert get_field_value(offer, field("markets")) == "Belgium, Netherlands"
    assert get_field_value(offer, field("tags")) == "a"


def test_import_raw_values(db):
    offer = make_offer(
        price=Money("12.50", "USD"), origin="NL", markets=["NL", "BE"], tags=["b", "a"]
    )

    assert get_raw_value(field("price"), offer, {}) == "USD 12.50"
    assert get_raw_value(field("origin"), offer, {}) == "NL"
    assert get_raw_value(field("markets"), offer, {}) == ["BE", "NL"]
    assert get_raw_value(field("tags"), offer, {}) == ["a", "b"]


def test_import_reads_cells(studio, request_):
    reader = ValueReader(studio, request_, "csv")

    assert reader.read(field("price"), "USD 3.00") == "USD 3.00"
    assert reader.read(field("price"), 3.5) == {"amount": "3.5"}
    assert reader.read(field("price"), "") is None
    assert reader.read(field("markets"), "NL, Belgium") == ["NL", "Belgium"]
    assert reader.read(field("tags"), "x, y") == ["x", "y"]


def test_import_cells_through_the_serializer(client):
    offer = make_offer()

    response = client.patch(
        f"{OFFERS}/{offer.pk}",
        {"price": "USD 3.00", "markets": ["nl", "Belgium"]},
        format="json",
    )

    assert response.status_code == 200, response.json()
    offer.refresh_from_db()
    assert offer.price == Money(Decimal("3.00"), "USD")
    assert [country.code for country in offer.markets] == ["BE", "NL"]


def test_other_models_are_unaffected():
    fields = ModelSerializer(Article).get_fields()

    assert all(
        data["type"] not in ("MoneyField", "CountryField", "TaggableManager")
        for data in fields.values()
    )

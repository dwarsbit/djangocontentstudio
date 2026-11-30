"""
Tests for dependent choices (Field(limit_choices_to=...)): serializing
the limits, the relations endpoint narrowing options by the form's
values, the check on save, blocks, and the system checks.
"""

import pytest
from django.contrib.auth.models import User
from django.db.models import F, Q
from rest_framework.test import APIClient

from content_studio.blocks import Block
from content_studio.checks import check_content_studio
from content_studio.dependent_choices import (
    allowed_choices,
    referenced_fields,
    resolve,
    serialize,
)
from content_studio.form import ChoiceFilter, DependentChoices, Field
from content_studio.token_backends.jwt import create_access_token
from tests.testapp.admin import TripAdmin
from tests.testapp.models import City, Country, Trip, TripStopBlock

TRIPS = "/api/content/testapp.trip"


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")
    return client


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser("admin", password="x")


@pytest.fixture
def places(db):
    nl = Country.objects.create(name="Netherlands", code="nl")
    be = Country.objects.create(name="Belgium", code="be")

    return {
        "nl": nl,
        "be": be,
        "amsterdam": City.objects.create(name="Amsterdam", country=nl),
        "utrecht": City.objects.create(name="Utrecht", country=nl),
        "zwolle": City.objects.create(name="Zwolle", country=nl, active=False),
        "ghent": City.objects.create(name="Ghent", country=be),
    }


def payload(**values):
    return {
        "title": "Trip",
        "land": "",
        "country": None,
        "city": None,
        "stops": [],
        "region": "",
        "plan": [],
        **values,
    }


def ref(obj):
    return {"id": obj.pk} if obj is not None else None


def relations(user, field, **data):
    return client_for(user).post(
        f"{TRIPS}/relations/{field}", {"search": "", **data}, format="json"
    )


def names(response):
    assert response.status_code == 200, response.data
    return sorted(item["__str__"] for item in response.data)


# Declaring and serializing


def test_q_limits_serialize_the_fields_they_read_and_the_prefill():
    field = Field("city", limit_choices_to=Q(country=F("country"), active=True))

    assert field.serialize()["limit_choices_to"] == {
        "fields": ["country"],
        "prefill": {"country": "country"},
    }


def test_prefill_leaves_out_lookups_and_or():
    limit = Q(country__in=F("countries")) | Q(country=F("country"))

    assert serialize(limit) == {"fields": ["countries", "country"]}


def test_dependent_choices_serialize_their_choices_by_value():
    limit = DependentChoices("land", {"nl": ["noord-holland"], True: ["x"]})

    assert serialize(limit) == {
        "fields": ["land"],
        "choices": {"nl": ["noord-holland"], "true": ["x"]},
    }
    assert allowed_choices(limit, {"land": "nl"}) == ["noord-holland"]
    assert allowed_choices(limit, {"land": "de"}) == []
    assert allowed_choices(limit, {"land": None}) == []


def test_fields_without_a_limit_serialize_none():
    assert Field("city").serialize()["limit_choices_to"] is None


def test_choice_filters_read_their_fields():
    class InRegion(ChoiceFilter):
        fields = ["country", "region"]

    assert referenced_fields(InRegion()) == ["country", "region"]


@pytest.mark.parametrize(
    "limit, message",
    [
        ("country", "must be a Q object"),
        (Q(active=True), "reads no form value"),
        (Q(country=F("country__name")), "reads a related field"),
        (Q(name=F("title") + "x"), r"F\(\) can only be used as a value"),
    ],
)
def test_unsupported_limits_are_rejected(limit, message):
    with pytest.raises((TypeError, ValueError), match=message):
        Field("city", limit_choices_to=limit)


def test_choice_filters_need_fields():
    class NoFields(ChoiceFilter):
        pass

    with pytest.raises(TypeError, match="fields must be a list"):
        NoFields()


def test_resolve_replaces_form_values():
    limit = Q(country=F("country")) & ~Q(pk__in=F("stops"))
    resolved = resolve(limit, {"country": {"id": 3}, "stops": [{"id": 1}, 2]})

    assert resolved == Q(country=3) & ~Q(pk__in=[1, 2])


# The relations endpoint


@pytest.mark.django_db
def test_options_narrow_to_the_chosen_country(superuser, places):
    nl = places["nl"]

    assert names(relations(superuser, "city", depends={"country": nl.pk})) == [
        "Amsterdam",
        "Utrecht",
        "Zwolle",
    ]
    # As the form holds a relation, too.
    assert names(relations(superuser, "city", depends={"country": ref(nl)})) == [
        "Amsterdam",
        "Utrecht",
        "Zwolle",
    ]
    assert names(relations(superuser, "stops", depends={"country": nl.pk})) == [
        "Amsterdam",
        "Utrecht",
    ]


@pytest.mark.django_db
def test_without_depends_the_form_values_are_read(superuser, places):
    response = relations(superuser, "city", form={"country": ref(places["be"])})

    assert names(response) == ["Ghent"]


@pytest.mark.django_db
def test_an_empty_country_offers_nothing(superuser, places):
    assert names(relations(superuser, "city", depends={"country": None})) == []
    assert names(relations(superuser, "city")) == []


@pytest.mark.django_db
def test_a_value_of_the_wrong_type_offers_nothing(superuser, places):
    assert names(relations(superuser, "city", depends={"country": "abc"})) == []


@pytest.mark.django_db
def test_search_still_applies(superuser, places):
    response = relations(
        superuser, "city", search="utr", depends={"country": places["nl"].pk}
    )

    assert names(response) == ["Utrecht"]


@pytest.mark.django_db
def test_pk_checks_one_chosen_object(superuser, places):
    nl = places["nl"]

    fits = relations(
        superuser, "city", depends={"country": nl.pk}, pk=places["amsterdam"].pk
    )
    misfit = relations(
        superuser, "city", depends={"country": nl.pk}, pk=places["ghent"].pk
    )

    assert names(fits) == ["Amsterdam"]
    assert names(misfit) == []


@pytest.mark.django_db
def test_pks_check_the_chosen_objects_of_a_many_to_many_field(superuser, places):
    pks = [places[name].pk for name in ("amsterdam", "zwolle", "ghent")] + ["x"]

    response = relations(
        superuser, "stops", depends={"country": places["nl"].pk}, pks=pks
    )

    assert names(response) == ["Amsterdam"]


@pytest.mark.django_db
def test_fields_without_a_limit_are_not_narrowed(superuser, places):
    response = relations(superuser, "country", depends={"country": None})

    assert names(response) == ["Belgium", "Netherlands"]


@pytest.mark.django_db
def test_choice_filters_narrow_options(superuser, places, monkeypatch):
    class SameInitial(ChoiceFilter):
        fields = ["title"]
        calls = []

        def filter(self, queryset, values, request):
            SameInitial.calls.append((values, request.user))
            return queryset.filter(name__istartswith=values["title"][0])

    monkeypatch.setattr(
        TripAdmin, "edit_main", ["title", Field("city", limit_choices_to=SameInitial())]
    )

    response = relations(superuser, "city", depends={"title": "Utopia"})

    assert names(response) == ["Utrecht"]
    assert SameInitial.calls == [({"title": "Utopia"}, superuser)]


# Saving


@pytest.mark.django_db
def test_a_city_of_the_chosen_country_saves(superuser, places):
    response = client_for(superuser).post(
        TRIPS,
        payload(
            land="nl",
            country=ref(places["nl"]),
            city=ref(places["amsterdam"]),
            stops=[ref(places["utrecht"])],
            region="zuid-holland",
        ),
        format="json",
    )

    assert response.status_code == 201, response.data
    trip = Trip.objects.get()
    assert trip.city == places["amsterdam"]
    assert list(trip.stops.all()) == [places["utrecht"]]


@pytest.mark.django_db
def test_a_city_of_another_country_does_not_save(superuser, places):
    response = client_for(superuser).post(
        TRIPS,
        payload(country=ref(places["nl"]), city=ref(places["ghent"])),
        format="json",
    )

    assert response.status_code == 400
    assert response.data["city"] == [
        "This option is not available for the chosen country."
    ]


@pytest.mark.django_db
def test_a_city_without_a_country_does_not_save(superuser, places):
    response = client_for(superuser).post(
        TRIPS, payload(city=ref(places["ghent"])), format="json"
    )

    assert response.status_code == 400
    assert "city" in response.data


@pytest.mark.django_db
def test_stops_that_do_not_fit_do_not_save(superuser, places):
    response = client_for(superuser).post(
        TRIPS,
        payload(
            country=ref(places["nl"]),
            stops=[ref(places["amsterdam"]), ref(places["zwolle"])],
        ),
        format="json",
    )

    assert response.status_code == 400
    assert "stops" in response.data


@pytest.mark.django_db
def test_a_region_of_another_land_does_not_save(superuser, places):
    response = client_for(superuser).post(
        TRIPS, payload(land="be", region="noord-holland"), format="json"
    )

    assert response.status_code == 400
    assert response.data["region"] == [
        "This option is not available for the chosen land."
    ]


@pytest.mark.django_db
def test_values_saved_before_the_limit_keep_saving(superuser, places):
    trip = Trip.objects.create(title="Old", country=places["nl"], city=places["ghent"])

    response = client_for(superuser).put(
        f"{TRIPS}/{trip.pk}",
        payload(title="Renamed", country=ref(places["nl"]), city=ref(places["ghent"])),
        format="json",
    )

    assert response.status_code == 200, response.data


@pytest.mark.django_db
def test_changing_the_country_checks_the_city_again(superuser, places):
    trip = Trip.objects.create(
        title="Old", country=places["nl"], city=places["amsterdam"]
    )

    response = client_for(superuser).put(
        f"{TRIPS}/{trip.pk}",
        payload(country=ref(places["be"]), city=ref(places["amsterdam"])),
        format="json",
    )

    assert response.status_code == 400
    assert "city" in response.data


# Blocks


def stop(country, city):
    return {
        "type": "trip_stop",
        "data": {"country": ref(country), "city": ref(city)},
    }


def test_blocks_serialize_their_limits():
    assert TripStopBlock.serialize()["limit_choices_to"] == {
        "city": {"fields": ["country"], "prefill": {"country": "country"}}
    }


def test_block_limits_are_validated():
    from django.db import models

    with pytest.raises(ValueError, match="reads no form value"):

        class BadBlock(Block):
            city = models.ForeignKey(City, on_delete=models.CASCADE)

            class Meta:
                limit_choices_to = {"city": Q(active=True)}


@pytest.mark.django_db
def test_block_options_narrow_to_the_blocks_country(superuser, places):
    response = relations(
        superuser, "plan.trip_stop.city", depends={"country": places["be"].pk}
    )

    assert names(response) == ["Ghent"]


@pytest.mark.django_db
def test_a_block_city_of_another_country_does_not_save(superuser, places):
    client = client_for(superuser)
    fits = client.post(
        TRIPS, payload(plan=[stop(places["nl"], places["amsterdam"])]), format="json"
    )
    misfit = client.post(
        TRIPS, payload(plan=[stop(places["nl"], places["ghent"])]), format="json"
    )

    assert fits.status_code == 201, fits.data
    assert misfit.status_code == 400
    assert "plan" in misfit.data


# System checks


def messages_for(check_id):
    return [m.msg for m in check_content_studio() if m.id == check_id]


@pytest.mark.parametrize(
    "field, limit, message",
    [
        ("city", DependentChoices("land", {}), "DependentChoices limits a field"),
        ("region", Q(name=F("land")), "limits a ForeignKey or ManyToManyField"),
        ("city", Q(country=F("nation")), "reads 'nation', which is not a field"),
        ("city", Q(nation=F("country")), "limit_choices_to: Cannot resolve keyword"),
        ("city", Q(pk=F("city")), "reads the field itself"),
    ],
)
def test_checks_report_limits_that_cannot_work(monkeypatch, field, limit, message):
    monkeypatch.setattr(
        TripAdmin,
        "edit_main",
        ["title", "land", "country", Field(field, limit_choices_to=limit)],
    )

    errors = messages_for("content_studio.E071")

    assert any(message in error for error in errors), errors


def test_checks_accept_the_test_studio():
    assert messages_for("content_studio.E071") == []
    assert messages_for("content_studio.W046") == []


def test_checks_warn_when_the_value_read_is_not_on_the_edit_page(monkeypatch):
    monkeypatch.setattr(
        TripAdmin,
        "edit_main",
        ["title", Field("city", limit_choices_to=Q(country=F("country")))],
    )

    warnings = messages_for("content_studio.W046")

    assert len(warnings) == 1
    assert "reads 'country', which is not on the edit page" in warnings[0]


def test_checks_report_block_limits_on_unknown_fields(monkeypatch):
    monkeypatch.setattr(
        TripStopBlock._meta,
        "limit_choices_to",
        {"town": Q(country=F("country")), "city": Q(country=F("land"))},
    )

    errors = [
        message.msg
        for message in Trip._meta.get_field("plan").check()
        if message.id == "content_studio.E071"
    ]

    assert any("'town' is not a field of the block" in e for e in errors), errors
    assert any("reads 'land', which is not a field" in e for e in errors), errors

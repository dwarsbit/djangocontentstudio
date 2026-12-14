"""
Tests for edit conflict detection: a save from the edit page carries the
values its fields were loaded with (the base) and the fields its editor
changed. Fields only someone else changed since are kept, fields both
changed refuse the save (409), and the presence heartbeat reports the
object's latest save.
"""

import datetime
from unittest import mock

import pytest
from django.contrib.auth.models import Permission, User
from django.core.cache import caches
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from content_studio.admin import admin_site
from content_studio.token_backends.jwt import create_access_token
from tests.testapp.admin import ArticleAdmin
from tests.testapp.models import Article, Category, Feature, Guide

ARTICLES = "/api/content/testapp.article"
FEATURES = "/api/content/testapp.feature"
GUIDES = "/api/content/testapp.guide"


def api_for(user):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")
    return api


@pytest.fixture(autouse=True)
def clear_cache():
    caches["default"].clear()
    yield
    caches["default"].clear()


@pytest.fixture
def ada(db):
    return User.objects.create_superuser(
        username="ada", password="x", first_name="Ada", last_name="Admin"
    )


@pytest.fixture
def ben(db):
    return User.objects.create_superuser(username="ben", password="x")


@pytest.fixture
def article(db):
    return Article.objects.create(title="Spring sale", body="Ten percent off.")


def load(user, obj, url=ARTICLES):
    response = api_for(user).get(f"{url}/{obj.pk}")
    assert response.status_code == 200
    return response.json()


def save(user, obj, loaded, changes, url=ARTICLES, base=True):
    """Save loaded with changes, as the edit page does."""
    body = {**loaded, **changes}

    if base:
        body["__base__"] = loaded
        body["__changed__"] = list(changes)

    return api_for(user).put(f"{url}/{obj.pk}", body, format="json")


def test_a_save_without_newer_saves_goes_through(ada, article):
    loaded = load(ada, article)
    response = save(ada, article, loaded, {"title": "Summer sale"})

    assert response.status_code == 200
    assert "__kept__" not in response.json()
    article.refresh_from_db()
    assert article.title == "Summer sale"


def test_a_field_only_someone_else_changed_keeps_their_value(ada, ben, article):
    ada_loaded = load(ada, article)
    ben_loaded = load(ben, article)

    assert (
        save(ben, article, ben_loaded, {"body": "Twenty percent off."}).status_code
        == 200
    )

    response = save(ada, article, ada_loaded, {"title": "Summer sale"})

    assert response.status_code == 200
    article.refresh_from_db()
    assert article.title == "Summer sale"
    # Without the check, Ada's stale body would have undone Ben's.
    assert article.body == "Twenty percent off."

    data = response.json()
    assert data["body"] == "Twenty percent off."
    assert data["__kept__"]["fields"] == ["body"]
    assert data["__kept__"]["saved"]["user"]["name"] == "ben"
    assert data["__kept__"]["saved"]["own"] is False


def test_a_field_both_changed_refuses_the_save(ada, ben, article):
    ada_loaded = load(ada, article)
    ben_loaded = load(ben, article)

    save(ben, article, ben_loaded, {"title": "Autumn sale"})
    response = save(ada, article, ada_loaded, {"title": "Summer sale", "body": "New"})

    assert response.status_code == 409
    data = response.json()
    assert data["conflicts"] == {"title": {"current": "Autumn sale"}}
    assert data["saved"]["user"]["name"] == "ben"
    article.refresh_from_db()
    # Nothing was saved, also not the body only Ada changed.
    assert (article.title, article.body) == ("Autumn sale", "Ten percent off.")


def test_saving_again_with_the_current_value_as_base_goes_through(ada, ben, article):
    ada_loaded = load(ada, article)
    save(ben, article, load(ben, article), {"title": "Autumn sale"})

    assert save(ada, article, ada_loaded, {"title": "Summer sale"}).status_code == 409

    # The conflict dialog's Use mine: the base becomes their value.
    body = {
        **ada_loaded,
        "title": "Summer sale",
        "__base__": {**ada_loaded, "title": "Autumn sale"},
        "__changed__": ["title"],
    }
    response = api_for(ada).put(f"{ARTICLES}/{article.pk}", body, format="json")

    assert response.status_code == 200
    article.refresh_from_db()
    assert article.title == "Summer sale"


def test_the_same_change_by_both_is_no_conflict(ada, ben, article):
    ada_loaded = load(ada, article)
    save(ben, article, load(ben, article), {"title": "Summer sale", "views": 3})

    response = save(ada, article, ada_loaded, {"title": "Summer sale", "views": "3"})

    assert response.status_code == 200


def test_related_objects_compare_by_id(ada, ben, article):
    ada_loaded = load(ada, article)
    save(ben, article, load(ben, article), {"author": {"id": ben.pk}})

    # An untouched relation keeps Ben's value.
    response = save(ada, article, ada_loaded, {"title": "Summer sale"})

    assert response.status_code == 200
    assert response.json()["__kept__"]["fields"] == ["author"]
    article.refresh_from_db()
    assert article.author == ben

    # A related object shown differently now is not a change.
    ada_loaded = load(ada, article)
    ben.first_name = "Benjamin"
    ben.save()
    response = save(ada, article, ada_loaded, {"author": {"id": ada.pk}})

    assert response.status_code == 200

    # A relation both changed clashes.
    ada_loaded = load(ada, article)
    save(ben, article, load(ben, article), {"author": {"id": ben.pk}})
    response = save(ada, article, ada_loaded, {"author": None})

    assert response.status_code == 409
    assert list(response.json()["conflicts"]) == ["author"]


def test_a_save_without_a_base_is_not_checked(ada, ben, article):
    ada_loaded = load(ada, article)
    save(ben, article, load(ben, article), {"body": "Twenty percent off."})

    response = save(ada, article, ada_loaded, {"title": "Summer sale"}, base=False)

    assert response.status_code == 200
    article.refresh_from_db()
    assert article.body == "Ten percent off."


@pytest.mark.parametrize("off", ["setting", "studio"])
def test_detection_can_be_turned_off(ada, ben, article, off):
    if off == "setting":
        patch = override_settings(CONTENT_STUDIO={"DETECT_CONFLICTS": False})
    else:
        patch = mock.patch.object(ArticleAdmin, "detect_conflicts", False)

    with patch:
        ada_loaded = load(ada, article)
        assert "__saved__" not in ada_loaded
        save(ben, article, load(ben, article), {"title": "Autumn sale"})
        response = save(ada, article, ada_loaded, {"title": "Summer sale"})

    assert response.status_code == 200
    article.refresh_from_db()
    assert article.title == "Summer sale"


def test_the_values_sent_back_are_not_saved_as_fields(ada, article):
    loaded = load(ada, article)

    assert "__saved__" in loaded

    response = save(
        ada, article, {**loaded, "__kept__": {"fields": ["body"]}}, {"title": "New"}
    )

    assert response.status_code == 200


def test_unpublished_changes_compare_with_what_the_edit_page_showed(ada, ben):
    travel = Category.objects.create(name="Travel")
    feature = Feature.objects.create(
        title="Slow trains",
        summary="Fast trains get you there.",
        section=travel,
        published_at=timezone.now() - datetime.timedelta(hours=1),
    )
    ada_loaded = load(ada, feature, url=FEATURES)
    ben_loaded = load(ben, feature, url=FEATURES)

    # Ben's edit of the live object is kept as unpublished changes.
    response = save(
        ben, feature, ben_loaded, {"summary": "Slow trains, too."}, url=FEATURES
    )
    assert response.status_code == 200

    response = save(ada, feature, ada_loaded, {"title": "Night trains"}, url=FEATURES)

    assert response.status_code == 200
    data = response.json()
    assert data["__kept__"]["fields"] == ["summary"]
    assert data["summary"] == "Slow trains, too."
    assert data["title"] == "Night trains"

    ada_loaded = data
    save(
        ben,
        feature,
        load(ben, feature, url=FEATURES),
        {"title": "Day trains"},
        url=FEATURES,
    )
    response = save(ada, feature, ada_loaded, {"title": "Sleeper trains"}, url=FEATURES)

    assert response.status_code == 409
    assert response.json()["conflicts"] == {"title": {"current": "Day trains"}}


def test_translated_fields_compare_per_language(ada, ben):
    guide = Guide.objects.create(title="Packing", slug="packing")
    ada_loaded = load(ada, guide, url=GUIDES)
    columns = [key for key in ada_loaded if key.startswith("title_")]

    assert columns, "the guide has a column per language"
    other = columns[0]

    save(ben, guide, load(ben, guide, url=GUIDES), {other: "Inpakken"}, url=GUIDES)
    response = save(ada, guide, ada_loaded, {"title": "Packing light"}, url=GUIDES)

    assert response.status_code == 200
    assert response.json()["__kept__"]["fields"] == [other]
    guide.refresh_from_db()
    assert getattr(guide, other) == "Inpakken"
    assert guide.title == "Packing light"


def test_the_own_save_in_another_tab_is_named_as_own(ada, article):
    first_tab = load(ada, article)
    save(ada, article, load(ada, article), {"title": "Autumn sale"})

    response = save(ada, article, first_tab, {"title": "Summer sale"})

    assert response.status_code == 409
    assert response.json()["saved"]["own"] is True


def test_who_saved_falls_back_to_the_activity_log(ada, ben, article):
    ada_loaded = load(ada, article)
    save(ben, article, load(ben, article), {"title": "Autumn sale"})
    caches["default"].clear()

    response = save(ada, article, ada_loaded, {"title": "Summer sale"})

    assert response.status_code == 409
    saved = response.json()["saved"]
    assert saved["token"] is None
    assert saved["user"]["name"] == "ben"


def test_the_heartbeat_reports_the_latest_save(ada, ben, article):
    loaded = load(ada, article)
    token = loaded["__saved__"]

    beat = api_for(ada).post(
        f"{ARTICLES}/{article.pk}/presence",
        {"session": "tab", "state": "editing"},
        format="json",
    )
    assert (beat.json()["saved"] or {}).get("token") == token

    response = save(ben, article, load(ben, article), {"title": "Autumn sale"})
    ben_token = response.json()["__saved__"]

    beat = api_for(ada).post(
        f"{ARTICLES}/{article.pk}/presence",
        {"session": "tab", "state": "editing"},
        format="json",
    )
    saved = beat.json()["saved"]

    assert saved["token"] == ben_token != token
    assert saved["action"] == "updated"
    assert saved["user"]["name"] == "ben"
    assert saved["own"] is False
    assert saved["at"]


def test_table_edits_and_deletes_leave_a_marker(ada, ben, article):
    with mock.patch.object(ArticleAdmin, "table_edit", ["title"], create=True):
        response = api_for(ben).post(
            f"{ARTICLES}/{article.pk}/table-edit",
            {"values": {"title": "Autumn sale"}},
            format="json",
        )
    assert response.status_code == 200

    beat = api_for(ada).post(
        f"{ARTICLES}/{article.pk}/presence",
        {"session": "tab", "state": "viewing"},
        format="json",
    )
    assert beat.json()["saved"]["user"]["name"] == "ben"


def test_staff_without_change_permission_get_no_details(db, article):
    viewer = User.objects.create_user(username="vera", password="x", is_staff=True)
    viewer.user_permissions.set(Permission.objects.filter(codename="view_article"))
    loaded = load(viewer, article)

    response = save(viewer, article, loaded, {"title": "Summer sale"})

    assert response.status_code == 403


def test_a_singleton_carries_its_save_marker(ada):
    from tests.testapp.models import SiteSettings

    settings = SiteSettings.objects.create()
    url = "/api/content/testapp.sitesettings"
    response = api_for(ada).put(
        f"{url}/{settings.pk}", {"site_name": "Amarte"}, format="json"
    )
    assert response.status_code == 200
    token = response.json()["__saved__"]

    # The edit page loads a singleton without its id: the marker comes
    # along, so the heartbeat does not take the save for a newer one.
    loaded = api_for(ada).get(url).json()
    beat = api_for(ada).post(
        f"{url}/{settings.pk}/presence",
        {"session": "tab", "state": "viewing"},
        format="json",
    )

    assert loaded["__saved__"] == token
    assert beat.json()["saved"]["token"] == token

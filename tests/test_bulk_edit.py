"""
Tests for bulk edit (ModelStudio.bulk_edit): the fields a request may
set, the built-in "edit" bulk action and its serialization, the save
through the bulk endpoint (permissions, validation, all or nothing,
many-to-many modes, unchanged objects, the activity log, translated
columns) and the checks (E073, E007).
"""

from unittest import mock

import pytest
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission, User
from django.core.exceptions import ValidationError
from django.test import RequestFactory
from rest_framework.test import APIClient

from content_studio.actions import EDIT_ACTION_ID, bulk_action, get_bulk_actions
from content_studio.admin import admin_site
from content_studio.bulk_edit import bulk_edit_field_error, object_values
from content_studio.checks import bulk_action_errors, bulk_edit_errors
from content_studio.token_backends.jwt import create_access_token
from tests.testapp.admin import ArticleAdmin, GuideAdmin, StoryAdmin
from tests.testapp.models import Article, Category, Guide, Story

ARTICLES = "/api/content/testapp.article"


def studio():
    return admin_site._registry[Article]


def api_for(user):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")
    return api


@pytest.fixture
def user(db):
    return User.objects.create_superuser(username="admin", password="x")


@pytest.fixture
def client(user):
    return api_for(user)


@pytest.fixture
def request_(user):
    request = RequestFactory().get("/")
    request.user = user
    return request


@pytest.fixture
def editable():
    with (
        mock.patch.object(
            ArticleAdmin,
            "bulk_edit",
            ["status", "author", "rating", "categories"],
            create=True,
        ),
        mock.patch.object(
            ArticleAdmin,
            "edit_sidebar",
            ["published_at", "rating", "author", "categories"],
        ),
    ):
        yield


def staff(*codenames, username="staff"):
    user = User.objects.create_user(username=username, password="x", is_staff=True)
    user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
    return user


def bulk_edit(client, objects, values, modes=None, url=ARTICLES):
    return client.post(
        f"{url}/bulk",
        {
            "action": EDIT_ACTION_ID,
            "ids": [obj.pk for obj in objects],
            "data": {"values": values, **({"modes": modes} if modes else {})},
        },
        format="json",
    )


# Which fields a request may set


def test_off_by_default(request_):
    assert studio().get_bulk_edit(request_) == []
    assert EDIT_ACTION_ID not in [a.id for a in get_bulk_actions(studio(), request_)]


def test_declared_names(editable, request_):
    assert studio().get_bulk_edit(request_) == [
        "status",
        "author",
        "rating",
        "categories",
    ]


def test_fields_the_edit_page_does_not_write_are_left_out(request_):
    # views is not on ArticleAdmin's edit page.
    with mock.patch.object(ArticleAdmin, "bulk_edit", ["status", "views"], create=True):
        assert studio().get_bulk_edit(request_) == ["status"]


def test_readonly_fields_are_left_out(editable, request_):
    with mock.patch.object(ArticleAdmin, "readonly_fields", ["status"]):
        assert "status" not in studio().get_bulk_edit(request_)


@pytest.mark.django_db
def test_nothing_without_change_permission(editable):
    request = RequestFactory().get("/")
    request.user = staff("view_article", "delete_article")

    assert studio().get_bulk_edit(request) == []
    assert EDIT_ACTION_ID not in [a.id for a in get_bulk_actions(studio(), request)]


# The built-in action


def test_edit_comes_first_and_serializes_its_fields(editable, request_):
    actions = get_bulk_actions(studio(), request_)

    assert actions[0].id == EDIT_ACTION_ID
    data = actions[0].serialize()
    assert data["label"] == "Edit"
    assert data["bulk_edit"] == {
        "fields": ["status", "author", "rating", "categories"],
        "many": ["categories"],
    }
    assert "fields" not in data


def test_explicit_actions_place_edit(editable, request_):
    with mock.patch.object(ArticleAdmin, "actions", ["publish", "edit"], create=True):
        ids = [a.id for a in get_bulk_actions(studio(), request_)]

    assert ids == ["publish", "edit"]


def test_list_metadata_carries_the_action(editable, client):
    data = client.get("/api/discover").json()
    model = next(m for m in data["models"] if m["label"] == "testapp.article")
    edit = next(a for a in model["admin"]["list"]["actions"] if a["id"] == "edit")

    assert edit["bulk_edit"]["fields"] == ["status", "author", "rating", "categories"]


# The save


def test_sets_the_values_on_every_object(editable, client, user):
    a = Article.objects.create(title="A")
    b = Article.objects.create(title="B")

    response = bulk_edit(client, [a, b], {"status": "published", "rating": "4.5"})

    assert response.status_code == 200, response.json()
    assert response.json() == {"count": 2}
    for obj in (a, b):
        obj.refresh_from_db()
        assert obj.status == "published"
        assert str(obj.rating) == "4.5"
        assert obj.edited_by == user


def test_logs_one_change_per_object(editable, client):
    a = Article.objects.create(title="A")
    b = Article.objects.create(title="B")

    bulk_edit(client, [a, b], {"status": "published"})

    entries = LogEntry.objects.filter(object_id__in=[str(a.pk), str(b.pk)])
    assert entries.count() == 2
    assert all("Status" in entry.get_change_message() for entry in entries)


def test_objects_holding_the_value_are_skipped(editable, client):
    a = Article.objects.create(title="A", status="published")
    b = Article.objects.create(title="B")

    response = bulk_edit(client, [a, b], {"status": "published"})

    assert response.json() == {"count": 1}
    assert not LogEntry.objects.filter(object_id=str(a.pk)).exists()


def test_foreign_key(editable, client, user):
    a = Article.objects.create(title="A")

    response = bulk_edit(client, [a], {"author": {"id": user.pk}})

    assert response.status_code == 200
    a.refresh_from_db()
    assert a.author == user


def test_invalid_value_saves_nothing(editable, client):
    a = Article.objects.create(title="A")

    response = bulk_edit(client, [a], {"status": "nope"})

    assert response.status_code == 400
    assert response.json()["objects"][0]["id"] == str(a.pk)
    a.refresh_from_db()
    assert a.status == "draft"


def test_one_refusal_rolls_back_all(editable, client):
    a = Article.objects.create(title="A")
    b = Article.objects.create(title="B")
    original = ArticleAdmin.save_model

    def save_model(self, request, obj, form_data, change):
        if obj.title == "B":
            raise ValidationError("B cannot be published.")
        return original(self, request, obj, form_data, change)

    with mock.patch.object(ArticleAdmin, "save_model", save_model):
        response = bulk_edit(client, [a, b], {"status": "published"})

    assert response.status_code == 400
    body = response.json()
    assert body["objects"] == [
        {"id": str(b.pk), "__str__": "B", "errors": ["B cannot be published."]}
    ]
    a.refresh_from_db()
    assert a.status == "draft"
    assert not LogEntry.objects.filter(object_id=str(a.pk)).exists()


def test_fields_outside_bulk_edit_are_refused(editable, client):
    a = Article.objects.create(title="A")

    response = bulk_edit(client, [a], {"title": "Changed"})

    assert response.status_code == 400
    assert "title" in response.json()
    a.refresh_from_db()
    assert a.title == "A"


def test_empty_values_are_refused(editable, client):
    a = Article.objects.create(title="A")

    assert bulk_edit(client, [a], {}).status_code == 400


@pytest.mark.django_db
def test_needs_change_permission_on_each_object(editable):
    a = Article.objects.create(title="A")
    b = Article.objects.create(title="B")
    user = staff("view_article", "change_article")

    def has_change(self, request, obj=None):
        return obj is None or obj.title != "B"

    with mock.patch.object(ArticleAdmin, "has_change_permission", has_change):
        response = bulk_edit(api_for(user), [a, b], {"status": "published"})

    assert response.status_code == 403
    a.refresh_from_db()
    assert a.status == "draft"


# Many-to-many modes


@pytest.fixture
def categories(db):
    return [Category.objects.create(name=name) for name in ("News", "Tech", "Food")]


def test_add_is_the_default(editable, client, categories):
    news, tech, food = categories
    a = Article.objects.create(title="A")
    a.categories.set([news])

    bulk_edit(client, [a], {"categories": [{"id": tech.pk}]})

    assert set(a.categories.all()) == {news, tech}


def test_remove(editable, client, categories):
    news, tech, food = categories
    a = Article.objects.create(title="A")
    a.categories.set([news, tech])

    bulk_edit(client, [a], {"categories": [{"id": tech.pk}]}, {"categories": "remove"})

    assert set(a.categories.all()) == {news}


def test_replace(editable, client, categories):
    news, tech, food = categories
    a = Article.objects.create(title="A")
    a.categories.set([news, tech])

    bulk_edit(client, [a], {"categories": [{"id": food.pk}]}, {"categories": "replace"})

    assert set(a.categories.all()) == {food}


def test_unknown_mode_is_refused(editable, client, categories):
    a = Article.objects.create(title="A")

    response = bulk_edit(
        client, [a], {"categories": [{"id": categories[0].pk}]}, {"categories": "x"}
    )

    assert response.status_code == 400


def test_object_values_keeps_current_items(db, categories):
    news, tech, food = categories
    a = Article.objects.create(title="A")
    a.categories.set([news])

    values = object_values(
        a, {"categories": [{"id": news.pk}, {"id": tech.pk}]}, {"categories": "add"}
    )

    assert values["categories"] == [{"id": str(news.pk)}, {"id": str(tech.pk)}]


# Translated columns


def test_translated_column(client):
    guide = Guide.objects.create(title="Hello")

    with mock.patch.object(GuideAdmin, "bulk_edit", ["title"], create=True):
        response = client.post(
            "/api/content/testapp.guide/bulk",
            {
                "action": "edit",
                "ids": [guide.pk],
                "data": {"values": {"title_nl": "Hallo"}},
            },
            format="json",
        )

    assert response.status_code == 200, response.json()
    guide.refresh_from_db()
    assert guide.title_nl == "Hallo"
    assert guide.title == "Hello"


# Checks


def test_field_errors():
    articles = studio()

    assert bulk_edit_field_error(articles, "status") is None
    assert bulk_edit_field_error(articles, "categories") is None
    assert "primary key" in bulk_edit_field_error(articles, "id")
    assert "not a field" in bulk_edit_field_error(articles, "nope")
    assert "reverse" in bulk_edit_field_error(articles, "review")


def test_publishing_fields_are_refused():
    stories = admin_site._registry[Story]

    assert "publishing" in bulk_edit_field_error(stories, "published_at")
    assert "publishing" in bulk_edit_field_error(stories, "status")


def test_check_reports_bad_names():
    with mock.patch.object(
        ArticleAdmin, "bulk_edit", ["status", "views", "id", "status", 3], create=True
    ):
        errors = bulk_edit_errors(studio())

    assert {check for check, _ in errors} == {"content_studio.E073"}
    messages = [message for _, message in errors]
    assert any(
        "'views', which is not a field the edit page writes" in m for m in messages
    )
    assert any("'id', which is the primary key" in m for m in messages)
    assert any("more than once" in m for m in messages)
    assert any("must be field names" in m for m in messages)


def test_check_not_a_list():
    with mock.patch.object(ArticleAdmin, "bulk_edit", "status", create=True):
        assert bulk_edit_errors(studio()) == [
            (
                "content_studio.E073",
                "ArticleAdmin.bulk_edit must be a list of field names.",
            )
        ]


def test_check_clean_config(editable):
    assert bulk_edit_errors(studio()) == []


def test_edit_in_actions_needs_bulk_edit():
    with mock.patch.object(ArticleAdmin, "actions", ["edit"], create=True):
        errors = bulk_action_errors(studio())

    assert any("sets no bulk_edit fields" in message for _, message in errors)


def test_declared_edit_action_shadows_the_built_in(editable):
    @bulk_action
    def edit(self, request, queryset):
        pass

    with mock.patch.object(ArticleAdmin, "edit", edit, create=True):
        errors = bulk_action_errors(studio())

    assert any("shadows the built-in edit" in message for _, message in errors)


def test_story_studio_unaffected():
    assert bulk_edit_errors(admin_site._registry[Story]) == []
    assert StoryAdmin.bulk_edit == []

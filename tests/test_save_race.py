"""
Two saves of one object at the same moment take turns (a row lock taken
before the object is read), so the second is compared with the first
instead of overwriting it.

The race tests need PostgreSQL (TEST_POSTGRES_HOST=localhost pytest):
SQLite ignores row locks. The others run everywhere.
"""

import threading
import time
from unittest import mock

import pytest
from django.contrib.auth.models import User
from django.db import connection, connections
from django.db.models import Count

from content_studio.viewsets import BaseModelViewSet
from tests.test_conflicts import ARTICLES, api_for, load
from tests.testapp.admin import ArticleAdmin
from tests.testapp.models import Article

postgresql = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="Needs PostgreSQL (row locks)"
)


@pytest.fixture
def users(transactional_db):
    return (
        User.objects.create_superuser(username="ada", password="x"),
        User.objects.create_superuser(username="ben", password="x"),
    )


@pytest.fixture
def article(transactional_db):
    return Article.objects.create(title="Spring sale", body="Ten percent off.")


@pytest.fixture
def slow_reads():
    """
    Each request waits a moment after it read and compared the object,
    so two requests that start together both get there before either
    saves, unless the row lock makes one wait for the other.
    """
    merge = BaseModelViewSet._merge_edit

    def slow_merge(self, request, instance):
        result = merge(self, request, instance)
        time.sleep(0.4)
        return result

    with mock.patch.object(BaseModelViewSet, "_merge_edit", slow_merge):
        yield


def at_once(*requests):
    """Run the requests in threads that start together; their statuses."""
    barrier = threading.Barrier(len(requests))
    results = [None] * len(requests)

    def run(index, request):
        try:
            barrier.wait()
            results[index] = request().status_code
        finally:
            connections.close_all()

    threads = [
        threading.Thread(target=run, args=(i, request))
        for i, request in enumerate(requests)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    return results


def put(user, obj, loaded, changes):
    body = {
        **loaded,
        **changes,
        "__base__": loaded,
        "__changed__": list(changes),
    }
    return lambda: api_for(user).put(f"{ARTICLES}/{obj.pk}", body, format="json")


@postgresql
def test_saving_one_field_at_once_refuses_the_second(users, article, slow_reads):
    ada, ben = users
    ada_loaded, ben_loaded = load(ada, article), load(ben, article)

    statuses = at_once(
        put(ada, article, ada_loaded, {"title": "Summer sale"}),
        put(ben, article, ben_loaded, {"title": "Autumn sale"}),
    )

    assert sorted(statuses) == [200, 409]
    article.refresh_from_db()
    assert article.title in ("Summer sale", "Autumn sale")


@postgresql
def test_saving_other_fields_at_once_keeps_both(users, article, slow_reads):
    ada, ben = users
    ada_loaded, ben_loaded = load(ada, article), load(ben, article)

    statuses = at_once(
        put(ada, article, ada_loaded, {"title": "Summer sale"}),
        put(ben, article, ben_loaded, {"body": "Twenty percent off."}),
    )

    assert statuses == [200, 200]
    article.refresh_from_db()
    assert (article.title, article.body) == ("Summer sale", "Twenty percent off.")


@postgresql
def test_table_edits_at_once_refuse_the_second(users, article):
    ada, ben = users
    serializer = BaseModelViewSet.get_serializer

    def slow_serializer(self, *args, **kwargs):
        result = serializer(self, *args, **kwargs)
        if self.action == "table_edit":
            time.sleep(0.4)
        return result

    def edit(user, title):
        return lambda: api_for(user).post(
            f"{ARTICLES}/{article.pk}/table-edit",
            {"values": {"title": title}, "base": {"title": "Spring sale"}},
            format="json",
        )

    with (
        mock.patch.object(ArticleAdmin, "table_edit", ["title"], create=True),
        mock.patch.object(BaseModelViewSet, "get_serializer", slow_serializer),
    ):
        statuses = at_once(edit(ada, "Summer sale"), edit(ben, "Autumn sale"))

    assert sorted(statuses) == [200, 409]


@pytest.mark.django_db
def test_a_studio_queryset_with_distinct_and_count_still_saves():
    ada = User.objects.create_superuser(username="ada", password="x")
    article = Article.objects.create(title="Spring sale")

    def get_queryset(self, request):
        return (
            Article.objects.annotate(category_count=Count("categories"))
            .filter(title__isnull=False)
            .distinct()
        )

    with mock.patch.object(ArticleAdmin, "get_queryset", get_queryset, create=True):
        loaded = load(ada, article)
        response = put(ada, article, loaded, {"title": "Summer sale"})()

    assert response.status_code == 200, response.content
    article.refresh_from_db()
    assert article.title == "Summer sale"


@pytest.mark.django_db
def test_an_invalid_primary_key_is_not_found():
    ada = User.objects.create_superuser(username="ada", password="x")

    response = api_for(ada).put(
        f"{ARTICLES}/not-a-number", {"title": "x"}, format="json"
    )

    assert response.status_code == 404


@pytest.mark.django_db
def test_a_missing_object_is_not_found():
    ada = User.objects.create_superuser(username="ada", password="x")

    response = api_for(ada).put(f"{ARTICLES}/999999", {"title": "x"}, format="json")

    assert response.status_code == 404


@pytest.mark.django_db(transaction=True)
def test_the_lock_works_with_multi_table_inheritance():
    from django.db import transaction

    from tests.testapp.models import SpecialArticle

    special = SpecialArticle.objects.create(title="Child", note="x")
    viewset = BaseModelViewSet.__new__(BaseModelViewSet)
    viewset._model = SpecialArticle
    viewset.is_singleton = False
    viewset.kwargs = {viewset.lookup_url_kwarg: str(special.pk)}

    with viewset.locked_row():
        assert transaction.get_connection().in_atomic_block
        SpecialArticle.objects.filter(pk=special.pk).update(note="y")

    special.refresh_from_db()
    assert special.note == "y"

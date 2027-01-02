"""
Lists read the thumbnail states of all their rows' files with one cache
call (thumbnails.preloaded()): on a database cache the number of queries
does not grow with the rows.
"""

import io

import pytest
from django.core.cache import caches
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from PIL import Image

from content_studio import thumbnails
from content_studio.admin import ModelStudio
from content_studio.media_library.models import Media
from tests.test_list_queries import list_rows
from tests.testapp.models import Photo

CACHE_TABLE = "thumbnail_test_cache"

SETTINGS = {
    "ADMIN_SITE": "content_studio.admin.admin_site",
    "MEDIA_LIBRARY_MODEL": "content_studio.media_library.models.Media",
    "MEDIA_LIBRARY_FOLDER_MODEL": "content_studio.media_library.models.Folder",
}


@pytest.fixture
def database_cache(db, tmp_path):
    with override_settings(
        MEDIA_ROOT=str(tmp_path),
        CONTENT_STUDIO=SETTINGS,
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.db.DatabaseCache",
                "LOCATION": CACHE_TABLE,
            }
        },
    ):
        call_command("createcachetable", verbosity=0)
        yield caches["default"]


def jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buffer, "JPEG")
    return buffer.getvalue()


def create_photos(count):
    for i in range(count):
        cover = Media.objects.create(
            file=ContentFile(jpeg(), name=f"cover-{i}.jpg"), type="image"
        )
        Photo.objects.create(
            title=f"Photo {i}",
            image=ContentFile(jpeg(), name=f"photo-{i}.jpg"),
            cover=cover,
        )


def cache_queries(queries) -> list:
    return [q["sql"] for q in queries if CACHE_TABLE in q["sql"]]


class PhotoStudio(ModelStudio):
    table_display = ["title", "image", "cover"]


def list_photos():
    with CaptureQueriesContext(connection) as queries:
        data, _count = list_rows(PhotoStudio, Photo)

    return data, cache_queries(queries.captured_queries)


def test_thumbnail_states_cost_a_fixed_number_of_cache_queries(database_cache):
    create_photos(3)
    cold, _ = list_photos()

    # A cold cache still makes the thumbnails.
    assert all(row["image"]["thumbnail"] for row in cold)
    assert all(row["cover"]["thumbnail"] for row in cold)

    few_rows, few = list_photos()
    create_photos(7)
    list_photos()  # makes the new rows' thumbnails
    many_rows, many = list_photos()

    assert len(many_rows) == 10
    assert len(few) == len(many) == 1
    assert [row["image"]["thumbnail"] for row in many_rows[:3]] == [
        row["image"]["thumbnail"] for row in few_rows
    ]


def test_states_found_out_on_a_cold_cache_are_remembered(database_cache):
    create_photos(4)
    list_photos()

    # Written when the list was done: the next list only reads.
    _rows, queries = list_photos()

    assert len(queries) == 1
    assert queries[0].upper().startswith("SELECT")


def test_the_states_do_not_outlive_the_list(database_cache):
    create_photos(1)
    list_photos()
    photo = Photo.objects.get()

    assert thumbnails._batch.get() is None

    # Forgotten in the cache: a later request asks again.
    database_cache.clear()
    with CaptureQueriesContext(connection) as queries:
        thumbnails.get_thumbnail_url(photo.image, "small")

    assert cache_queries(queries.captured_queries)


def test_media_library_list(database_cache):
    from rest_framework.test import APIClient

    from content_studio.token_backends.jwt import create_access_token
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_superuser("admin", "a@x.nl", "x")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")

    def listed():
        with CaptureQueriesContext(connection) as queries:
            response = client.get("/api/media-library/items", {"limit": 100})
        assert response.status_code == 200, response.content
        return response.json(), cache_queries(queries.captured_queries)

    for i in range(3):
        Media.objects.create(file=ContentFile(jpeg(), name=f"m{i}.jpg"), type="image")
    listed()
    _, few = listed()

    for i in range(3, 12):
        Media.objects.create(file=ContentFile(jpeg(), name=f"m{i}.jpg"), type="image")
    listed()
    data, many = listed()

    items = data.get("results", data.get("items", data))
    assert len(items) == 12
    assert all(item["thumbnail"] and item["thumbnail_large"] for item in items)
    assert len(few) == len(many)

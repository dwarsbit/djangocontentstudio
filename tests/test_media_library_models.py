"""
Tests for the built-in media library models and their shipped migration.

The models are installed through the content_studio.media_library app;
its initial migration must create working tables without any project-side
makemigrations step.
"""

import pytest
from django.core.files.base import ContentFile
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder

from content_studio.media_library.models import Folder, Media
from tests.databases import needs_migrations


def test_models_belong_to_the_media_library_app():
    assert Folder._meta.app_label == "content_studio_media_library"
    assert Media._meta.app_label == "content_studio_media_library"


@needs_migrations
@pytest.mark.django_db
def test_migration_applied_and_models_usable():
    """The shipped migration creates the tables, ready to use."""
    applied = {
        (migration.app, migration.name)
        for migration in MigrationRecorder(connection).applied_migrations().values()
    }
    assert ("content_studio_media_library", "0001_initial") in applied

    folder = Folder.objects.create(name="Photographs")
    media = Media(
        file=ContentFile(b"file", name="photo.png"),
        folder=folder,
        type="image",
    )
    media.save()

    assert media.name == "photo"
    assert media.folder == folder


@pytest.fixture
def media_root(tmp_path):
    from django.test import override_settings

    with override_settings(MEDIA_ROOT=str(tmp_path)):
        yield tmp_path


def stored(media):
    return media.file.storage.exists(media.file.name)


@pytest.mark.django_db
def test_deleting_an_item_removes_its_file_from_storage(media_root):
    from django.test import TestCase

    media = Media.objects.create(file=ContentFile(b"file", name="photo.png"))
    name = media.file.name
    assert stored(media)

    with TestCase.captureOnCommitCallbacks(execute=True):
        media.delete()

    assert not media.file.storage.exists(name)


@pytest.mark.django_db
def test_deleting_a_queryset_removes_every_file(media_root):
    from django.test import TestCase

    items = [
        Media.objects.create(file=ContentFile(b"one", name="one.png")),
        Media.objects.create(file=ContentFile(b"two", name="two.png")),
    ]
    names = [media.file.name for media in items]

    with TestCase.captureOnCommitCallbacks(execute=True):
        Media.objects.all().delete()

    assert not any(items[0].file.storage.exists(name) for name in names)


@pytest.mark.django_db
def test_deleting_a_folder_removes_the_files_of_its_items(media_root):
    from django.test import TestCase

    folder = Folder.objects.create(name="Photographs")
    media = Media.objects.create(
        file=ContentFile(b"file", name="photo.png"), folder=folder
    )
    name = media.file.name

    with TestCase.captureOnCommitCallbacks(execute=True):
        folder.delete()

    assert not Media.objects.exists()
    assert not media.file.storage.exists(name)


@pytest.mark.django_db
def test_a_rolled_back_deletion_keeps_the_file(media_root):
    from django.db import transaction
    from django.test import TestCase

    media = Media.objects.create(file=ContentFile(b"file", name="photo.png"))
    pk = media.pk

    class Abort(Exception):
        pass

    with TestCase.captureOnCommitCallbacks(execute=True):
        try:
            with transaction.atomic():
                media.delete()
                raise Abort()
        except Abort:
            pass

    assert Media.objects.filter(pk=pk).exists()
    assert stored(media)


@pytest.mark.django_db
def test_an_item_without_a_file_deletes_quietly(media_root):
    from django.test import TestCase

    media = Media.objects.create(name="empty")

    with TestCase.captureOnCommitCallbacks(execute=True):
        media.delete()

    assert not Media.objects.exists()


def test_stored_names_keep_the_extension_in_lowercase():
    from content_studio.media_library.models import generate_uuid

    name = generate_uuid(None, "Annual Report.PDF")
    stem, extension = name.rsplit(".", 1)

    assert extension == "pdf"
    assert len(stem) == 36
    assert generate_uuid(None, "Annual Report.PDF") != name
    assert generate_uuid(None, "letter.final.docx").endswith(".docx")
    assert generate_uuid(None, "../../photo.JPG").endswith(".jpg")
    assert "/" not in generate_uuid(None, "../../photo.JPG")


@pytest.mark.parametrize(
    "filename",
    [
        "README",  # no extension
        "archive.",  # empty extension
        "page.html",  # a type a browser runs
        "drawing.svg",
        "notes.verylongextension",  # longer than 10 characters
        "photo.jp g",  # odd characters
        "photo.jpé",
        "",
    ],
)
def test_stored_names_leave_off_unusable_extensions(filename):
    from content_studio.media_library.models import generate_uuid

    assert "." not in generate_uuid(None, filename)


@pytest.mark.django_db
def test_an_uploaded_file_is_stored_with_its_extension(media_root):
    media = Media.objects.create(file=ContentFile(b"%PDF-1.4", name="Report.PDF"))

    assert media.file.name.endswith(".pdf")
    assert media.name == "Report"
    assert stored(media)


@pytest.mark.django_db
def test_files_stored_without_an_extension_keep_working(media_root):
    """Earlier versions stored files under a bare UUID."""
    (media_root / "ec1eac6b-2d3c-4d0a-9d0e-4c1f0b8c7a11").write_bytes(b"file")
    media = Media.objects.create(
        file="ec1eac6b-2d3c-4d0a-9d0e-4c1f0b8c7a11", name="Report"
    )
    media.refresh_from_db()

    assert media.file.name == "ec1eac6b-2d3c-4d0a-9d0e-4c1f0b8c7a11"
    assert media.file.read() == b"file"

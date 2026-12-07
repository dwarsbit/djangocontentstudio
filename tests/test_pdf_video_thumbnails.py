"""
Tests for the thumbnails and metadata of media library PDFs (first page,
pypdfium2) and videos (a frame, ffmpeg): made by a task after the save,
the icon (no thumbnail) until then or without the tools, and the
fences around ffmpeg.
"""

import io
import shutil
import subprocess
import sys

import pytest
from django.core.cache import cache
from django.core.files.base import ContentFile, File
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import override_settings
from PIL import Image

from content_studio.admin import admin_site
from content_studio.checks import check_content_studio
from content_studio.media_library import renderers
from content_studio.media_library.models import Media
from content_studio.thumbnails import SIZES, thumbnail_name

from django.contrib.auth import models as auth_models

from test_thumbnails import SETTINGS, media_client

pypdfium2 = pytest.importorskip("pypdfium2")

needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="ffmpeg is not installed",
)


@pytest.fixture(autouse=True)
def media_root(tmp_path):
    cache.clear()

    with override_settings(MEDIA_ROOT=str(tmp_path), CONTENT_STUDIO=SETTINGS):
        yield tmp_path

    cache.clear()


def pdf_bytes(pages=2, width=595, height=842):
    pdf = pypdfium2.PdfDocument.new()

    for _ in range(pages):
        pdf.new_page(width, height)

    buffer = io.BytesIO()
    pdf.save(buffer)
    pdf.close()

    return buffer.getvalue()


def video_bytes(tmp_path, duration=2, size="320x240", name="clip.mp4"):
    path = tmp_path / f"source-{duration}-{name}"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration={duration}:size={size}:rate=10",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )

    return path.read_bytes()


def make_superuser():
    user = auth_models.User.objects.filter(username="admin").first()

    return user or auth_models.User.objects.create_superuser(
        username="admin", password="x"
    )


def upload(name, content, type, capture):
    with capture(execute=True):
        response = media_client(make_superuser()).post(
            "/api/media-library/items",
            # The admin sends the file's name, extension and all.
            {"type": type, "name": name, "file": SimpleUploadedFile(name, content)},
            format="multipart",
        )

    assert response.status_code == 201, response.content

    return Media.objects.get(), response.json()


def stored(media_root, item, size):
    return media_root / thumbnail_name(item.file.name, size)


def get_item(item):
    return (
        media_client(make_superuser()).get(f"/api/media-library/items/{item.pk}").json()
    )


# PDFs.


@pytest.mark.django_db
def test_upload_makes_the_thumbnails_of_a_pdf(
    media_root, django_capture_on_commit_callbacks
):
    item, _ = upload(
        "manual.pdf", pdf_bytes(), "file", django_capture_on_commit_callbacks
    )

    with Image.open(stored(media_root, item, "large")) as image:
        assert image.format == "WEBP"
        assert image.size == (1131, 1600)

    with Image.open(stored(media_root, item, "small")) as image:
        assert max(image.size) == 480

    data = get_item(item)
    assert data["thumbnail"].endswith(stored(media_root, item, "small").name)
    assert data["thumbnail_large"].endswith(stored(media_root, item, "large").name)


@pytest.mark.django_db
def test_upload_stores_the_page_count(media_root, django_capture_on_commit_callbacks):
    item, _ = upload(
        "manual.pdf", pdf_bytes(pages=3), "file", django_capture_on_commit_callbacks
    )

    assert item.metadata == {"pages": 3}


@pytest.mark.django_db
def test_a_pdf_without_a_thumbnail_yet_shows_its_icon(media_root):
    # Saved, but its task has not run (it runs once the save commits).
    item = Media.objects.create(
        file=ContentFile(pdf_bytes(), name="manual.pdf"),
        name="manual.pdf",
        type="file",
    )

    assert admin_site.get_thumbnail(item) is None
    assert not (media_root / "content_studio").exists()


@pytest.mark.django_db
def test_a_pdf_is_known_by_its_name_or_page_count():
    by_name = Media(file="0b1c", name="Report.PDF", type="file")
    by_pages = Media(file="0b1c", name="report", type="file", metadata={"pages": 1})
    other = Media(file="0b1c", name="report.zip", type="file")

    assert renderers.item_kind(by_name) == "pdf"
    assert renderers.item_kind(by_pages) == "pdf"
    assert renderers.item_kind(other) is None
    assert renderers.item_kind(Media(file="0b1c", type="audio")) is None


@pytest.mark.django_db
def test_no_pdf_thumbnails_without_pypdfium2(
    media_root, monkeypatch, django_capture_on_commit_callbacks
):
    monkeypatch.setitem(sys.modules, "pypdfium2", None)

    item, data = upload(
        "manual.pdf", pdf_bytes(), "file", django_capture_on_commit_callbacks
    )

    assert data["thumbnail"] is None
    assert item.metadata == {}
    assert not (media_root / "content_studio").exists()


@pytest.mark.django_db
def test_a_broken_pdf_shows_its_icon(
    media_root, django_capture_on_commit_callbacks, caplog
):
    item, _ = upload(
        "manual.pdf", b"%PDF-1.4 broken", "file", django_capture_on_commit_callbacks
    )

    assert "Could not make the thumbnails" in caplog.text
    assert admin_site.get_thumbnail(item) is None


@pytest.mark.django_db
def test_deleting_a_pdf_deletes_its_thumbnails(
    media_root, django_capture_on_commit_callbacks
):
    item, _ = upload(
        "manual.pdf", pdf_bytes(), "file", django_capture_on_commit_callbacks
    )
    paths = [stored(media_root, item, size) for size in SIZES]
    assert all(path.exists() for path in paths)

    with django_capture_on_commit_callbacks(execute=True):
        item.delete()

    assert not any(path.exists() for path in paths)


@pytest.mark.django_db
def test_replacing_a_pdf_makes_new_thumbnails(
    media_root, django_capture_on_commit_callbacks
):
    item, _ = upload(
        "manual.pdf", pdf_bytes(), "file", django_capture_on_commit_callbacks
    )
    old = [stored(media_root, item, size) for size in SIZES]

    with django_capture_on_commit_callbacks(execute=True):
        response = media_client(make_superuser()).patch(
            f"/api/media-library/items/{item.pk}",
            {"file": SimpleUploadedFile("landscape.pdf", pdf_bytes(1, 842, 595))},
            format="multipart",
        )

    assert response.status_code == 200, response.content
    item.refresh_from_db()
    assert not any(path.exists() for path in old)

    with Image.open(stored(media_root, item, "large")) as image:
        assert image.size == (1600, 1131)


@pytest.mark.django_db
def test_a_related_pdf_carries_its_thumbnail(
    media_root, django_capture_on_commit_callbacks
):
    from content_studio.serializers import represent_related

    item, _ = upload(
        "manual.pdf", pdf_bytes(), "file", django_capture_on_commit_callbacks
    )

    data = represent_related(item, None)

    assert data["thumbnail"].endswith(stored(media_root, item, "small").name)


# Videos.


@needs_ffmpeg
@pytest.mark.django_db
def test_upload_makes_the_thumbnails_of_a_video(
    media_root, tmp_path, django_capture_on_commit_callbacks
):
    item, _ = upload(
        "clip.mp4",
        video_bytes(tmp_path),
        "video",
        django_capture_on_commit_callbacks,
    )

    with Image.open(stored(media_root, item, "large")) as image:
        assert image.format == "WEBP"
        # Never scaled up.
        assert image.size == (320, 240)

    assert get_item(item)["thumbnail"].endswith(stored(media_root, item, "small").name)


@needs_ffmpeg
@pytest.mark.django_db
def test_upload_stores_the_video_size_and_duration(
    media_root, tmp_path, django_capture_on_commit_callbacks
):
    item, _ = upload(
        "clip.mp4",
        video_bytes(tmp_path, duration=2, size="640x360"),
        "video",
        django_capture_on_commit_callbacks,
    )

    assert item.metadata == {"width": 640, "height": 360, "duration": 2.0}


@needs_ffmpeg
def test_a_video_shorter_than_a_second_uses_its_first_frame(tmp_path):
    content = video_bytes(tmp_path, duration=0.3, name="short.webm")

    image = renderers.render_video_frame(File(io.BytesIO(content), name="short.webm"))

    assert image.size == (320, 240)


@needs_ffmpeg
def test_a_large_frame_is_scaled_to_fit(tmp_path):
    content = video_bytes(tmp_path, duration=1.5, size="3200x1800")

    image = renderers.render_video_frame(File(io.BytesIO(content), name="big.mp4"))

    assert image.size == (1600, 900)


@needs_ffmpeg
def test_a_playlist_posing_as_a_video_is_not_read(tmp_path):
    # An HLS playlist would make ffmpeg open the files it lists.
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    playlist = (
        "#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:0\n#EXTINF:10.0,\n"
        f"file://{secret}\n#EXT-X-ENDLIST\n"
    ).encode()

    with pytest.raises(RuntimeError):
        renderers.render_video_frame(File(io.BytesIO(playlist), name="clip.mp4"))

    assert renderers.read_video_metadata(File(io.BytesIO(playlist), name="a.mp4")) == {}


@needs_ffmpeg
def test_ffmpeg_gets_whitelists_and_a_timeout(tmp_path, monkeypatch):
    calls = []
    real_run = subprocess.run

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return real_run(command, **kwargs)

    monkeypatch.setattr(renderers.subprocess, "run", run)
    content = video_bytes(tmp_path)

    renderers.render_video_frame(File(io.BytesIO(content), name="clip.mp4"))

    command, kwargs = calls[-1]
    assert command[command.index("-protocol_whitelist") + 1] == "file"
    assert "hls" not in command[command.index("-format_whitelist") + 1]
    assert kwargs["timeout"] == renderers.FFMPEG_TIMEOUT
    assert "shell" not in kwargs


def test_remote_storage_is_read_by_url():
    class RemoteStorage:
        def path(self, name):
            raise NotImplementedError

        def url(self, name):
            return f"https://bucket.example.com/{name}?signature=x"

    file = File(io.BytesIO(b""), name="0b1c")
    file.storage = RemoteStorage()

    with renderers.video_input(file) as (source, protocols):
        assert source == "https://bucket.example.com/0b1c?signature=x"
        assert "https" in protocols.split(",")


@pytest.mark.django_db
def test_no_video_thumbnails_without_ffmpeg(
    media_root, django_capture_on_commit_callbacks
):
    with override_settings(CONTENT_STUDIO={**SETTINGS, "FFMPEG_BINARY": None}):
        item, data = upload(
            "clip.mp4", b"not read", "video", django_capture_on_commit_callbacks
        )

        assert data["thumbnail"] is None
        assert item.metadata == {}

    assert not (media_root / "content_studio").exists()


def check_ids():
    return [message.id for message in check_content_studio()]


def test_check_reports_an_ffmpeg_that_cannot_be_found():
    with override_settings(
        CONTENT_STUDIO={**SETTINGS, "FFMPEG_BINARY": "/opt/missing/ffmpeg"}
    ):
        assert "content_studio.W047" in check_ids()


def test_check_accepts_the_default_or_no_ffmpeg(monkeypatch):
    monkeypatch.setattr(renderers.shutil, "which", lambda name: None)

    assert "content_studio.W047" not in check_ids()

    with override_settings(CONTENT_STUDIO={**SETTINGS, "FFMPEG_BINARY": None}):
        assert "content_studio.W047" not in check_ids()


# The command.


def run_command(*args):
    out, err = io.StringIO(), io.StringIO()
    call_command("content_studio_thumbnails", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


@pytest.mark.django_db
def test_command_makes_pdf_thumbnails(media_root):
    item = Media.objects.create(
        file=ContentFile(pdf_bytes(), name="manual.pdf"),
        name="manual.pdf",
        type="file",
    )
    Media.objects.create(
        file=ContentFile(b"PK", name="notes.zip"), name="notes.zip", type="file"
    )

    out, _ = run_command("--type", "pdf")

    assert "Checked 1 file(s) and made 2 thumbnail(s)." in out
    assert all(stored(media_root, item, size).exists() for size in SIZES)
    assert admin_site.get_thumbnail(item).endswith(
        stored(media_root, item, "small").name
    )


def test_command_needs_ffmpeg_for_videos():
    with override_settings(CONTENT_STUDIO={**SETTINGS, "FFMPEG_BINARY": None}):
        with pytest.raises(CommandError, match="ffmpeg"):
            run_command("--type", "video")


@pytest.mark.django_db
def test_command_skips_what_it_cannot_make():
    with override_settings(CONTENT_STUDIO={**SETTINGS, "FFMPEG_BINARY": None}):
        out, _ = run_command()

    assert "Skipping video files" in out

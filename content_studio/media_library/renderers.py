"""
Pictures and metadata of media library files that are not images: the
first page of a PDF (with pypdfium2, the [pdf] extra) and a frame of a
video (with the ffmpeg program, FFMPEG_BINARY). The thumbnails module
turns the picture into the same WebP thumbnails images get.

Uploaded files are untrusted: ffmpeg and ffprobe run without a shell,
with a timeout, reading only the protocols and container formats listed
here. The format list keeps out playlists (HLS, concat) that would make
ffmpeg open other files.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile

from content_studio.settings import cs_settings

# The side (in pixels) a page or frame is rendered to fit: the largest
# thumbnail.
RENDER_BOX = 1600

# Where in a video its thumbnail is taken from, in seconds; shorter
# videos use their first frame.
VIDEO_FRAME_AT = 1

# How long ffmpeg and ffprobe may take, in seconds.
FFMPEG_TIMEOUT = 15

# The container formats (ffmpeg demuxers) a video may be read as.
VIDEO_FORMATS = (
    "mov",  # mov, mp4, m4a, 3gp, 3g2, mj2
    "matroska",  # mkv, webm
    "avi",
    "asf",  # wmv
    "flv",
    "mpeg",
    "mpegts",
    "mpegvideo",
    "ogg",
    "m4v",
    "h264",
    "hevc",
)


def media_kind(name: str | None, type: str | None) -> str | None:
    """
    What a media file's thumbnail is made from: "image", "pdf", "video",
    or None when it gets none (audio, other files).
    """
    if type == "image":
        return "image"

    if type == "video":
        return "video"

    if name and name.lower().endswith(".pdf"):
        return "pdf"

    return None


def item_kind(item) -> str | None:
    """
    media_kind of a media item. Its stored file name may have no
    extension (the built-in media model stored files under a bare UUID
    before 1.42.1), so a PDF
    is also known by the item's name or its page count in metadata.
    """
    from .metadata import get_metadata_attr

    file = getattr(item, "file", None)

    if not file or not file.name:
        return None

    kind = media_kind(file.name, getattr(item, "type", None))

    if kind or getattr(item, "type", None) != "file":
        return kind

    if media_kind(getattr(item, "name", None), None):
        return "pdf"

    attr = get_metadata_attr()
    metadata = getattr(item, attr, None) if attr else None

    if isinstance(metadata, dict) and "pages" in metadata:
        return "pdf"

    return None


def pillow_available() -> bool:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False

    return True


def pdfium_available() -> bool:
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return False

    return True


def ffmpeg_path() -> str | None:
    """The ffmpeg program FFMPEG_BINARY names, or None when not found."""
    binary = cs_settings.FFMPEG_BINARY

    return shutil.which(binary) if binary else None


def ffprobe_path() -> str | None:
    """
    The ffprobe program: next to ffmpeg when FFMPEG_BINARY is a path,
    otherwise on PATH. None when not found.
    """
    ffmpeg = ffmpeg_path()

    if not ffmpeg:
        return None

    folder, name = os.path.split(ffmpeg)
    beside = os.path.join(folder, name.replace("ffmpeg", "ffprobe"))

    if beside != ffmpeg and os.access(beside, os.X_OK):
        return beside

    return shutil.which("ffprobe")


def can_render(kind: str | None) -> bool:
    """Whether a picture of this kind of file can be made here."""
    if kind == "image":
        return pillow_available()

    if kind == "pdf":
        return pillow_available() and pdfium_available()

    if kind == "video":
        return pillow_available() and bool(ffmpeg_path())

    return False


# Reading files.


def _local_path(file) -> str | None:
    """The file's path on this machine, when it has one."""
    if hasattr(file, "temporary_file_path"):
        return file.temporary_file_path()

    storage = getattr(file, "storage", None)

    if storage is not None:
        try:
            path = storage.path(file.name)
        except (NotImplementedError, AttributeError, ValueError):
            return None

        return path if os.path.isfile(path) else None

    return None


def _remote_url(file) -> str | None:
    """An http(s) URL the file can be read from (remote storage)."""
    storage = getattr(file, "storage", None)

    if storage is None:
        return None

    try:
        url = storage.url(file.name)
    except Exception:
        return None

    return url if url.startswith(("https://", "http://")) else None


def _read_all(file) -> bytes:
    """The file's content, keeping its position."""
    position = file.tell() if hasattr(file, "tell") else None

    try:
        if hasattr(file, "seek"):
            file.seek(0)
        elif hasattr(file, "open"):
            file.open("rb")

        return file.read()
    finally:
        if position is not None:
            file.seek(position)


@contextlib.contextmanager
def video_input(file):
    """
    What ffmpeg reads the file from, as (input, protocols): its path, the
    URL of a remote storage (ffmpeg then reads only the parts it needs),
    or a temporary copy.
    """
    path = _local_path(file)

    if path:
        yield path, "file"
        return

    url = _remote_url(file)

    if url:
        yield url, "file,http,https,tcp,tls,crypto"
        return

    suffix = os.path.splitext(getattr(file, "name", "") or "")[1]

    with tempfile.NamedTemporaryFile(suffix=suffix) as copy:
        copy.write(_read_all(file))
        copy.flush()
        yield copy.name, "file"


def _input_options(protocols: str) -> list[str]:
    return [
        "-protocol_whitelist",
        protocols,
        "-format_whitelist",
        ",".join(VIDEO_FORMATS),
    ]


def _run(command: list[str]) -> bytes:
    """Run ffmpeg or ffprobe; its output, or an error when it failed."""
    result = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=FFMPEG_TIMEOUT,
        check=False,
    )

    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip().splitlines()
        raise RuntimeError(message[-1] if message else "ffmpeg failed")

    return result.stdout


# Pictures.


def render_pdf_page(file):
    """The first page of a PDF as a Pillow image fitting RENDER_BOX."""
    import pypdfium2

    source = _local_path(file) or _read_all(file)
    pdf = pypdfium2.PdfDocument(source)

    try:
        if len(pdf) == 0:
            raise ValueError("The PDF has no pages.")

        page = pdf[0]

        try:
            width, height = page.get_size()
            scale = RENDER_BOX / max(width, height, 1)
            bitmap = page.render(scale=scale)

            try:
                return bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        pdf.close()


def _frame(ffmpeg, source, protocols, at) -> bytes:
    seek = ["-ss", str(at)] if at else []

    return _run(
        [
            ffmpeg,
            "-nostdin",
            "-v",
            "error",
            *_input_options(protocols),
            *seek,
            "-i",
            source,
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-vf",
            f"scale='min({RENDER_BOX},iw)':'min({RENDER_BOX},ih)'"
            ":force_original_aspect_ratio=decrease",
            "-f",
            "image2pipe",
            "-c:v",
            "png",
            "-",
        ]
    )


def render_video_frame(file):
    """
    The frame VIDEO_FRAME_AT seconds into a video (its first frame when
    it is shorter) as a Pillow image fitting RENDER_BOX.
    """
    from PIL import Image

    ffmpeg = ffmpeg_path()

    if not ffmpeg:
        raise RuntimeError(f"ffmpeg not found ({cs_settings.FFMPEG_BINARY!r}).")

    with video_input(file) as (source, protocols):
        content = _frame(ffmpeg, source, protocols, VIDEO_FRAME_AT)

        if not content:
            content = _frame(ffmpeg, source, protocols, 0)

    if not content:
        raise ValueError("The video has no frames.")

    image = Image.open(io.BytesIO(content))
    image.load()

    return image


def render_source(file, kind: str):
    """
    The picture a thumbnail is made from: a Pillow image for PDFs and
    videos, the file itself for images.
    """
    if kind == "pdf":
        return render_pdf_page(file)

    if kind == "video":
        return render_video_frame(file)

    return file


# Metadata.


def read_pdf_metadata(file) -> dict:
    """A PDF's number of pages; empty when pypdfium2 cannot read it."""
    try:
        import pypdfium2
    except ImportError:
        return {}

    try:
        pdf = pypdfium2.PdfDocument(_local_path(file) or _read_all(file))
    except Exception:
        return {}

    try:
        return {"pages": len(pdf)}
    finally:
        pdf.close()


def _rotation(stream) -> int:
    for entry in stream.get("side_data_list") or []:
        if "rotation" in entry:
            return int(entry["rotation"])

    return int((stream.get("tags") or {}).get("rotate", 0) or 0)


def read_video_metadata(file) -> dict:
    """
    A video's width and height as it plays (after its rotation) and its
    duration in seconds, read with ffprobe; empty when ffprobe is not
    found or cannot read it.
    """
    ffprobe = ffprobe_path()

    if not ffprobe:
        return {}

    try:
        with video_input(file) as (source, protocols):
            output = _run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    *_input_options(protocols),
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height:stream_side_data=rotation"
                    ":stream_tags=rotate:format=duration",
                    "-of",
                    "json",
                    source,
                ]
            )
        data = json.loads(output or b"{}")
    except Exception:
        return {}

    metadata = {}
    streams = data.get("streams") or []

    if streams and streams[0].get("width") and streams[0].get("height"):
        width, height = int(streams[0]["width"]), int(streams[0]["height"])

        if abs(_rotation(streams[0])) % 180 == 90:
            width, height = height, width

        metadata.update(width=width, height=height)

    try:
        duration = float((data.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        duration = None

    if duration is not None and duration >= 0:
        metadata["duration"] = round(duration, 2)

    return metadata

"""
Thumbnails of media library images, PDFs and videos, made with Pillow
(the [images] extra). A PDF's is made from its first page (pypdfium2,
the [pdf] extra), a video's from a frame (the ffmpeg program); see
media_library/renderers.py.

A thumbnail is a WebP version of the picture scaled down to fit a
square box ("small" for grids, pickers and list rows; "large" for the
cover image widget, the details sheet, cropping and the focal point).
It is saved in the file's own storage under THUMBNAIL_FOLDER, named
after the file name and the size, so replacing the file gives new
thumbnails.

An image's thumbnails are made when first asked for (the upload
response asks for both). A PDF's or video's take longer: a Django task
makes them after the item is saved, and until then the item has none.
Either way they are remembered in the THUMBNAIL_CACHE cache, so
listing a folder does not check the storage for every item. A list
reads the states of all its files at once (preloaded()), so it does
not ask the cache for every row either.
"""

import contextlib
import contextvars
import hashlib
import io
import logging

from django.core.cache import caches
from django.core.files.base import ContentFile

from content_studio.settings import cs_settings

logger = logging.getLogger(__name__)

# The box (in pixels) each size fits in.
SIZES = {
    "small": 480,
    "large": 1600,
}

WEBP_QUALITY = 82

CACHE_PREFIX = "content_studio:thumbnail:"
# A thumbnail that exists is remembered for a day; one that could not be
# made (an unreadable image) for an hour, so it is not tried on every
# request.
CACHE_TIMEOUT = 24 * 60 * 60
FAILED_CACHE_TIMEOUT = 60 * 60
FAILED = "failed"
# A PDF's or video's thumbnail not made yet (its task has not run): asked
# for again after a minute, without checking the storage meanwhile.
MISSING = "missing"
MISSING_CACHE_TIMEOUT = 60

# The kinds of file whose thumbnails a task makes after a save, rather
# than the request that first asks for them.
TASK_KINDS = ("pdf", "video")


def get_cache():
    return caches[cs_settings.THUMBNAIL_CACHE]


class _Batch:
    """
    The thumbnail states a list read at once, and those it found out
    while serializing, written at once when it is done.
    """

    def __init__(self):
        # Cache key -> state; None: asked, not in the cache.
        self.states: dict = {}
        # Timeout -> {cache key: state}
        self.writes: dict = {}


_batch: contextvars.ContextVar = contextvars.ContextVar(
    "content_studio_thumbnails", default=None
)


def _read(cache, key: str):
    batch = _batch.get()

    if batch is not None and key in batch.states:
        return batch.states[key]

    return cache.get(key)


def _write(cache, key: str, state, timeout: int) -> None:
    batch = _batch.get()

    if batch is None:
        cache.set(key, state, timeout)
        return

    batch.states[key] = state

    for pending in batch.writes.values():
        pending.pop(key, None)

    batch.writes.setdefault(timeout, {})[key] = state


def _forget(cache, key: str) -> None:
    batch = _batch.get()

    if batch is not None:
        batch.states.pop(key, None)

        for pending in batch.writes.values():
            pending.pop(key, None)

    cache.delete(key)


def _flush(batch: _Batch) -> None:
    cache = get_cache()

    for timeout, states in batch.writes.items():
        if not states:
            continue

        try:
            cache.set_many(states, timeout)
        except Exception:
            logger.warning("Could not remember thumbnail states.", exc_info=True)


def files_of(instances) -> list:
    """
    The files a list of model instances may show thumbnails of: their
    own file fields, and those of their loaded forward relations (such
    as a media library item picked in a foreign key) and prefetched
    objects. Nothing is read from the database.
    """
    from django.db import models

    files = []

    def add(obj):
        for field in obj._meta.concrete_fields:
            if isinstance(field, models.FileField):
                files.append(getattr(obj, field.name))

    for obj in instances:
        if not isinstance(obj, models.Model):
            continue

        add(obj)

        for field in obj._meta.concrete_fields:
            if (
                field.is_relation
                and (field.many_to_one or field.one_to_one)
                and field.is_cached(obj)
            ):
                related = field.get_cached_value(obj)

                if related is not None:
                    add(related)

        for related_objects in getattr(obj, "_prefetched_objects_cache", {}).values():
            for related in related_objects:
                if isinstance(related, models.Model):
                    add(related)

    return files


@contextlib.contextmanager
def preloaded(files, sizes=("small",)):
    """
    Read the thumbnail states of the files in the given sizes with one
    cache call, for get_thumbnail_url() in the block; states found out
    meanwhile are written together at its end. A block inside another
    adds to the outer one's states.
    """
    outer = _batch.get()
    batch = outer if outer is not None else _Batch()
    keys = []

    for file in files:
        if not file or not getattr(file, "name", None):
            continue

        for size in sizes:
            name = thumbnail_name(file.name, size)

            if name is None:
                break

            key = _cache_key(file.storage, name)

            if key not in batch.states and key not in keys:
                keys.append(key)

    if keys:
        try:
            found = get_cache().get_many(keys)
        except Exception:
            # Asked one by one then, as without the batch.
            logger.warning("Could not read thumbnail states.", exc_info=True)
        else:
            for key in keys:
                batch.states[key] = found.get(key)

    if outer is not None:
        yield
        return

    token = _batch.set(batch)

    try:
        yield
    finally:
        _batch.reset(token)
        _flush(batch)


def pillow_available() -> bool:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False

    return True


def thumbnails_available(kind: str | None = "image") -> bool:
    """Whether thumbnails of this kind of file ("image", "pdf", "video") are made."""
    from .media_library.renderers import can_render

    return bool(cs_settings.THUMBNAIL_FOLDER) and can_render(kind)


def thumbnail_name(file_name: str, size: str) -> str | None:
    """The storage name of a file's thumbnail; None when turned off."""
    if size not in SIZES:
        raise ValueError(
            f"Unknown thumbnail size {size!r}: use one of {', '.join(SIZES)}."
        )

    folder = cs_settings.THUMBNAIL_FOLDER

    if not folder:
        return None

    digest = hashlib.sha256(file_name.encode()).hexdigest()[:32]

    return f"{folder.strip('/')}/{digest}-{size}.webp"


def _cache_key(storage, name: str) -> str:
    # The storage is part of the key: two storages can hold the same name.
    storage_id = f"{type(storage).__module__}.{type(storage).__qualname__}"
    location = str(getattr(storage, "location", "") or "")
    digest = hashlib.sha256(f"{storage_id}:{location}:{name}".encode()).hexdigest()

    return CACHE_PREFIX + digest


def render_thumbnail(source, box: int) -> bytes:
    """A WebP of the image in source, scaled down to fit box x box."""
    content, _, _, _ = render_image(source, width=box, height=box)

    return content


# The Pillow format and file extension of each output format.
OUTPUT_FORMATS = {
    "webp": ("WEBP", "webp"),
    "jpeg": ("JPEG", "jpg"),
    "png": ("PNG", "png"),
}


def output_format(image_format: str, source_format: str | None) -> tuple[str, str]:
    """
    The Pillow format and extension to save in: "original" keeps the
    source's format when it is one of OUTPUT_FORMATS, and is WebP
    otherwise.
    """
    if image_format == "original":
        for pillow_format, extension in OUTPUT_FORMATS.values():
            if pillow_format == source_format:
                return pillow_format, extension

        return OUTPUT_FORMATS["webp"]

    return OUTPUT_FORMATS[image_format]


def _cover_box(size, target, focal_point):
    """
    The largest box with the target's aspect ratio inside an image of the
    given size, centred on the focal point (percentages; the centre when
    None) as far as the image's edges allow.
    """
    width, height = size
    ratio = target[0] / target[1]

    if width / height > ratio:
        box_width, box_height = height * ratio, height
    else:
        box_width, box_height = width, width / ratio

    x, y = (focal_point or {}).get("x", 50), (focal_point or {}).get("y", 50)
    left = min(max(width * x / 100 - box_width / 2, 0), width - box_width)
    top = min(max(height * y / 100 - box_height / 2, 0), height - box_height)

    return left, top, left + box_width, top + box_height


def render_image(
    source,
    width: int | None = None,
    height: int | None = None,
    fit: str = "contain",
    focal_point: dict | None = None,
    image_format: str = "webp",
    quality: int = WEBP_QUALITY,
    upscale: bool = False,
) -> tuple[bytes, int, int, str]:
    """
    The image in source (a file, or a Pillow image) resized, as
    (content, width, height, extension).

    "contain" scales the image to fit inside width x height (a missing
    side is free). "cover" fills width x height exactly, cut around the
    focal point; without upscale, a source smaller than the box gives a
    smaller image of the same shape. image_format is "webp", "jpeg",
    "png" or "original". Animated images keep their first frame.
    """
    from PIL import Image, ImageOps

    resample = Image.Resampling.LANCZOS

    opened = (
        contextlib.nullcontext(source)
        if isinstance(source, Image.Image)
        else Image.open(source)
    )

    with opened as image:
        source_format = image.format
        pillow_format, extension = output_format(image_format, source_format)

        # Lets JPEG decode at a lower resolution: much faster for photos.
        # Only for contain: the cover box is computed on the full size.
        # Square, as the EXIF orientation may still swap the sides.
        if fit == "contain":
            side = max(width or 0, height or 0)
            image.draft(image.mode, (side, side))

        image = ImageOps.exif_transpose(image)
        source_width, source_height = image.size

        if fit == "cover":
            box = _cover_box(image.size, (width, height), focal_point)
            box_width = box[2] - box[0]
            scale = width / box_width

            if not upscale:
                scale = min(scale, 1)

            size = (
                max(round(box_width * scale), 1),
                max(round((box[3] - box[1]) * scale), 1),
            )
            image = image.resize(size, resample, box=box)
        else:
            scales = []

            if width:
                scales.append(width / source_width)

            if height:
                scales.append(height / source_height)

            scale = min(scales)

            if not upscale:
                scale = min(scale, 1)

            size = (
                max(round(source_width * scale), 1),
                max(round(source_height * scale), 1),
            )

            if size != image.size:
                image = image.resize(size, resample)

        transparent = image.mode in ("RGBA", "LA", "PA") or (
            "transparency" in image.info
        )

        if pillow_format == "JPEG":
            image = image.convert("RGB")
        elif image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA" if transparent else "RGB")

        options = {}

        if pillow_format == "WEBP":
            options = {"quality": quality, "method": 4}
        elif pillow_format == "JPEG":
            options = {"quality": quality, "optimize": True}
        elif pillow_format == "PNG":
            options = {"optimize": True}

        buffer = io.BytesIO()
        image.save(buffer, pillow_format, **options)

    return buffer.getvalue(), image.width, image.height, extension


def make_thumbnail(
    file, size: str, force: bool = False, kind: str = "image", source=None
) -> bool:
    """
    Save the file's thumbnail of the given size in its storage, unless it
    exists (or force is set), and remember it in the cache. kind is the
    file's ("image", "pdf" or "video"); source, a picture already made
    of it (a Pillow image), saves making it again. True when it was
    made; False when it existed or thumbnails are off. Errors reading
    the file or saving the thumbnail are raised.
    """
    name = thumbnail_name(file.name, size)

    if not name or not thumbnails_available(kind):
        return False

    storage = file.storage
    made = force or not storage.exists(name)

    if made:
        if source is not None:
            content = render_thumbnail(source, SIZES[size])
        elif kind == "image":
            with storage.open(file.name, "rb") as opened:
                content = render_thumbnail(opened, SIZES[size])
        else:
            from .media_library.renderers import render_source

            content = render_thumbnail(render_source(file, kind), SIZES[size])

        if force:
            storage.delete(name)

        saved = storage.save(name, ContentFile(content))

        # Made at the same time elsewhere: the storage gave this one
        # another name, which nothing points to.
        if saved != name:
            storage.delete(saved)

    _write(get_cache(), _cache_key(storage, name), True, CACHE_TIMEOUT)

    return made


def make_thumbnails(file, kind: str = "image", force: bool = False) -> int:
    """
    Make the file's thumbnails that are missing (every one with force),
    making its picture once. The number made; errors are raised.
    """
    from .media_library.renderers import render_source

    if not file or not file.name or not thumbnails_available(kind):
        return 0

    storage = file.storage
    missing = [
        size
        for size in SIZES
        if force or not storage.exists(thumbnail_name(file.name, size))
    ]
    source = render_source(file, kind) if missing and kind != "image" else None
    made = 0

    for size in SIZES:
        if size in missing:
            made += make_thumbnail(file, size, force=force, kind=kind, source=source)
        else:
            name = thumbnail_name(file.name, size)
            _write(get_cache(), _cache_key(storage, name), True, CACHE_TIMEOUT)

    return made


def mark_failed(file) -> None:
    """Remember that the file's thumbnails cannot be made, for a while."""
    for size in SIZES:
        name = thumbnail_name(file.name, size)

        if name:
            _write(
                get_cache(),
                _cache_key(file.storage, name),
                FAILED,
                FAILED_CACHE_TIMEOUT,
            )


def has_thumbnails(file) -> bool:
    """Whether the cache knows the file's thumbnails exist."""
    if not file or not file.name:
        return False

    cache = get_cache()

    for size in SIZES:
        name = thumbnail_name(file.name, size)

        if not name or _read(cache, _cache_key(file.storage, name)) is not True:
            return False

    return True


def get_thumbnail_url(file, size: str = "small", kind: str = "image") -> str | None:
    """
    The URL of the file's thumbnail. An image's is made first when
    missing; a PDF's or video's only when its task made it. None when
    thumbnails are off (no Pillow or no THUMBNAIL_FOLDER, no pypdfium2
    or ffmpeg), not made yet, or the file cannot be read: the caller
    then shows the file itself or its icon.
    """
    if not file or not file.name:
        return None

    name = thumbnail_name(file.name, size)

    if not name or not thumbnails_available(kind):
        return None

    storage = file.storage
    key = _cache_key(storage, name)
    cache = get_cache()

    try:
        state = _read(cache, key)

        if state in (FAILED, MISSING):
            return None

        if state is None:
            if kind in TASK_KINDS:
                if not storage.exists(name):
                    _write(cache, key, MISSING, MISSING_CACHE_TIMEOUT)
                    return None

                _write(cache, key, True, CACHE_TIMEOUT)
            else:
                make_thumbnail(file, size)

        return storage.url(name)
    except Exception:
        logger.warning("Could not make a thumbnail of %s.", file.name, exc_info=True)
        _write(cache, key, FAILED, FAILED_CACHE_TIMEOUT)
        return None


def delete_thumbnails(file) -> None:
    """Remove a file's thumbnails from its storage (and the cache)."""
    if not file or not file.name:
        return

    storage = file.storage

    for size in SIZES:
        name = thumbnail_name(file.name, size)

        if not name:
            return

        try:
            _forget(get_cache(), _cache_key(storage, name))
            storage.delete(name)
        except Exception:
            logger.warning("Could not delete the thumbnail %s.", name, exc_info=True)


def delete_thumbnails_of_deleted_item(sender, instance, using, **kwargs):
    """
    post_delete receiver: a deleted media item's thumbnails go once the
    deletion is committed. Connected for every model and filtered here,
    as the media model is a setting.
    """
    if sender is not cs_settings.MEDIA_LIBRARY_MODEL:
        return

    file = getattr(instance, "file", None)

    if not file or not file.name:
        return

    from django.db import transaction

    transaction.on_commit(lambda: delete_thumbnails(file), using=using)


def enqueue_thumbnails_of_saved_item(sender, instance, raw=False, using=None, **kwargs):
    """
    post_save receiver: a PDF or video whose thumbnails are not known to
    exist gets a task that makes them, once the save is committed.
    """
    if raw or sender is not cs_settings.MEDIA_LIBRARY_MODEL:
        return

    from .media_library.renderers import item_kind

    kind = item_kind(instance)

    if kind not in TASK_KINDS or not thumbnails_available(kind):
        return

    if has_thumbnails(instance.file):
        return

    from django.db import router, transaction

    from .media_library.tasks import make_thumbnails_task

    pk = str(instance.pk)
    transaction.on_commit(
        lambda: make_thumbnails_task.enqueue(pk),
        using=using or router.db_for_write(sender),
    )

"""
Make the thumbnails of media library images, PDFs and videos that have
none, such as files uploaded before Content Studio made thumbnails, so
the media library does not make them the first time it shows them.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from content_studio.media_library.renderers import item_kind
from content_studio.settings import cs_settings
from content_studio.thumbnails import (
    make_thumbnails,
    pillow_available,
    thumbnails_available,
)

KINDS = ("image", "pdf", "video")

# What each kind needs besides Pillow, for the message when it is off.
NEEDS = {
    "pdf": "pypdfium2 (django-content-studio[pdf])",
    "video": "ffmpeg (FFMPEG_BINARY)",
}


class Command(BaseCommand):
    help = (
        "Make the small and large thumbnails of media library images, PDFs "
        "and videos that have none, in the folder THUMBNAIL_FOLDER names."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--all",
            action="store_true",
            help="Make every thumbnail again, also thumbnails that exist.",
        )
        parser.add_argument(
            "--type",
            choices=KINDS,
            action="append",
            dest="kinds",
            help="Only this kind of file (image, pdf or video); repeatable.",
        )

    def handle(self, *args, **options):
        media_model = cs_settings.MEDIA_LIBRARY_MODEL

        if not media_model:
            raise CommandError("MEDIA_LIBRARY_MODEL is not set.")

        if not cs_settings.THUMBNAIL_FOLDER:
            raise CommandError("Thumbnails are off: THUMBNAIL_FOLDER is None.")

        if not pillow_available():
            raise CommandError(
                "Thumbnails need Pillow: install django-content-studio[images]."
            )

        kinds = []

        for kind in options["kinds"] or KINDS:
            if thumbnails_available(kind):
                kinds.append(kind)
            elif options["kinds"]:
                raise CommandError(f"{kind} thumbnails need {NEEDS[kind]}.")
            else:
                self.stdout.write(
                    f"Skipping {kind} files: their thumbnails need {NEEDS[kind]}."
                )

        query = Q(pk__in=[])

        if "image" in kinds:
            query |= Q(type="image")

        if "video" in kinds:
            query |= Q(type="video")

        if "pdf" in kinds:
            query |= Q(type="file")

        checked = made = failed = 0
        items = media_model.objects.filter(query).order_by("pk")

        for item in items.iterator():
            kind = item_kind(item)

            if kind not in kinds:
                continue

            checked += 1

            try:
                made += make_thumbnails(item.file, kind, force=options["all"])
            except Exception as e:
                failed += 1
                self.stderr.write(f"{item.pk}: cannot make a thumbnail ({e}).")

        self.stdout.write(
            self.style.SUCCESS(
                f"Checked {checked} file(s) and made {made} thumbnail(s)."
            )
        )

        if failed:
            raise CommandError(f"{failed} file(s) could not be read.")

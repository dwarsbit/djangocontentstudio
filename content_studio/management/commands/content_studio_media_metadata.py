"""
Read the metadata of media items that have none, such as the width and
height of images uploaded before metadata was stored. The items' file
size is read again from storage too, in bytes.
"""

from django.core.management.base import BaseCommand, CommandError

from content_studio.media_library.cropping import CROP_KEY, get_crop
from content_studio.media_library.sizes import SIZES_KEY, get_record
from content_studio.media_library.metadata import (
    get_metadata_attr,
    get_metadata_values,
)
from content_studio.settings import cs_settings


class Command(BaseCommand):
    help = (
        "Read the metadata (such as an image's width and height) of media "
        "items that have none, into the field MEDIA_METADATA_ATTR names, "
        "and their file size (in bytes) from storage."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--all",
            action="store_true",
            help="Read every item again, also items that have metadata.",
        )

    def handle(self, *args, **options):
        media_model = cs_settings.MEDIA_LIBRARY_MODEL
        attr = get_metadata_attr()

        if not media_model:
            raise CommandError("MEDIA_LIBRARY_MODEL is not set.")

        if not attr:
            raise CommandError(
                f"{media_model._meta.label_lower} has no JSONField named by "
                f"MEDIA_METADATA_ATTR ({cs_settings.MEDIA_METADATA_ATTR!r})."
            )

        updated = failed = 0
        has_size = any(
            field.name == "size" for field in media_model._meta.concrete_fields
        )

        for item in media_model.objects.order_by("pk").iterator():
            if getattr(item, attr) and not options["all"]:
                continue

            if not item.file:
                continue

            try:
                with item.file.open("rb"):
                    values = get_metadata_values(item.file, item.type)

                # The size in bytes, as a save stores it: items stored
                # another way (in KB, say) are put right.
                if has_size:
                    values["size"] = item.file.size
            except OSError as e:
                failed += 1
                self.stderr.write(f"{item.pk}: cannot read the file ({e}).")
                continue

            # The crop names the original the file was cut from: not
            # read from the file, so it is kept.
            crop = get_crop(item)

            if crop and attr in values:
                values[attr] = {**values[attr], CROP_KEY: crop}

            # So is the record of the image's sizes, made from the file.
            sizes = get_record(item)

            if sizes and attr in values:
                values[attr] = {**values[attr], SIZES_KEY: sizes}

            # An update, not a save: no audit stamps, signals or webhooks
            # for what is not an editor's change.
            media_model.objects.filter(pk=item.pk).update(**values)
            updated += 1

        self.stdout.write(
            self.style.SUCCESS(f"Read the metadata of {updated} media item(s).")
        )

        if failed:
            raise CommandError(f"{failed} media item(s) could not be read.")

"""
Tag suggestions for TagWidget(suggestions=True): the tags already saved
in a TagField (a JSON list of strings) or a django-taggit
TaggableManager, the most used first.
"""

from collections import Counter

from django.db.models import Count

from . import third_party
from .fields import TagField

# How many suggestions the tag input shows at most.
SUGGESTIONS_LIMIT = 10

# A TagField's tags are counted from the most recent rows only, so a
# large table answers quickly.
TAG_FIELD_SCAN_LIMIT = 5000


def is_tag_field(field) -> bool:
    """Whether the field holds tags that can be suggested."""
    return isinstance(field, TagField) or third_party.is_taggable_manager(field)


def get_tag_suggestions(queryset, field, search: str = "") -> list[str]:
    """
    The tags of the field on the objects in queryset, the most used
    first (then by name), narrowed to those containing search (case
    insensitive). At most SUGGESTIONS_LIMIT.
    """
    if third_party.is_taggable_manager(field):
        path = f"{field.name}__name"

        # Narrowed before the names are read: the same join then gives
        # only the matching tags, not every tag of the matching objects.
        if search:
            queryset = queryset.filter(**{f"{path}__icontains": search})
        else:
            queryset = queryset.filter(**{f"{path}__isnull": False})

        rows = (
            queryset.values(path)
            .annotate(uses=Count("pk", distinct=True))
            .order_by("-uses", path)
        )

        return [row[path] for row in rows[:SUGGESTIONS_LIMIT]]

    counts: Counter[str] = Counter()
    needle = search.casefold()
    values = queryset.order_by("-pk").values_list(field.name, flat=True)

    for value in values[:TAG_FIELD_SCAN_LIMIT]:
        if not isinstance(value, list):
            continue

        for tag in {str(tag).strip() for tag in value}:
            if not tag or (needle and needle not in tag.casefold()):
                continue

            counts[tag] += 1

    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0].casefold()))

    return [tag for tag, _uses in ranked[:SUGGESTIONS_LIMIT]]

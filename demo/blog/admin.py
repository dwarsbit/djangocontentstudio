"""
Content Studio registration for the demo project — the documented pattern:
`@register` the model, customize through `ModelStudio` options on the site
configured in CONTENT_STUDIO (demo.blog.studio.admin_site).
"""

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import F, Q

from content_studio import register, user_studios, widgets
from content_studio.admin import ModelStudio, RelationDisplay, InlineModelStudio
from content_studio.analytics import Analytics
from content_studio.fallbacks import Fallback
from content_studio.form import (
    ActivityLog,
    Callout,
    Condition,
    Field,
    FormSet,
    SEOPreview,
    Subtitle,
    TableColumn,
    Text,
    TranslationStatus,
)
from content_studio.actions import bulk_action
from content_studio.filters import DateRangeFilter, ListFilter
from content_studio.publishing import Publishing
from content_studio.list_views import BoardView

from . import models
from .studio_widgets import BarFormat, FediverseHandleWidget


class ReviewInline(InlineModelStudio):
    model = models.Review
    # Reviews are dragged into order per article.
    reorder_field = "position"


@register(get_user_model())
class UserStudio(user_studios.UserStudio):
    # The built-in user studio's layout: account details and permissions
    # on tabs, the status, dates and activity in the sidebar.
    table_display = ["username", "first_name", "last_name", "email", "is_superuser"]
    search_fields = ["username", "first_name", "last_name", "email"]

    def get_relation_display(self, obj, request):
        # Authors and actors show by name, falling back to the username.
        return RelationDisplay(
            title=obj.get_full_name() or obj.username,
            description=obj.email,
            initials=f"{obj.first_name[:1]}{obj.last_name[:1]}" or obj.username[:2],
        )


@register(models.Category)
class CategoryStudio(ModelStudio):
    icon = "ph-bold ph-tag"
    table_display = [
        "name",
        "color",
        "description",
        # A custom format: a bar of the category's articles.
        TableColumn("article_count", header="Articles", format=BarFormat(max=10)),
    ]
    search_fields = ["name"]
    edit_main = ["name", "description", "color"]

    def article_count(self, obj, request):
        return obj.article_set.count()

    # Categories are dragged into order; the list follows it.
    reorder_field = "position"

    def get_relation_display(self, obj, request):
        return RelationDisplay(
            title=obj.name,
            description=f"{obj.article_set.count()} article(s)",
            icon="ph-bold ph-tag",
        )


@register(models.MediaItem)
class MediaItemStudio(ModelStudio):
    icon = "ph-bold ph-image"
    table_display = ["name", "type", "folder"]

    def get_relation_display(self, obj, request):
        return RelationDisplay(
            title=obj.name,
            initials=obj.name[:2],
            # Image items show their own picture as the avatar.
            avatar=obj.file.url if obj.type == "image" and obj.file else None,
        )


@register(models.MediaFolder)
class MediaFolderStudio(ModelStudio):
    icon = "ph-bold ph-folder"
    table_display = ["name"]


class ReadingTime(Callout):
    title = "Reading time"

    def get_text(self, obj, request):
        minutes = max(1, len(obj.body.split()) // 200)
        return f"About **{minutes} min** to read."


class MeetsHouseStyle(Condition):
    """The demo's house style for search descriptions: a full sentence,
    without shouting or "click here"."""

    fields = ["meta_description"]

    def check(self, values, request):
        text = (values["meta_description"] or "").strip()

        return (
            text.endswith(".")
            and not text.isupper()
            and "click here" not in text.lower()
        )


class ReachFilter(ListFilter):
    """A custom list filter: buckets of views, several at once."""

    title = "Reach"
    parameter_name = "reach"
    multiple = True
    options = [
        ("niche", "Niche (under 100 views)"),
        ("steady", "Steady (100 to 999)"),
        ("hit", "Hit (1,000 or more)"),
    ]

    BUCKETS = {
        "niche": Q(views__lt=100),
        "steady": Q(views__gte=100, views__lt=1000),
        "hit": Q(views__gte=1000),
    }

    def queryset(self, request, queryset, value):
        condition = Q()
        for bucket in value:
            condition |= self.BUCKETS[bucket]
        return queryset.filter(condition)


@register(models.Article)
class ArticleStudio(ModelStudio):
    icon = "ph-bold ph-article"
    # The status column shows the publishing state (Draft, Scheduled,
    # Published, Expired).
    table_display = ["title", "status", "featured", "views", "author", "published_at"]
    # Edited in place in the table: each cell saves when the editor
    # leaves it. The title, the first column, opens the article.
    table_edit = ["featured", "views", "author"]
    # Edit in the bulk bar: set these on every selected article at
    # once; categories are added, removed or replaced.
    bulk_edit = ["stage", "author", "featured", "categories"]
    # The views of the list page, with a toggle: the table, the list,
    # the calendar of the publishing date, a board by stage and a
    # gallery of the covers.
    list_views = ["table", "list", "calendar", BoardView("stage"), "gallery"]
    list_item_display = {
        "title": "title",
        "description": "body",
        "meta": "get_status_display",
        "thumbnail": "cover",
    }
    # Newest first, so the seeded demo article leads the list.
    ordering = ["-pk"]
    # One field per filter type: boolean (featured), number range
    # (views), date range (published_at), foreign key (author) and many
    # to many (categories); a path across a reverse relation
    # (review__stars) and a custom filter (ReachFilter). Publishing adds
    # the Status filter. print_issue filters on a range of months, and
    # the featured period on the days it overlaps.
    list_filter = [
        "featured",
        "views",
        "published_at",
        "print_issue",
        DateRangeFilter("featured_from", "featured_until", title="Featured period"),
        "author",
        "categories",
        "review__stars",
        ReachFilter,
    ]
    # Written in English, Dutch and German (CONTENT_LANGUAGES): the
    # header's language menu switches these fields, the list gets a
    # Languages column and a Missing translation filter.
    translations = ["title", "slug", "body", "meta_description"]
    # Opt-in soft delete: deleting moves articles to the trash, where
    # they can be restored or permanently deleted.
    soft_delete = "removed_at"
    # Draft, publish and scheduling: the Publishing card sets the dates,
    # and the status field follows the state.
    publishing = Publishing(
        "published_at",
        unpublish_at="unpublish_at",
        status="status",
        status_values={
            "draft": models.Article.Status.DRAFT,
            "published": models.Article.Status.PUBLISHED,
        },
    )
    # Review before publishing: editors without Can publish submit
    # articles for review, and a publisher approves them.
    review = True
    # Export the table, and import articles from a file: rows with an id
    # update that article, others create one. Authors are given by
    # username and categories by name.
    allow_export = True
    import_fields = [
        "title",
        "slug",
        "body",
        "meta_description",
        "author",
        "categories",
        "featured",
        "views",
    ]
    import_lookups = {"author": "username", "categories": "name"}
    # Each row's menu: publish or assign that one article, duplicate it,
    # or move it to the trash.
    row_actions = ["publishing:publish", "assign", "duplicate", "delete"]
    # The edit page's more actions menu offers these on the article.
    edit_actions = ["assign"]
    allow_duplication = True
    search_fields = ["title"]
    inlines = [ReviewInline]
    # The slug follows the title while an article is created.
    prepopulated_fields = {"slug": ["title"]}
    edit_main = [
        FormSet(
            title="Content",
            description="The article itself",
            fields=[
                Field("cover", widget=widgets.CoverImageWidget),
                "title",
                Text("Write for the web: short paragraphs, **one idea** each."),
                "body",
                Field("video_url", widget=widgets.EmbedWidget),
                "categories",
            ],
        ),
        FormSet(
            title="Search",
            description="How the article shows up in search results",
            fields=[
                "slug",
                Field(
                    "meta_description",
                    widget=widgets.InputWidget(recommended_length=160),
                ),
                # Shown while the description breaks the house style;
                # the check runs on the server.
                Callout(
                    "Write the description as one full sentence, ending in "
                    'a period, without capitals throughout or "click here".',
                    title="House style",
                    variant="warning",
                    when=~Q(meta_description="") & ~MeetsHouseStyle(),
                ),
                SEOPreview(
                    title_field="title",
                    description_field="meta_description",
                    base_url="https://example.com/blog/",
                    path_field="slug",
                    site_name="Demo site",
                ),
            ],
        ),
    ]
    edit_sidebar = [
        TranslationStatus(),
        ReadingTime(),
        "stage",
        "author",
        "print_issue",
        "featured",
        # Two date fields picked as one range, with presets.
        Field(
            "featured_from",
            label="Featured period",
            widget=widgets.DateRangeWidget(end_field="featured_until"),
        ),
        Callout(
            "Featured articles lead the home page.",
            variant="info",
            when=Q(featured=True),
        ),
        "views",
        # The demo site serves articles at /articles/<id>/.
        Analytics(path_field="pk", path_prefix="/articles/", path_suffix="/"),
        ActivityLog(),
    ]

    # An action with an input form: the dialog asks for an author (a
    # model field, with the edit form's picker) and an optional note,
    # and offers to email the author once a note is written.
    @bulk_action(
        label="Assign",
        icon="ph-bold ph-user-switch",
        fields=[
            "author",
            Field(
                "note",
                form_field=forms.CharField(
                    label="Note for the author",
                    required=False,
                    widget=forms.Textarea,
                ),
            ),
            Field(
                "notify",
                form_field=forms.BooleanField(
                    label="Email the note to the author", required=False
                ),
                when=~Q(note=""),
            ),
        ],
    )
    def assign(self, request, queryset, data):
        count = queryset.update(author=data["author"])
        return f"Assigned {count} articles to {data['author'] or 'nobody'}."


@register(models.SiteSettings)
class SiteSettingsStudio(ModelStudio):
    icon = "ph-bold ph-sliders-horizontal"
    is_singleton = True
    edit_main = [
        "site_name",
        "tagline",
        "contact_email",
        Subtitle("Brand"),
        Text("The colors the site's header, links and buttons use."),
        "brand_color",
        "accent_color",
        Subtitle("Integrations"),
        Field("social_links", widget=widgets.KeyValueWidget),
        Field("head_code", widget=widgets.CodeWidget(language="html")),
        Field("fediverse_handle", widget=FediverseHandleWidget),
        Subtitle("Office"),
        Field(
            "office_location",
            widget=widgets.MapWidget(center=(52.37, 4.9), zoom=11),
        ),
    ]


@register(models.LandingPage)
class LandingPageStudio(ModelStudio):
    icon = "ph-bold ph-browser"
    table_display = ["title"]
    edit_main = ["title", "body", "sections"]


@register(models.Guide)
class GuideStudio(ModelStudio):
    icon = "ph-bold ph-book-open-text"
    table_display = ["title"]
    edit_main = ["title", "content"]


@register(models.Country)
class CountryStudio(ModelStudio):
    icon = "ph-bold ph-globe-hemisphere-west"
    table_display = ["name"]
    search_fields = ["name"]


@register(models.City)
class CityStudio(ModelStudio):
    icon = "ph-bold ph-buildings"
    table_display = ["name", "country", "host"]
    search_fields = ["name"]
    edit_main = ["name", "country", "host"]


@register(models.Gear)
class GearStudio(ModelStudio):
    icon = "ph-bold ph-backpack"
    table_display = ["name", "price", "made_in", "ships_to", "tags"]
    search_fields = ["name", "tags__name"]
    list_filter = ["price", "made_in", "ships_to", "tags"]
    edit_main = ["name", "price", "made_in", "ships_to", "tags"]


@register(models.Meetup)
class MeetupStudio(ModelStudio):
    icon = "ph-bold ph-users-three"
    table_display = ["title", "city", "host", "starts_at"]
    search_fields = ["title"]
    edit_main = [
        "title",
        "country",
        # Dependent choices: only the chosen country's cities.
        Field("city", limit_choices_to=Q(country=F("country"))),
        "host",
        "starts_at",
        "seo_title",
    ]
    # A meetup without a host of its own is hosted by its city's host,
    # shown greyed out with a "City host" badge; its SEO title is its
    # title until an editor writes one.
    fallbacks = {
        "host": Fallback("city.host", label="City host"),
        "seo_title": Fallback("title"),
    }

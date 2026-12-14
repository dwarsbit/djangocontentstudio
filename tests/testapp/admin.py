from content_studio import filters, register, widgets
from content_studio.actions import bulk_action
from content_studio.admin import InlineModelStudio, ModelStudio
from content_studio.fallbacks import Fallback
from django.db.models import F, Q

from content_studio.form import DependentChoices, Field, FormSet, TableColumn

from content_studio.publishing import Publishing
from content_studio.translations import (
    ColumnsAdapter,
    Translations,
    column_suffix,
    get_content_languages,
)

from .models import (
    Project,
    Task,
    Team,
    City,
    Country,
    Feature,
    Attachment,
    Article,
    Bulletin,
    Category,
    Coupon,
    Edition,
    Event,
    Festival,
    Guide,
    Label,
    LandingPage,
    NewsItem,
    Note,
    Offer,
    Page,
    Part,
    Product,
    ProductComment,
    ProductSupplier,
    Review,
    Shelf,
    SiteSettings,
    Step,
    Story,
    Track,
    Trip,
    Venue,
)


class ReviewInline(InlineModelStudio):
    model = Review


class StepInline(InlineModelStudio):
    model = Step
    table_display = ["text"]
    reorder_field = "order_key"


@register(Category)
class CategoryAdmin(ModelStudio):
    table_display = ["id", "name"]
    search_fields = ["name"]


@register(Article)
class ArticleAdmin(ModelStudio):
    table_display = [
        "id",
        "title",
        "status",
        "published_at",
        "views",
        TableColumn(field="get_body_preview", header="Preview"),
    ]
    list_views = ["table", "list"]
    list_item_display = {
        "title": "title",
        "description": "body",
        "meta": "get_status_display",
    }
    list_filter = ["status", "published_at"]
    search_fields = ["title"]
    inlines = [ReviewInline, StepInline]
    edit_main = [
        FormSet(
            title="Content",
            description="The article itself",
            fields=["title", "body", "status"],
        ),
    ]
    edit_sidebar = ["published_at", "rating", "author"]

    @bulk_action(
        label="Publish",
        icon="ph-bold ph-paper-plane-tilt",
        allowed_permissions=["change"],
    )
    def publish(self, request, queryset):
        count = queryset.update(status=Article.Status.PUBLISHED)
        return f"Published {count} articles."

    def get_body_preview(self, obj, request):
        return obj.body[:50] if obj.body else ""


@register(SiteSettings)
class SiteSettingsAdmin(ModelStudio):
    is_singleton = True
    edit_main = ["site_name", "tagline"]


@register(Note)
class NoteAdmin(ModelStudio):
    table_display = ["id", "title"]
    sortable_by = ["title"]
    soft_delete = "removed_at"


class AttachmentInline(InlineModelStudio):
    model = Attachment
    table_display = ["name"]


@register(Page)
class PageAdmin(ModelStudio):
    table_display = ["id", "title"]
    prepopulated_fields = {"slug": ["title"]}
    soft_delete = "removed_at"
    inlines = [AttachmentInline]


@register(Label)
class LabelAdmin(ModelStudio):
    table_display = ["code", "name"]
    search_fields = ["name"]


@register(Track)
class TrackAdmin(ModelStudio):
    table_display = ["id", "title", "position"]
    list_filter = ["category", "title"]
    search_fields = ["title"]
    soft_delete = "removed_at"
    reorder_field = "position"
    reorder_scope = ["category"]


@register(LandingPage)
class LandingPageAdmin(ModelStudio):
    table_display = ["title"]


class PartInline(InlineModelStudio):
    model = Part


class ProductSupplierInline(InlineModelStudio):
    model = ProductSupplier


class ProductCommentInline(InlineModelStudio):
    model = ProductComment


@register(Product)
class ProductAdmin(ModelStudio):
    table_display = ["title"]
    allow_duplication = True
    inlines = [PartInline, ProductSupplierInline, ProductCommentInline]
    duplicate_inlines = [PartInline, ProductSupplierInline]
    readonly_fields = ["internal_note"]
    exclude = ["secret"]
    soft_delete = "removed_at"


@register(Edition)
class EditionAdmin(ModelStudio):
    table_display = ["title"]
    soft_delete = "removed_at"


@register(Event)
class EventAdmin(ModelStudio):
    table_display = ["title", "status", "starts_at"]
    list_filter = ["status"]
    search_fields = ["title"]
    exclude = ["secret"]
    soft_delete = "removed_at"
    export_fields = [
        "title",
        "status",
        "category",
        "tags",
        "starts_at",
        "day",
        "price",
        "attendees",
        "is_public",
        "notes",
        "keywords",
        "details",
        TableColumn(field="get_summary", header="Summary"),
    ]

    allow_import = True
    import_lookups = {"tags": "name"}

    def get_summary(self, obj, request):
        return f"{obj.title} ({obj.attendees})"


@register(Shelf)
class ShelfAdmin(ModelStudio):
    table_display = ["title"]
    search_fields = ["title"]


@register(Coupon)
class CouponAdmin(ModelStudio):
    table_display = ["code"]
    soft_delete = "removed_at"


@register(Venue)
class VenueAdmin(ModelStudio):
    table_display = ["name", "slug", "kind"]
    import_fields = ["name", "slug", "kind", "capacity", "opened", "host", "events"]
    import_id_fields = ["slug"]
    import_lookups = {"host": "username", "events": "title"}


@register(Story)
class StoryAdmin(ModelStudio):
    table_display = ["title", "status"]
    soft_delete = "removed_at"
    publishing = Publishing(
        "published_at",
        unpublish_at="unpublish_at",
        status="status",
        status_values={"draft": "draft", "published": "live", "expired": "gone"},
    )

    def on_publish(self, request, obj):
        self.published.append((request is not None, obj.pk))

    def on_unpublish(self, request, obj):
        self.unpublished.append((request is not None, obj.pk))

    published: list = []
    unpublished: list = []


@register(Bulletin)
class BulletinAdmin(ModelStudio):
    table_display = ["title"]
    publishing = "published_at"


@register(Guide)
class GuideAdmin(ModelStudio):
    table_display = ["title", "views"]
    search_fields = ["title"]
    translations = ["title", "slug", "body"]
    prepopulated_fields = {"slug": ["title"]}


class SuffixedColumnsAdapter(ColumnsAdapter):
    """A column for every language, the default one too: title_en."""

    def column(self, field, code, default):
        return f"{field}_{column_suffix(code)}"

    def model_field(self, field):
        default = get_content_languages()[0][0]

        return super().model_field(self.column(field, default, default))


@register(NewsItem)
class NewsItemAdmin(ModelStudio):
    translations = Translations(["title", "body"], adapter=SuffixedColumnsAdapter)
    edit_main = [FormSet(fields=["title", "body"])]
    table_display = ["title"]
    search_fields = ["title"]


@register(Feature)
class FeatureAdmin(ModelStudio):
    table_display = ["title", "summary"]
    table_edit = ["summary"]
    publishing = Publishing("published_at", pending_changes=True)

    def save_model(self, request, obj, data, change):
        type(self).saves.append(obj.title)
        super().save_model(request, obj, data, change)

    saves: list = []


@register(Offer)
class OfferAdmin(ModelStudio):
    edit_main = [
        "name",
        "price",
        "fee",
        "origin",
        "markets",
        "tags",
        Field("labels", widget=widgets.TagWidget(suggestions=True)),
    ]
    table_display = ["name", "price", "origin", "markets", "tags"]
    list_filter = ["price", "origin", "markets", "tags"]
    search_fields = ["name", "tags__name"]


@register(Festival)
class FestivalAdmin(ModelStudio):
    edit_main = [
        "name",
        Field(
            "starts_on",
            label="Dates",
            widget=widgets.DateRangeWidget(end_field="ends_on"),
        ),
    ]
    table_display = ["name", "starts_on"]
    list_filter = [filters.DateRangeFilter("starts_on", "ends_on", title="Dates")]
    search_fields = ["name"]


@register(Country)
class CountryAdmin(ModelStudio):
    table_display = ["name"]
    search_fields = ["name"]


@register(City)
class CityAdmin(ModelStudio):
    table_display = ["name", "country"]
    search_fields = ["name"]


@register(Trip)
class TripAdmin(ModelStudio):
    """Dependent choices; see test_dependent_choices."""

    table_display = ["title"]
    edit_main = [
        "title",
        "land",
        "country",
        Field("city", limit_choices_to=Q(country=F("country"))),
        Field("stops", limit_choices_to=Q(country=F("country"), active=True)),
        Field(
            "region",
            limit_choices_to=DependentChoices(
                "land",
                {"nl": ["noord-holland", "zuid-holland"], "be": ["vlaanderen"]},
            ),
        ),
        "plan",
    ]


@register(Team)
class TeamAdmin(ModelStudio):
    table_display = ["name", "manager"]
    search_fields = ["name"]


@register(Project)
class ProjectAdmin(ModelStudio):
    table_display = ["name", "lead"]
    search_fields = ["name"]


@register(Task)
class TaskAdmin(ModelStudio):
    """Fallbacks; see test_fallbacks."""

    table_display = [
        "title",
        "project",
        "assignee",
        "reviewer",
        "watchers",
        "due_date",
        "priority",
    ]
    fallbacks = {
        "assignee": Fallback(
            "project.lead", "project.team.manager", label="Project lead"
        ),
        "reviewer": Fallback("project.lead", on_save=True),
        "watchers": Fallback("project.members"),
        "followers": Fallback("project.members", on_save=True),
        "due_date": Fallback("project.deadline"),
        "starts_at": Fallback("project.deadline"),
        "priority": Fallback("project.priority"),
        "hourly_rate": Fallback("project.hourly_rate", on_save=True),
        "billable": Fallback("project.billable"),
        "summary": Fallback("project.description", on_save=True),
        "seo_title": Fallback("title"),
    }

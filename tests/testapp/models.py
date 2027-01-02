import uuid

from django.contrib.auth.base_user import AbstractBaseUser
from django.db import models
from django.db.models.functions import Lower

from content_studio.blocks import Block, BlockField
from content_studio.fields import HTMLField, MonthField, TagField, URLPathField
from content_studio.models import ManualOrderModel, PublishableModel
from django_countries.fields import CountryField
from djmoney.models.fields import MoneyField
from taggit.managers import TaggableManager


class Category(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        verbose_name = "Category"
        verbose_name_plural = "Categories"

    def __str__(self):
        return self.name


class Article(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    title = models.CharField(max_length=100)
    body = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    author = models.ForeignKey(
        "auth.User", null=True, blank=True, on_delete=models.SET_NULL
    )
    categories = models.ManyToManyField(Category, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    views = models.PositiveIntegerField(default=0)
    rating = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    created_by = models.ForeignKey(
        "auth.User", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    edited_by = models.ForeignKey(
        "auth.User", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.title

    @property
    def word_count(self):
        return len(self.body.split()) if self.body else 0


class Review(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE)
    text = models.TextField()
    stars = models.PositiveIntegerField(default=5)

    def __str__(self):
        return self.text[:20]


class SiteSettings(models.Model):
    site_name = models.CharField(max_length=100, default="Site")
    tagline = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return self.site_name


class Note(models.Model):
    title = models.CharField(max_length=100)
    # The soft-delete timestamp; see NoteAdmin.soft_delete.
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "note"
        verbose_name_plural = "notes"

    def __str__(self):
        return self.title


class Page(models.Model):
    title = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    # A tenant field when TENANT_MODEL is Category.
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.SET_NULL
    )
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    def __str__(self):
        return self.title


class Attachment(models.Model):
    """An inline row whose foreign key is named like the page query
    parameter; see test_inline_parent_scope."""

    page = models.ForeignKey(Page, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Label(models.Model):
    # A primary key that is not called "id".
    code = models.CharField(max_length=20, primary_key=True)
    name = models.CharField(max_length=50)

    def __str__(self):
        return self.name


class Track(models.Model):
    title = models.CharField(max_length=100)
    # The manual order, per category; see TrackAdmin.reorder_field.
    position = models.IntegerField(default=0)
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.CASCADE
    )
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    def __str__(self):
        return self.title


class Step(ManualOrderModel):
    article = models.ForeignKey(Article, on_delete=models.CASCADE)
    text = models.CharField(max_length=100)

    order_scope = ["article"]

    def __str__(self):
        return self.text


class Chapter(models.Model):
    """A reorderable row whose key is unique per article; see
    test_reordering."""

    article = models.ForeignKey(Article, on_delete=models.CASCADE)
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=100)

    class Meta:
        unique_together = [("article", "number")]

    def __str__(self):
        return self.title


class TextBlock(Block):
    heading = models.CharField(max_length=50, blank=True)
    body = HTMLField()

    class Meta:
        description = "Rich text"
        icon = "ph-bold ph-text-t"


class CategoryLinkBlock(Block):
    category = models.ForeignKey(Category, on_delete=models.CASCADE)
    published = models.DateField(null=True, blank=True)


class ColumnsBlock(Block):
    left = BlockField(blocks=[TextBlock, CategoryLinkBlock], blank=True, max_num=2)
    right = BlockField(blocks=[TextBlock, CategoryLinkBlock], blank=True, max_num=2)


class LandingPage(models.Model):
    title = models.CharField(max_length=100)
    body = BlockField(blocks=[TextBlock, CategoryLinkBlock, ColumnsBlock], max_num=3)

    def __str__(self):
        return self.title


class Product(models.Model):
    # Duplication: see ProductAdmin.
    title = models.CharField(max_length=100)
    slug = models.SlugField(unique=True, max_length=20)
    path = URLPathField(blank=True, null=True)
    sku = models.CharField(max_length=20, unique=True, null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.SET_NULL
    )
    tags = models.ManyToManyField(Category, blank=True, related_name="tagged")
    suppliers = models.ManyToManyField(
        Label, through="ProductSupplier", blank=True, related_name="products"
    )
    featured = models.OneToOneField(
        Category, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    manual = models.FileField(blank=True)
    internal_note = models.CharField(max_length=100, blank=True)
    secret = models.CharField(max_length=100, blank=True)
    imported_at = models.DateTimeField(null=True, blank=True, editable=False)
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    def __str__(self):
        return self.title


class Part(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    code = models.SlugField(unique=True)

    def __str__(self):
        return self.name


class ProductSupplier(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    label = models.ForeignKey(Label, on_delete=models.CASCADE)
    note = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.note


class ProductComment(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    text = models.CharField(max_length=100)

    def __str__(self):
        return self.text


class Edition(models.Model):
    """Combinations of fields that must be unique; see test_unique_sets."""

    title = models.CharField(max_length=100)
    slug = models.SlugField()
    language = models.CharField(max_length=5, blank=True)
    number = models.IntegerField(null=True, blank=True)
    published = models.BooleanField(default=False)
    # A tenant field when TENANT_MODEL is Category.
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.SET_NULL
    )
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        unique_together = [("slug", "language")]
        constraints = [
            models.UniqueConstraint(
                fields=["title", "category"], name="edition_title_per_category"
            ),
            models.UniqueConstraint(
                fields=["number", "language"],
                condition=models.Q(published=True),
                name="edition_published_number",
            ),
            models.UniqueConstraint(Lower("title"), name="edition_title_lower"),
        ]

    def __str__(self):
        return self.title


class Event(models.Model):
    """Export: field types written as the admin displays them; see
    test_export."""

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        CANCELED = "canceled", "Canceled"

    title = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLANNED
    )
    # A tenant field when TENANT_MODEL is Category.
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.SET_NULL
    )
    tags = models.ManyToManyField(Category, blank=True, related_name="events")
    starts_at = models.DateTimeField(null=True, blank=True)
    day = models.DateField(null=True, blank=True)
    price = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    attendees = models.IntegerField(default=0)
    is_public = models.BooleanField(default=True)
    notes = HTMLField(blank=True)
    keywords = TagField()
    details = models.JSONField(default=dict, blank=True)
    secret = models.CharField(max_length=100, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "event"
        verbose_name_plural = "events"

    def __str__(self):
        return self.title


class Shelf(models.Model):
    """A model whose only manager is not called objects; see
    test_api_hardening."""

    title = models.CharField(max_length=100)
    items = models.Manager()

    def __str__(self):
        return self.title


class Coupon(models.Model):
    """Soft delete with a code that is unique among live coupons only;
    see test_soft_delete."""

    code = models.SlugField()
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["code"],
                condition=models.Q(removed_at__isnull=True),
                name="testapp_coupon_live_code",
            )
        ]

    def __str__(self):
        return self.code


class Venue(models.Model):
    """Import: rows matched on a unique slug; see test_import."""

    class Kind(models.TextChoices):
        HALL = "hall", "Concert hall"
        CLUB = "club", "Club"

    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.HALL)
    capacity = models.PositiveIntegerField(null=True, blank=True)
    opened = models.DateField(null=True, blank=True)
    host = models.ForeignKey(
        "auth.User", null=True, blank=True, on_delete=models.SET_NULL
    )
    events = models.ManyToManyField(Event, blank=True, related_name="venues")

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.capacity == 13:
            raise ValidationError({"capacity": "Unlucky capacity."})

    def __str__(self):
        return self.name


class Story(models.Model):
    """Publishing on a plain model, with a status field kept in step;
    see test_publishing."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        LIVE = "live", "Live"
        GONE = "gone", "Gone"

    title = models.CharField(max_length=100)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True)
    unpublish_at = models.DateTimeField(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.title


class Bulletin(PublishableModel):
    """Publishing with the built-in base model; see test_publishing."""

    title = models.CharField(max_length=100)

    def __str__(self):
        return self.title


class Guide(models.Model):
    """Translated content: one column per language; see test_translations."""

    title = models.CharField(max_length=100)
    title_nl = models.CharField(max_length=100, blank=True)
    title_de = models.CharField(max_length=100, blank=True)
    slug = models.SlugField(blank=True)
    slug_nl = models.SlugField(blank=True)
    slug_de = models.SlugField(blank=True)
    body = models.TextField(blank=True)
    body_nl = models.TextField(blank=True)
    body_de = models.TextField(blank=True)
    views = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.title


class NewsItem(models.Model):
    """
    Translated content with a column for every language and no base
    column (title_en, title_nl, title_de); see test_translations.
    """

    title_en = models.CharField(max_length=100)
    title_nl = models.CharField(max_length=100)
    title_de = models.CharField(max_length=100, blank=True)
    body_en = models.TextField(blank=True)
    body_nl = models.TextField(blank=True)
    body_de = models.TextField(blank=True)

    def __str__(self):
        return self.title_en


class Feature(models.Model):
    """Publishing with unpublished changes; see test_pending_changes."""

    title = models.CharField(max_length=100, unique=True)
    summary = models.TextField(blank=True)
    attachment = models.FileField(blank=True, upload_to="features")
    section = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    categories = models.ManyToManyField(Category, blank=True, related_name="features")
    published_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.title


class Licence(models.Model):
    """A MonthField next to a plain DateField, for the month field tests."""

    name = models.CharField(max_length=50)
    expires = MonthField(null=True, blank=True)
    starts = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name


class Festival(models.Model):
    """A range of days in two date fields, for the date range tests."""

    name = models.CharField(max_length=50)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.name


class Country(models.Model):
    """Countries and their cities, for the dependent choices tests."""

    name = models.CharField(max_length=50)
    code = models.CharField(max_length=2)

    def __str__(self):
        return self.name


class City(models.Model):
    name = models.CharField(max_length=50)
    country = models.ForeignKey(
        Country, on_delete=models.CASCADE, related_name="cities"
    )
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class TripStopBlock(Block):
    """A block whose city depends on its country."""

    country = models.ForeignKey(
        Country, null=True, blank=True, on_delete=models.CASCADE
    )
    city = models.ForeignKey(City, null=True, blank=True, on_delete=models.CASCADE)

    class Meta:
        limit_choices_to = {"city": models.Q(country=models.F("country"))}


class Trip(models.Model):
    """A city, cities and a region that depend on a country."""

    class Region(models.TextChoices):
        NOORD_HOLLAND = "noord-holland", "Noord-Holland"
        ZUID_HOLLAND = "zuid-holland", "Zuid-Holland"
        VLAANDEREN = "vlaanderen", "Vlaanderen"

    title = models.CharField(max_length=50)
    land = models.CharField(
        max_length=2, blank=True, choices=[("nl", "Netherlands"), ("be", "Belgium")]
    )
    country = models.ForeignKey(
        Country, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    city = models.ForeignKey(
        City, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    stops = models.ManyToManyField(City, blank=True, related_name="trips")
    region = models.CharField(max_length=20, blank=True, choices=Region.choices)
    plan = BlockField(blocks=[TripStopBlock], blank=True, default=list)

    def __str__(self):
        return self.title


class Team(models.Model):
    """Teams, projects and tasks, for the fallback tests."""

    name = models.CharField(max_length=50)
    manager = models.ForeignKey(
        "auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    def __str__(self):
        return self.name


class Project(models.Model):
    name = models.CharField(max_length=50)
    lead = models.ForeignKey(
        "auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    team = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    members = models.ManyToManyField("auth.User", blank=True, related_name="+")
    deadline = models.DateField(null=True, blank=True)
    priority = models.CharField(
        max_length=10,
        blank=True,
        choices=[("low", "Low"), ("normal", "Normal"), ("high", "High")],
    )
    hourly_rate = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    billable = models.BooleanField(null=True, blank=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name


class Task(models.Model):
    """An assignee that follows the project's lead, a reviewer copied from it."""

    title = models.CharField(max_length=50)
    project = models.ForeignKey(
        Project, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    assignee = models.ForeignKey(
        "auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewer = models.ForeignKey(
        "auth.User", blank=True, on_delete=models.PROTECT, related_name="+"
    )
    watchers = models.ManyToManyField("auth.User", blank=True, related_name="+")
    followers = models.ManyToManyField("auth.User", blank=True, related_name="+")
    due_date = models.DateField(null=True, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    priority = models.CharField(
        max_length=10,
        blank=True,
        choices=[("normal", "Normal"), ("high", "High"), ("urgent", "Urgent")],
    )
    hourly_rate = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    billable = models.BooleanField(null=True, blank=True)
    summary = models.CharField(max_length=20, blank=True)
    seo_title = models.CharField(max_length=60, blank=True)

    def __str__(self):
        return self.title


class Offer(models.Model):
    """Fields of django-money, django-countries and django-taggit."""

    name = models.CharField(max_length=50)
    price = MoneyField(
        max_digits=10,
        decimal_places=2,
        default_currency="EUR",
        currency_choices=[("EUR", "Euro"), ("USD", "US Dollar")],
        null=True,
        blank=True,
    )
    fee = MoneyField(
        max_digits=8,
        decimal_places=2,
        default_currency="EUR",
        currency_choices=[("EUR", "Euro")],
        default=0,
    )
    origin = CountryField(blank=True)
    markets = CountryField(multiple=True, blank=True)
    tags = TaggableManager(blank=True)
    labels = TagField()

    def __str__(self):
        return self.name


class UUIDUser(AbstractBaseUser):
    """A user model with a UUID primary key, for AUTH_USER_MODEL overrides."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = models.CharField(max_length=50, unique=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)

    USERNAME_FIELD = "username"

    def has_perm(self, perm, obj=None):
        return self.is_active and self.is_superuser

    def has_module_perms(self, app_label):
        return self.is_active and self.is_superuser


class Photo(models.Model):
    """An image field and a media library item: thumbnails in list rows."""

    title = models.CharField(max_length=100)
    image = models.ImageField(blank=True, upload_to="photos")
    cover = models.ForeignKey(
        "content_studio_media_library.Media",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.title

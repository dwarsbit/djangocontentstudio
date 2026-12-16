"""
Models for the Content Studio demo project.

Everything here is plain Django — no third-party packages required. The
media library models follow the documented model contract (``name``,
``tags``, ``type``, ``file``, ``folder``), so the demo exercises the media
library with a custom model instead of a framework-provided one.

At the bottom of this module a model built on the built-in ``HTMLField``
and ``BlockField`` registers itself, so the rich text and block widgets
and formats are exercised too.
"""

from django.conf import settings
from django.db import models
from django_countries.fields import CountryField
from djmoney.models.fields import MoneyField
from taggit.managers import TaggableManager

from content_studio.blocks import Block, BlockField
from content_studio.fields import ColorField, HTMLField, MonthField
from content_studio.media_library.fields import MediaField


class Category(models.Model):
    name = models.CharField(max_length=50)
    description = models.CharField(max_length=200, blank=True)
    # The label color on the site; the color picker widget.
    color = ColorField(default="#6366f1")
    # The manual order; see CategoryStudio.reorder_field.
    position = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "category"
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class MediaFolder(models.Model):
    name = models.CharField(max_length=100)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
    )

    class Meta:
        verbose_name = "media folder"
        verbose_name_plural = "media folders"

    def __str__(self):
        return self.name


class MediaItem(models.Model):
    name = models.CharField(max_length=200)
    # A list of strings, like the built-in TagField — the interface's
    # tags input and search expect a list-typed field.
    tags = models.JSONField(default=list, blank=True)
    type = models.CharField(max_length=10, default="file")
    file = models.FileField(upload_to="media/")
    alt_text = models.CharField(max_length=200, blank=True)
    size = models.PositiveIntegerField(default=0)
    # Read from the file, such as an image's width and height; see
    # MEDIA_METADATA_ATTR.
    metadata = models.JSONField(default=dict, blank=True, editable=False)
    # Set by editors, such as an image's focal point ({"focal_point":
    # {"x": 0-100, "y": 0-100}}); see MEDIA_PROPERTIES_ATTR.
    properties = models.JSONField(default=dict, blank=True)
    folder = models.ForeignKey(
        MediaFolder,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="items",
    )

    class Meta:
        verbose_name = "media item"
        verbose_name_plural = "media items"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.file and self.file.size:
            self.size = self.file.size
        super().save(*args, **kwargs)


class Article(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    # Where an article is in the editorial process: the columns of the
    # list page's board (ArticleStudio.list_views).
    class Stage(models.TextChoices):
        IDEA = "idea", "Idea"
        WRITING = "writing", "Writing"
        EDITING = "editing", "Editing"
        READY = "ready", "Ready"
        DONE = "done", "Done"

    title = models.CharField(max_length=200)
    # Filled from the title while an article is created; the SEO
    # preview shows the page's URL with it.
    slug = models.SlugField(max_length=200, blank=True)
    body = models.TextField(blank=True)
    # The search-result description, shown in the SEO preview.
    meta_description = models.CharField(max_length=200, blank=True)
    # The Dutch and German translations (ArticleStudio.translations):
    # plain columns, <field>_<language>.
    title_nl = models.CharField(max_length=200, blank=True)
    title_de = models.CharField(max_length=200, blank=True)
    slug_nl = models.SlugField(max_length=200, blank=True)
    slug_de = models.SlugField(max_length=200, blank=True)
    body_nl = models.TextField(blank=True)
    body_de = models.TextField(blank=True)
    meta_description_nl = models.CharField(max_length=200, blank=True)
    meta_description_de = models.CharField(max_length=200, blank=True)
    # A video on YouTube or Vimeo, edited with an EmbedWidget.
    video_url = models.URLField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    stage = models.CharField(max_length=20, choices=Stage.choices, default=Stage.IDEA)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="articles",
    )
    categories = models.ManyToManyField(Category, blank=True)
    cover = models.ForeignKey(
        MediaItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    featured = models.BooleanField(default=False)
    # The month of the printed magazine the article also appears in:
    # a MonthField, picked with the month grid and filtered by months.
    print_issue = MonthField(null=True, blank=True, verbose_name="print issue")
    # The days the article leads the home page: two DateFields edited as
    # one range (DateRangeWidget) and filtered by overlap
    # (DateRangeFilter). An empty end keeps it featured.
    featured_from = models.DateField(null=True, blank=True)
    featured_until = models.DateField(null=True, blank=True)
    views = models.PositiveIntegerField(default=0)
    # The soft-delete timestamp; see ArticleStudio.soft_delete.
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)
    # Set from the Publishing card; see ArticleStudio.publishing.
    published_at = models.DateTimeField(null=True, blank=True)
    unpublish_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "article"
        verbose_name_plural = "articles"
        ordering = ["-pk"]
        # Shown after the default actions in the permission matrix.
        permissions = [
            ("publish_article", "Can publish article"),
            ("feature_article", "Can feature article"),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        # The article's page on the (imaginary) site: rich text can link
        # to articles because they have one.
        return f"/blog/{self.slug or self.pk}/"


class Review(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE)
    text = models.TextField()
    stars = models.PositiveIntegerField(default=5)
    # The manual order per article; see ReviewInline.reorder_field.
    position = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "review"
        verbose_name_plural = "reviews"

    def __str__(self):
        return self.text[:20]


class SiteSettings(models.Model):
    site_name = models.CharField(max_length=100, default="Demo site")
    tagline = models.CharField(max_length=200, blank=True)
    brand_color = ColorField(default="#4f46e5")
    accent_color = ColorField(default="#f97316")
    contact_email = models.EmailField(blank=True)
    # Edited with a KeyValueWidget: {"Mastodon": "https://..."}.
    social_links = models.JSONField(default=dict, blank=True)
    # Edited with a CodeWidget: an analytics or verification snippet.
    head_code = models.TextField(blank=True)
    # Edited with a custom widget (demo/blog/studio_widgets.py): a
    # Fediverse handle such as "@demo@example.social".
    fediverse_handle = models.CharField(max_length=100, blank=True)
    # Edited with a MapWidget: {"lat": 52.37, "lng": 4.89}.
    office_location = models.JSONField(null=True, blank=True)

    class Meta:
        verbose_name = "site settings"
        verbose_name_plural = "site settings"

    def __str__(self):
        return self.site_name


class TextBlock(Block):
    body = HTMLField()

    class Meta:
        description = "Rich text with headings and lists"
        icon = "ph-bold ph-text-t"


class ImageBlock(Block):
    image = MediaField("demo_blog.MediaItem", blank=False)
    caption = models.CharField(max_length=200, blank=True)

    class Meta:
        description = "An image from the media library"
        icon = "ph-bold ph-image"
        preview = "image"


class DividerBlock(Block):
    class Meta:
        description = "A line between two parts of the page"
        icon = "ph-bold ph-minus"
        preview = "line"


class CalloutBlock(Block):
    """Text in a colored panel; demo/blog/static/blog/studio/blocks.css colors it."""

    text = HTMLField()

    class Meta:
        description = "Highlighted text in a colored panel"
        icon = "ph-bold ph-square"


class ColumnsBlock(Block):
    left = BlockField(
        blocks=[TextBlock, ImageBlock, CalloutBlock],
        text_block=TextBlock,
        blank=True,
        max_num=4,
    )
    right = BlockField(
        blocks=[TextBlock, ImageBlock, CalloutBlock],
        text_block=TextBlock,
        blank=True,
        max_num=4,
    )

    class Meta:
        description = "Two columns of blocks"
        icon = "ph-bold ph-columns"
        layout = "columns"


class CollapsibleBlock(Block):
    title = models.CharField(max_length=200)
    content = BlockField(
        blocks=[TextBlock, ImageBlock, ColumnsBlock], text_block=TextBlock, blank=True
    )

    class Meta:
        description = "A title that opens to more content"
        icon = "ph-bold ph-caret-circle-down"
        title_field = "title"


class LandingPage(models.Model):
    title = models.CharField(max_length=200)
    body = HTMLField(blank=True)
    sections = BlockField(
        blocks=[TextBlock, ImageBlock, ColumnsBlock], blank=True, max_num=20
    )

    class Meta:
        verbose_name = "landing page"
        verbose_name_plural = "landing pages"

    def __str__(self):
        return self.title


class Guide(models.Model):
    """A page written in the block editor: text with blocks in between."""

    title = models.CharField(max_length=200)
    content = BlockField(
        blocks=[
            TextBlock,
            ImageBlock,
            DividerBlock,
            CalloutBlock,
            ColumnsBlock,
            CollapsibleBlock,
        ],
        text_block=TextBlock,
        blank=True,
    )

    def __str__(self):
        return self.title


class Country(models.Model):
    name = models.CharField(max_length=60)

    class Meta:
        verbose_name_plural = "countries"

    def __str__(self):
        return self.name


class City(models.Model):
    name = models.CharField(max_length=60)
    country = models.ForeignKey(
        Country, on_delete=models.CASCADE, related_name="cities"
    )
    # Hosts the city's meetups that have no host of their own.
    host = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        verbose_name_plural = "cities"

    def __str__(self):
        return self.name


class Meetup(models.Model):
    """
    A meetup in a city of its country: the city picker only offers the
    chosen country's cities (dependent choices, see MeetupStudio). Without
    a host of its own, the city's host hosts it (a fallback value).
    """

    title = models.CharField(max_length=100)
    country = models.ForeignKey(
        Country, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    city = models.ForeignKey(
        City, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    starts_at = models.DateTimeField(null=True, blank=True)
    host = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    # The title search engines show; the meetup's title until it is set.
    seo_title = models.CharField("SEO title", max_length=60, blank=True)

    def __str__(self):
        return self.title


class Gear(models.Model):
    """
    Travel gear the magazine sells: a price in euros, dollars or pounds
    (django-money), where it is made and where it ships (django-countries)
    and tags (django-taggit).
    """

    name = models.CharField(max_length=100)
    price = MoneyField(
        max_digits=10,
        decimal_places=2,
        default_currency="EUR",
        currency_choices=[("EUR", "Euro"), ("USD", "US Dollar"), ("GBP", "Pound")],
        null=True,
        blank=True,
    )
    made_in = CountryField(blank=True)
    ships_to = CountryField(multiple=True, blank=True)
    tags = TaggableManager(blank=True)

    class Meta:
        verbose_name_plural = "gear"

    def __str__(self):
        return self.name

---
name: django-content-studio
description: Set up and configure Django Content Studio, a modern alternative to the classic Django admin. Use when a Django project uses or adds django-content-studio (content_studio in INSTALLED_APPS, ModelStudio, ContentStudioSite), to register models, lay out list and edit pages, pick widgets and formats, add conditional fields, dependent choices, dashboards, menu links, analytics, the media library, block fields, or CMS apps such as publishing, review, previews, translations, comments, backups and the status page.
---

# Django Content Studio

Content Studio is a modern alternative to the classic Django admin. It
manages the models a project already has: register a plain Django model with
a studio and editors get a list page, an edit page, a dashboard and a media
library. Everything is configured in Python; there is no frontend code to
write.

The documentation is at https://djangocontentstudio.org. Every page is also
available as Markdown, for example
https://djangocontentstudio.org/docs/edit-page.md, and all pages together in
https://djangocontentstudio.org/llms-full.txt. Read the page for a feature
before using an option this skill does not show.

## Ground rules

- **Use the public API only.** The supported names are listed on
  https://djangocontentstudio.org/docs/public-api.md. Do not import from
  `content_studio.utils`, `serializers`, `viewsets`, `views`, `router` or
  other modules that are not listed, and do not call the admin's internal
  REST endpoints. For an API for your own clients, use django-headless.
- **Built-in types first.** Custom component types and dashboard widget
  types are not supported: subclass the built-in ones. Custom widgets and
  formats are: a `CustomWidget` or `CustomFormat` subclass sets
  `component` (the name a static ES module registers with
  `registerWidget`/`registerFormat` from `"@content-studio/admin"`) and
  `js` (the module's static path). The module imports `react` and
  `@content-studio/ui` from the admin, never its own copy. See
  https://djangocontentstudio.org/docs/custom-widgets.md.
- **Plain Django first.** Every feature works with plain Django models and
  fields. The built-in fields (`content_studio.fields`) and base models
  (`content_studio.models`) are optional. Never import the `blueprint`
  package.
- **Run `python manage.py check` after every change.** The system checks
  (`content_studio.E001`–`E074`, `W001`–`W046`, all listed on
  https://djangocontentstudio.org/docs/system-checks.md) report most configuration
  mistakes: unknown fields, required fields missing from the form, duplicate
  IDs, wrong widget types. Treat warnings as bugs.

## Install

```bash
pip install django-content-studio
# Optional extras: "django-content-studio[excel]" for .xlsx exports,
# "django-content-studio[huey]" for the Huey task dashboard.
```

```python
# mysite/settings.py
INSTALLED_APPS = [
    "django.contrib.admin",  # keep it: Content Studio logs activity with it
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",  # required
    "content_studio",
    "blog",
]
```

```python
# mysite/urls.py
from django.urls import include, path

urlpatterns = [
    path("admin/", include("content_studio.urls")),
]
```

Then run `python manage.py init_content_studio` (non-interactive:
`--no-input`, plus `--media-item`, `--media-folder`, `--tenant` as
`app_label.Model` and `--login-backend`). It writes `mysite/studio.py` with
a site and adds `CONTENT_STUDIO = {"ADMIN_SITE": "mysite.studio.admin_site"}`
to the settings. Only active staff users can log in, as in the classic
Django admin. All settings: https://djangocontentstudio.org/docs/settings.md.

## Register a model

Registrations go in the app's `admin.py`, with `content_studio.register`
(not `django.contrib.admin.register`: the classic Django admin's registry is
not read). Name studios after the model: `ArticleStudio`.

```python
# blog/admin.py
from content_studio import register
from content_studio.admin import InlineModelStudio, ModelStudio

from .models import Article, Review


class ReviewInline(InlineModelStudio):
    model = Review
    table_display = ["text", "stars"]


@register(Article)
class ArticleStudio(ModelStudio):
    table_display = ["title", "status", "published_at"]
    list_filter = ["status"]
    search_fields = ["title"]
    ordering = ["-published_at"]
    icon = "ph-bold ph-article"
    inlines = [ReviewInline]
```

Common studio options: `table_display`, `list_filter`, `search_fields`,
`sortable_by`, `ordering`, `list_per_page`, `list_count` (`"estimated"`
or `"none"` for large tables), `list_description`, `list_views`
(`["table", "list", "calendar"]`, `"calendar"` being the publishing
date's calendar, or `CalendarView("field", end=None)` from
`content_studio.list_views` for another date, and `BoardView("field")`
for a board by a choice field or foreign key, whose field must be on the
edit page for dragging, and `"gallery"`, image tiles that need a
`thumbnail` role) with `list_item_display`, `soft_delete`,
`reorder_field` and `reorder_scope`, `allow_duplication` and
`duplicate_inlines`, `export_fields` or `allow_export`, `import_fields`
or `allow_import` (CSV, Excel or JSON; rows matched on `import_id_fields`,
the primary key by default; relations by `import_lookups`, e.g.
`{"author": "username"}`), `edit_width`
(`"default"` or `"wide"`), `readonly_fields`, `prepopulated_fields`,
`exclude`, `is_singleton`, `presence`, `comments`, `recover_changes` and
`recover_changes_exclude` (unsaved edits are kept in the editor's browser
and offered back; `False` or excluded fields for sensitive data),
`detect_conflicts` (default `True`: a save keeps fields someone else saved
since the page opened and asks about fields both changed; `False` lets the
last save win) and `icon`.

`list_filter` takes field names, paths across relations
(`"author__country"`) and filter classes: subclass
`content_studio.filters.ListFilter` with `title`, `parameter_name`,
`options` or `get_options(request)`, optional `multiple = True`, and
`queryset(request, queryset, value)`. Django's `SimpleListFilter` classes
work unchanged. `DateRangeFilter("starts_on", "ends_on", title=...)`
filters a range kept in two `DateField`s on the days it overlaps (an
empty end counts as still running). Date filters offer presets such as
Today and Last 7 days.

Hooks, as in the classic Django admin: `has_view_permission`,
`has_add_permission`, `has_change_permission`, `has_delete_permission`
(each `(request, obj=None)`), `get_queryset(request)`,
`get_readonly_fields(request, obj=None)`,
`get_prepopulated_fields(request, obj=None)`,
`get_list_item_display(obj, request)`, `get_relation_display(obj, request)`
(returns a `RelationDisplay`), `get_duplicate_initial(request, obj)` and
`get_created_result(request, obj)`.

Save hooks, as in the classic Django admin (also on inline studios):
`save_model(request, obj, data, change)` (default `obj.save()`),
`save_related(request, obj, data, change)` (sets the many-to-many fields),
`delete_model(request, obj)` and `delete_queryset(request, queryset)` (the
Delete bulk action). `data` maps the written fields to their values; there is
no form. Call `super()` to keep the default. Raise Django's `ValidationError`
to refuse: nothing is stored and the editor sees the message. Moving to the
trash and restoring do not call them.

Icons are Phosphor bold icons everywhere: `"ph-bold ph-<name>"`.

Docs: https://djangocontentstudio.org/docs/registering-models.md and
https://djangocontentstudio.org/docs/permissions.md.

## List page

`table_display` takes field names, model properties, studio methods and
`TableColumn(field, header=None, format=None)`. A studio method column takes
`(obj, request)`. Only columns backed by a model field are sortable.

```python
# blog/admin.py
from content_studio import register
from content_studio.actions import bulk_action
from content_studio.admin import ModelStudio
from content_studio.form import TableColumn
from content_studio.formats import BadgeFormat, NumberFormat
from content_studio.signals import record_change

from .models import Article


@register(Article)
class ArticleStudio(ModelStudio):
    table_display = [
        "title",
        TableColumn(
            field="status",
            format=BadgeFormat(colors={"draft": "gray", "published": "green"}),
        ),
        TableColumn(field="get_word_count", header="Words", format=NumberFormat),
    ]
    soft_delete = "removed_at"  # a nullable date(time) field: deleting trashes
    export_fields = ["title", "status", "published_at"]

    def get_word_count(self, obj, request):
        return len(obj.body.split())

    @bulk_action(label="Publish", icon="ph-bold ph-paper-plane-tilt")
    def publish(self, request, queryset):
        articles = list(queryset)
        queryset.update(status=Article.Status.PUBLISHED)
        for article in articles:
            record_change(request, article, "updated", "Published.")
        return len(articles)
```

Bulk actions need change permission unless `allowed_permissions` says
otherwise, and record nothing in the history by themselves: call
`record_change`. With `fields=[...]` an action asks for values in a dialog
first and the method takes a third argument, `data`: model field names
validate like the edit page, `Field(name, form_field=forms.CharField())`
adds other inputs, `when=` takes `Q` over the dialog's values. `Button`
takes the same `fields` (`handle(obj, request, data)`). `row_actions` picks
the actions in each list row's ⋯ menu (default `["duplicate", "delete"]`,
duplicate only with `allow_duplication`); `edit_actions` picks the
`@bulk_action` methods in the edit page's ⋯ menu (default none). For
setting fields on the selection, prefer `bulk_edit = ["status", "author"]`
over a custom action: the bulk bar's built-in Edit sets them on every
selected object through the edit page's save (hooks, validation, history),
all or nothing, with Add/Remove/Replace for many-to-many fields (check
E074). Docs: https://djangocontentstudio.org/docs/list-page.md.

## Edit page

`edit_main` and `edit_sidebar` lay out the edit page with the building
blocks in `content_studio.form`:

- `Field(name, col_span=1, label=None, readonly=False, widget=None, when=None, limit_choices_to=None)`;
  a plain string is short for `Field(name)`.
- `FieldLayout(fields=[...], columns=1)`: fields side by side.
- `FormSet(title="", description="", fields=[...], when=None)`: a titled card.
- `FormSetGroup(label, formsets=[...], when=None)`: a tab of form sets.
- Components: `Title`, `Subtitle`, `Text` (Markdown), `Callout`
  (`variant="info" | "success" | "warning" | "danger"`), `Link`,
  `ButtonLink`, `Button`, `ActivityLog`, `SEOPreview` and, from
  `content_studio.analytics`, `Analytics`.
- `edit_header`: buttons and links next to the save button (no text
  components, no fields).
- `view_on_site`: the header's "View on site" button, shown when the model
  has `get_absolute_url()` (through the studio's `get_link_url`). `False`
  hides it; a `view_on_site(self, obj)` method returns the URL, or `None`
  to hide it for that object (`E045` for anything else).

```python
# blog/admin.py
from django.db.models import Q

from content_studio import register, widgets
from content_studio.admin import ModelStudio
from content_studio.form import ActivityLog, Button, Callout, Field, FormSet

from .models import Article


class PublishButton(Button):
    label = "Publish"
    icon = "ph-bold ph-paper-plane-tilt"
    confirm = "Publish this article?"
    allowed_permissions = ["change"]

    def is_visible(self, obj, request):
        return obj.status != Article.Status.PUBLISHED

    def handle(self, obj, request):
        obj.status = Article.Status.PUBLISHED
        obj.save(update_fields=["status"])
        return "Published."


@register(Article)
class ArticleStudio(ModelStudio):
    edit_main = [
        FormSet(
            title="Content",
            fields=[
                "title",
                Field("status", col_span=1),
                Field("body", widget=widgets.TextAreaWidget(rows=12)),
            ],
        ),
        FormSet(
            title="Publishing",
            fields=["published_at"],
            when=Q(status=Article.Status.PUBLISHED),
        ),
    ]
    edit_sidebar = [
        Callout("Published articles change on the site when you save."),
        Field("featured", widget=widgets.SwitchWidget),
        PublishButton(),
        ActivityLog(),
    ]
    edit_header = [PublishButton(component_id="0f9a2c1e-3b7d-4c55-9a1e-2f6b8d4c7e10")]
```

Every required model field must be on the form (`edit_main` or
`edit_sidebar`): the edit page only saves what it shows. Saving runs
`Model.clean()`, the unique checks and `Meta.constraints`, like the classic
admin: an error keyed by a field on the form shows under it, any other
error above the form. Subclass a text
component and override `get_text(obj, request)` for text that depends on the
object; subclass `Link`/`ButtonLink` and override `get_url(obj, request)`.
Two components of the same class and settings on one studio need an
explicit `component_id` (a fixed UUID string).

Docs: https://djangocontentstudio.org/docs/edit-page.md.

### Conditional fields

`when=` on a `Field`, a component, a `FormSet` or a `FormSetGroup` shows it
only while the form's values match a Django `Q` object. The edit page
applies it while the editor types.

- Combine with `&`, `|`, `~`. Values: literals, choices, model instances,
  `F("other_field")`, `Now()` (from `django.db.models.functions`), also
  `Now() + timedelta(days=7)`.
- Lookups: `exact`, `iexact`, `in`, `isnull`, `gt`, `gte`, `lt`, `lte`,
  `range`, `contains`, `icontains`, `startswith`, `istartswith`, `endswith`,
  `iendswith`.
- Only the model's own fields: no `author__username`, no
  `published_at__year`. A foreign key compares by primary key
  (`Q(author=3)`); an empty text field equals `""`.
- A hidden field is not saved and not required. A required field that only
  shows under a condition makes creating fail (`W024`): give it a default,
  `blank=True` or `null=True`.
- Conditions are not permissions; use `readonly_fields` and the permission
  hooks to restrict editors.

For a rule a `Q` cannot express, subclass `Condition` from
`content_studio.form`, list the values it reads in `fields` and implement
`check(self, values, request)`. It runs on the server while the editor
types and again on save, so keep it fast and free of side effects.
`Condition` instances combine with `Q` objects: `when=~Q(body="") & ~MeetsHouseStyle()`.

### Dependent choices

`Field(name, limit_choices_to=...)` limits a field's options by other
values of the same form (Country, then City):

- `ForeignKey`/`ManyToManyField`: a `Q` over the related model, with
  `F("<form field>")` for a form value: `Q(country=F("country"))`. Any
  lookup of the related model works; `F()` gives a primary key (a list for
  many-to-many).
- Python rules: subclass `ChoiceFilter` (`fields = [...]`,
  `filter(self, queryset, values, request)` narrows the queryset).
- Fields with `choices`: `DependentChoices("land", {"nl": [...], "be": [...]})`;
  keys are the other field's values (primary keys for a relation).
- Blocks: `Meta.limit_choices_to = {"city": Q(country=F("country"))}`.
- The editor disables the field (with a hint) until the values it reads are filled in,
  clears a value that no longer fits (with a note), and saving rejects a
  value that does not fit. Checks: `E071` (cannot work), `W046` (reads a
  field not on the edit page).

### Fallback values

`fallbacks = {"editor": Fallback("category.editor", label="Category editor"), "seo_title": Fallback("title")}`
(`from content_studio.fallbacks import Fallback`) makes an empty field fall
back to a value from elsewhere:

- The path follows `ForeignKey`/`OneToOneField` with dots and ends in a
  field of the same kind: a relation or many-to-many field to the same
  model, text, a number, a date/time, a nullable boolean. One field reads
  the object itself. Give several paths to try them in order.
- Empty means null, `""` or no many-to-many items. Choice fields skip values
  they do not have. Translated fields falling back to translated fields of
  the object do so per language.
- By default it is a rule: the field stays empty (needs `blank=True`, and
  `null=True` except for text and many-to-many) and the editor shows the
  resolved value greyed out (a text input's placeholder) in the form and
  list, with `label` as an optional badge.
  `fallback.resolve(obj)` gives the value in code.
- `on_save=True` copies the value into the field on every save while it is
  empty (needs `blank=True`; a non-null field refuses the save when no path
  has a value; long text is cut to `max_length` with an ellipsis).
- Check: `E072`.

## Widgets

Content Studio picks a widget from the field type (`CharField` →
`InputWidget`, `TextField` → `TextAreaWidget`, `ForeignKey` →
`ForeignKeyWidget`, `DateTimeField` → `DateTimeWidget`, `JSONField` →
`JSONWidget`, fields with choices → a select, and so on). Override per
field with `Field(name, widget=...)`, as a class or an instance with
keyword options. Options are validated when the studio is defined; they
guide editors but do not validate input, so add model validators for
rules.

Widgets to choose (all in `content_studio.widgets`):

| Widget | For |
|--------|-----|
| `SwitchWidget` | `BooleanField` as a toggle |
| `ToggleGroupWidget`, `RadioButtonWidget`, `SelectWidget` | fields with choices |
| `InputWidget(placeholder, prefix, suffix, min_value, max_value, step, show_count, recommended_length)` | text and numbers |
| `TextAreaWidget(rows, placeholder, show_count, recommended_length)` | `TextField` |
| `MarkdownWidget`, `CodeWidget(language="css" \| "html" \| "javascript" \| "json")` | Markdown or code in a `TextField` |
| `RichTextWidget(features, heading_levels, link_models, image_sizes)` | `HTMLField`; features include `image` (media library) and `table`; render with `{{ value\|rich_text }}` |
| `SliderWidget(min_value, max_value, step=1, suffix=None)`, `RatingWidget(max_value=5)` | numbers |
| `DateWidget` / `DateTimeWidget(min_date, max_date)`, `DurationWidget(show_days, show_seconds)` | dates, durations |
| `MonthWidget(min_date, max_date)` | a month and year: `MonthField`, or a `DateField` that saves the month's first day |
| `DateRangeWidget(end_field, presets, min_date, max_date)` | a range of days in one picker: on the first day's `DateField` with `end_field` (fills both, an optional end saves an open range, refuses an end before the start), or one `{lower, upper}` value such as a Postgres `DateRangeField`; presets such as `today`, `this_week`, `next_month`, `last_7_days` (E070) |
| `PasswordWidget(write_only=False)` | secrets such as API keys |
| `EmailWidget`, `URLWidget`, `PhoneWidget`, `EmbedWidget` | addresses, phone numbers, oEmbed URLs |
| `KeyValueWidget`, `ListWidget`, `MapWidget(lng_field, center, zoom)` | `JSONField` dicts, lists, locations (also the defaults for PostgreSQL `HStoreField` and `ArrayField`) |
| `RangeWidget` | PostgreSQL `IntegerRangeField`, `BigIntegerRangeField`, `DecimalRangeField`, `DateTimeRangeField` (default): from and to, either open; integer "to" is inclusive (1 to 5 is saved as `[1,6)`); a `DateRangeField` gets `DateRangeWidget` with an inclusive last day |
| `ColorPickerWidget(show_input, swatches)`, `IconPickerWidget` | colors, Phosphor icon classes |
| `CoverImageWidget(aspect_ratio, min_width, min_height)` | a `MediaField` cover image |
| `FileWidget` | `FileField`, `ImageField` |
| `ForeignKeyWidget(allow_create=True)`, `ManyToManyWidget(allow_create=True)` | relations; `allow_create=False` turns off creating and editing related objects from the picker |
| `TagWidget(suggestions=False)` | `TagField`; `suggestions=True` suggests the tags already saved in the field while typing |
| `MoneyWidget`, `CountryWidget` | defaults for django-money `MoneyField` (amount + currency picker from `currency_choices`) and django-countries `CountryField` (searchable, flags, `multiple=True` as pills) |

Third-party fields need no setup beyond the packages themselves: django-money
`MoneyField` → `MoneyWidget`/`MoneyFormat`, django-countries `CountryField` →
`CountryWidget`/`CountryFormat`, django-taggit `TaggableManager` →
`TagWidget(suggestions=True)`/`TagFormat`. All three filter in `list_filter`
(amount range, countries, tag names); search tags with `tags__name` in
`search_fields`.

Relation pickers create related objects: when the related model is
registered with a studio and the editor may add to it, the picker ends
with "New <model>", which opens that studio's create form in a dialog
(the typed text fills its first `search_fields` entry) and chooses the
saved object. Chosen objects open in the same dialog to edit them.

To change the default for a field type, extend the site's
`default_widget_mapping` (`{**ContentStudioSite.default_widget_mapping, models.EmailField: widgets.InputWidget}`).
Docs: https://djangocontentstudio.org/docs/widgets.md.

## Formats

Formats (in `content_studio.formats`) show values on the list page and in
read-only fields. Defaults follow the field type. Use them in
`TableColumn(format=...)` or the site's `default_format_mapping`:
`NumberFormat(decimals, compact, prefix, suffix)`, `CurrencyFormat("EUR")`,
`PercentFormat(fraction=False)`, `BadgeFormat(colors={...})` (colors
`gray`, `blue`, `green`, `yellow`, `red`, `purple`),
`DateFormat(style="short" | "medium" | "long", highlight_past=None, highlight_future=None)`,
`DateTimeFormat(relative=False, highlight_past=None, highlight_future=None)`,
`MonthFormat(style="long" | "short" | "numeric", highlight_past=None, highlight_future=None)`
(each highlight a `formats.Highlight(color, label=None)` with a badge color,
such as `Highlight("blue", _("Scheduled"))`),
`DateRangeFormat(end_field, style="short" | "medium" | "long", show_length=False, highlight_past, highlight_future, highlight_current)` (Dec 3 – 9, 2026; "From …" for an open end; automatic on a two-field `DateRangeWidget` column; highlights for ended, upcoming and running ranges), `TextFormat(max_length, lines)`,
`DurationFormat(style)`, `ProgressFormat(max_value=100)`,
`BooleanFormat(labels=("In stock", "Sold out"), colors=("green", "red"))`,
`CodeFormat`, `FileSizeFormat`, `KeyValueFormat` (`HStoreField`), `RangeFormat` (number ranges: 1–5, ≥ 18),
`MoneyFormat(decimals, compact)` (django-money, each row in its own currency),
`CountryFormat(show="name" | "code" | "flag")` (django-countries). Docs:
https://djangocontentstudio.org/docs/widgets.md#formats.

## The site: menus, dashboard, extensions

Subclass `ContentStudioSite` in its own module, so `admin.py` modules can
import it, and point `ADMIN_SITE` at the instance.

```python
# mysite/studio.py
from django.core.cache import cache

from content_studio.admin import ContentStudioSite, ModelGroup
from content_studio.dashboard import Dashboard
from content_studio.dashboard.activity_log import ActivityLogWidget
from content_studio.dashboard.statistic import StatisticWidget
from content_studio.extensions import (
    DashboardPage,
    IFramePage,
    MainMenuButton,
    MainMenuLink,
    UserMenuLink,
)

from blog.models import Article, Category, Redirect, SiteSettings


class PublishedArticlesWidget(StatisticWidget):
    def get_data(self, request):
        return {
            "title": "Published articles",
            "value": Article.objects.filter(status="published").count(),
            "icon": "ph-bold ph-check-circle",
        }


class ClearCacheButton(MainMenuButton):
    label = "Clear cache"
    icon = "ph-bold ph-broom"
    confirm = "Clear the cache for every visitor?"

    def is_visible(self, request):
        return request.user.is_superuser

    def handle(self, request):
        cache.clear()
        return "The cache is cleared."


class BlogStudioSite(ContentStudioSite):
    model_groups = [
        ModelGroup("content", icon="ph-bold ph-article", models=[Article, Category]),
        # A group can hold one level of subgroups and MainMenuLink/MainMenuButton
        # entries, which then show in the group instead of at the top (E073).
        ModelGroup(
            "site",
            label="Site",
            models=[SiteSettings, ModelGroup("seo", label="SEO", models=[Redirect])],
            collapsed=True,
        ),
    ]
    dashboard = Dashboard(widgets=[PublishedArticlesWidget(), ActivityLogWidget()])
    extensions = [
        MainMenuLink(
            url="https://status.example.com",
            label="Status",
            icon="ph-bold ph-heartbeat",
        ),
        ClearCacheButton(),
        IFramePage(
            path="reports/", iframe_url="https://metabase.example.com/dashboard/1"
        ),
        DashboardPage(
            path="stats/",
            title="Statistics",
            dashboard=Dashboard(
                widgets=[
                    PublishedArticlesWidget(
                        widget_id="5b0c7d7e-8a59-4a39-9a0a-4e1b2f8f1c21"
                    )
                ]
            ),
        ),
        UserMenuLink(
            url="https://help.example.com", label="Help", icon="ph-bold ph-question"
        ),
    ]


admin_site = BlogStudioSite()
```

- **Dashboard widgets** subclass a built-in widget and implement
  `get_data(request)`, returning a dict (or a DRF serializer):
  `StatisticWidget` (`value`, `title`, `prefix`, `suffix`, `trend`,
  `trend_sentiment`, `trend_label`, `icon`, `footnote`, `series`,
  `max_value`; class attribute `number_format`), `ContentListWidget`
  (`title`, `content`: items with `model` like `"blog.article"`, `id`,
  `title`, optional `description`, `status`, `status_variant`,
  `thumbnail`, `timestamp`), `ScheduledTasksWidget` (`tasks`).
  `ActivityLogWidget` and `SpacingWidget(col_span)` need no data.
  `col_span` and `refresh_interval` (seconds) are class attributes.
  Widget IDs must be unique across the start page and every
  `DashboardPage`: pass `widget_id` for a second widget of the same class.
- **Menus**: `MainMenuLink` / `UserMenuLink` (`url`, `label`, `icon`,
  `color`, `weight`) and `MainMenuButton` / `UserMenuButton` (implement
  `handle(request)`, return a message or a `ButtonResult`). Override
  `is_visible(request)` to limit who sees them. A `url` is a page of the
  admin (`"/reports/"`) or an `http(s)` URL.
- **Pages**: `IFramePage(path, iframe_url, sandbox=...)`,
  `DashboardPage(path, title, dashboard, description=None)`, and
  `TaskDashboard(adapter=...)` from `content_studio.dashboard.tasks` with a
  `TaskAdapter` subclass, or `HueyAdapter()` from
  `content_studio.contrib.huey`. Paths of the admin's own pages, such as
  `content/` and `media-library/`, are taken.
- Two identical extensions need an `extension_id` (a fixed UUID).

Docs: https://djangocontentstudio.org/docs/dashboard.md and
https://djangocontentstudio.org/docs/extensions.md.

## Analytics

```python
# mysite/studio.py
from django.conf import settings

from content_studio.admin import ContentStudioSite
from content_studio.analytics import (
    AnalyticsExtension,
    AnalyticsLink,
    AnalyticsPage,
    AnalyticsStatisticWidget,
    UmamiProvider,
)
from content_studio.dashboard import Dashboard


class BlogStudioSite(ContentStudioSite):
    dashboard = Dashboard(widgets=[AnalyticsStatisticWidget(metric="visitors")])
    extensions = [
        AnalyticsExtension(
            provider=UmamiProvider(
                website_id=settings.UMAMI_WEBSITE_ID,
                api_key=settings.UMAMI_API_KEY,
            ),
        ),
        AnalyticsPage(),
        AnalyticsLink(),
    ]


admin_site = BlogStudioSite()
```

Add `Analytics(path_field="slug", path_prefix="/blog/", path_suffix="/")`
to a studio's `edit_sidebar` (compact) or `edit_main` (full report) to show
the object's page statistics. `AnalyticsTopPagesWidget(limit=5)` lists the
top pages. Exactly one `AnalyticsExtension` is required for any of these
(`E037`). For another tool, subclass `AnalyticsProvider`. Keep the API key
in a setting read from the environment. Docs:
https://djangocontentstudio.org/docs/analytics.md.

## Content fields, media and blocks

- **Built-in fields** (`content_studio.fields`): `HTMLField` (sanitized
  rich text), `TagField`, `HashTagField`, `FlexField` (JSON with a schema),
  `MultipleChoiceField`, `URLPathField`, `ColorField(color_format="hex", alpha=False)`,
  `MonthField` (a `DateField` that saves the first day of the month).
- **Base models** (`content_studio.models`): `ContentModel`,
  `SingletonModel`, `SoftDeletableModel` (`removed_at`), `ManualOrderModel`
  (`order_key`), `TimeStampedModel`, `UUIDModel`, `EditorModel`.
- **Media library**: set `MEDIA_LIBRARY_MODEL` (and optionally
  `MEDIA_LIBRARY_FOLDER_MODEL`) to your own models, or add
  `"content_studio.media_library"` to `INSTALLED_APPS` and use
  `"content_studio.media_library.models.Media"` and `...Folder`. Then use
  `MediaField(to)` / `ManyMediaField(to)` from
  `content_studio.media_library.fields` on your models. Thumbnails need
  the `images` extra (Pillow); PDFs also the `pdf` extra and videos the
  `ffmpeg` program (`FFMPEG_BINARY`), made by a Django task after upload;
  `content_studio_thumbnails` makes missing ones. Docs:
  https://djangocontentstudio.org/docs/media-library.md.
- **Block fields**: `BlockField(blocks=[TextBlock, ImageBlock], max_num=20)`
  from `content_studio.blocks`, where each block subclasses `Block` and
  declares plain model fields. Blocks are not models (no migrations). No
  `ManyToManyField`, `ManyMediaField` or `FileField` in a block: use a
  `MediaField`. Render with `{% load content_studio %}{% render_blocks page.sections %}`.
  `text_block=TextBlock` (a block with one `HTMLField`) makes it a
  document editor with text between blocks and a `/` menu; without it
  the field is a list of cards. Block `Meta`: `layout = "columns"`,
  `title_field = "title"`, `preview = "line" | "image" | "text"` or a
  `CustomBlockPreview`. Nesting depth: `BLOCK_MAX_DEPTH` (default 3) or
  `BlockField(max_depth=...)`. In the document editor a block's
  `HTMLField`s are typed in place; style blocks by type with
  `BLOCK_EDITOR_CSS` (`.cs-block[data-block-type="callout"]`), and by
  the values of choice and boolean fields as `data-block-<field>`
  (`.cs-block[data-block-color="yellow"]`, W049 for a field named
  `type` or `id`). Every block field and rich text field has a focus mode
  button (Ctrl+Shift+F): the same editor full screen, without
  configuration.
  Docs: https://djangocontentstudio.org/docs/block-fields.md.

## Other features

Each is optional and has its own page. The CMS building blocks (media
library, publishing, review, previews, translations, history, comments,
notifications, webhooks, analytics, captcha, status, health checks,
backups, email activity, audit log, error reports) are listed with the app
or setting that switches each on at https://djangocontentstudio.org/docs/apps.md.
Task walkthroughs are under https://djangocontentstudio.org/docs/guides/set-up.md
(also `moving-from-django-admin`, `forms`, `displaying-content`,
`deploying`).

- Draft, publish and scheduling (`publishing = "published_at"` or
  `Publishing(published_at, unpublish_at=, status=, status_values=)` on a
  studio, `PublishableModel` with `.live()`; the site filters with
  `live()`; a Can publish permission; `content_studio_publish` from cron
  or Huey records what went live; E054):
  https://djangocontentstudio.org/docs/publishing.md
- Review and approval before publishing (`"content_studio.review"` app,
  `review = True` or `Review(required=, self_approval=)` on a studio with
  publishing; editors submit, people who may publish approve, which
  publishes or schedules, or request changes; `get_reviewers`,
  `on_submit_for_review`, `on_review`, `review_submitted`/`review_decided`
  signals, `ReviewQueue` dashboard widget; E058):
  https://djangocontentstudio.org/docs/review.md
- Previews and shared draft links (on a studio with publishing; the site
  shows drafts with `previewable(request, queryset)` from
  `content_studio.previews` instead of `live()`, and
  `{% preview_banner %}`; shared links need the `"content_studio.previews"`
  app and `PreviewMiddleware`; a Can share permission; `preview = False`
  turns it off; E056, W031):
  https://djangocontentstudio.org/docs/previews.md
- Translated content (`translations = ["title", "body"]` on a studio with
  `title_nl`-style columns, or `Translations(fields, languages=, required=,
  adapter=)`; django-modeltranslation and django-parler models are
  detected; `CONTENT_LANGUAGES`; a language menu on the edit and list
  pages, `TranslationStatus()` for the sidebar, `MissingTranslationFilter`;
  E055, W030): https://djangocontentstudio.org/docs/translations.md
- Webhooks (`"content_studio.webhooks"` app, `DeployButton`):
  https://djangocontentstudio.org/docs/webhooks.md
- Notifications (`"content_studio.notifications"` app, `register_event`,
  `notify`): https://djangocontentstudio.org/docs/notifications.md
- Internal comments and @mentions on the edit page (`"content_studio.comments"`
  app, `comments = False`, `has_comment_permission`, `add_comment`,
  `comment_added`): https://djangocontentstudio.org/docs/comments.md
- History with field-level diffs and restore (`"content_studio.history"`
  app, `HISTORY_MAX_VERSIONS`, shown by the `ActivityLog` component):
  https://djangocontentstudio.org/docs/history.md
- Preferences on the profile page, such as the default save action of
  edit pages (`"content_studio.preferences"` app):
  https://djangocontentstudio.org/docs/profile.md
- Main menu favorites and recent pages (`MAIN_MENU_FAVORITES`,
  `MAIN_MENU_RECENT`; favorites follow the editor with the preferences app):
  https://djangocontentstudio.org/docs/main-menu.md
- Multi-tenancy (`TENANT_MODEL`, `ContentStudioSite.get_tenants`):
  https://djangocontentstudio.org/docs/multi-tenancy.md
- Login backends, sessions and password reset:
  https://djangocontentstudio.org/docs/authentication.md
- The profile page (every editor's own changes, details, and a Security
  tab with password, two-factor and sessions;
  `ContentStudioSite.profile_fields` picks the user model fields editors
  may change, default `first_name`, `last_name`, `email`; the optional
  `content_studio.contrib.sessions` lists where the editor is logged in,
  with log out per session and everywhere else, and
  `SESSIONS_NEW_DEVICE_EMAIL` emails a login from a new browser; check
  W048):
  https://djangocontentstudio.org/docs/profile.md
- User management (adding a user emails an invite to set their password,
  admins send password links or set a password; staff who are not
  superusers cannot change `is_superuser`, nor a superuser's email or
  password; permissions are picked in a matrix and staff only grant what
  they have, and on a user the matrix marks what groups give; default
  `UserStudio` and `GroupStudio` in `content_studio.user_studios` to
  subclass, whose user page has a superuser-only Notifications tab):
  https://djangocontentstudio.org/docs/users.md
- The system status page (`content_studio.contrib.status`: services,
  recent and recurring tasks, and maintenance commands superusers run
  from the page; apps add theirs with `status.register_service()` and
  `status.register_command()` in `AppConfig.ready()`, and
  `ContentStudioSite.has_command_permission(request, command)` decides
  who runs them; run `migrate` after adding the app):
  https://djangocontentstudio.org/docs/system-status.md
- Settings from environment variables (`from
  content_studio.contrib.settings import configure`, then
  `configure(globals(), base_dir=BASE_DIR)` near the top of `settings.py`;
  `DJANGO_SECRET_KEY` is required; `DATABASE_URL`, `CACHE_URL`,
  `TASKS_URL`, `EMAIL_URL`, `SITE_URL`, `NUM_PROXIES`, `S3_BUCKET`,
  `LOG_FORMAT` and more; dicts like `CONTENT_STUDIO` assigned before the call are merged one
  level deep, settings after it override; `sections=[...]` for your own
  variables; the `"content_studio.contrib.settings"` app adds deploy checks
  E065, W040-W042 and creates `db://` cache and queue tables on migrate;
  extras `[server]` and `[s3]`):
  https://djangocontentstudio.org/docs/environment-settings.md
- Health checks for containers (`path("", include("content_studio.health.urls"))`
  at the site root: `/healthz`, `/readyz` (database, cache), `/statusz`
  (plus the worker); `HealthCheckMiddleware` above `SecurityMiddleware`
  answers the first two before the Host check; a worker heartbeat on
  Huey, or `content_studio.health.beat()` from another scheduler;
  `manage.py content_studio_worker_alive` for the worker container):
  https://djangocontentstudio.org/docs/health-checks.md
- Automatic database backups (`content_studio.contrib.backups`: a gzipped
  fixture per database in `BACKUP_STORAGE` on `BACKUP_SCHEDULE`, a cron
  expression run by Huey or by `content_studio_backup` from cron; the
  newest `BACKUP_KEEP` are kept; superusers restore a backup or an
  uploaded `dumpdata` file on the Backups page (`has_restore_permission`),
  or run `content_studio_restore`; `BACKUP_TABLES` adds tables no model
  owns, such as Umami's (`["umami.*"]`), rows only;
  keep the storage private, `manage.py check` errors with E052 if it may
  be public):
  https://djangocontentstudio.org/docs/backups.md
- Email activity (`content_studio.contrib.email_activity`: set
  `EMAIL_BACKEND` to its logging backend and the real one in
  `EMAIL_DELIVERY_BACKEND`; every email is logged without its body, kept
  `EMAIL_ACTIVITY_KEEP_DAYS`, masked with `EMAIL_ACTIVITY_MASK`; tag your
  own emails with `email_kind("...")`; superusers see the log and send a
  test email from the status page's Email row,
  `has_email_activity_permission`):
  https://djangocontentstudio.org/docs/email-activity.md
- Audit log (`content_studio.contrib.audit_log`: one page with every
  activity log change, with seven actions kept from install on, and every
  sign-in, failed sign-in and sign-out through Content Studio's login with
  IP address and browser; filters in the URL, CSV/Excel export; superusers
  by default, `has_audit_log_permission`; `AUDIT_LOG_KEEP_DAYS` (None) and
  `content_studio_prune_audit_log` prune entries and their history versions;
  check E067):
  https://djangocontentstudio.org/docs/audit-log.md
- Error reports (off by default; `ERROR_REPORTS = "email"` mails each new
  error at `ERROR` or above to `ERROR_EMAIL` or the active superusers, at
  most once an hour per error, and notifies the superusers with the
  notifications app; `"sentry"` needs the `[sentry]` extra and
  `SENTRY_DSN`; only while `DEBUG` is off; checks E064, W038, W039):
  https://djangocontentstudio.org/docs/error-reports.md
- Captcha for your site's public forms (`content_studio.contrib.captcha`:
  include `content_studio.contrib.captcha.urls` outside the admin, such as
  at `api/cap/`; `CaptchaField` from `.forms` in a Django form with
  `{{ form.media }}` on the page, or from `.fields` in a serializer;
  `verify_captcha(token)` elsewhere; a token works once; the page's CSP
  must allow `CAPTCHA_CSP`; `CAPTCHA = False` in development and
  end-to-end tests, `captcha_token()` from `.testing` in unit tests;
  `CaptchaStatisticWidget(range="30d")` from `.dashboard` for solved and
  failed challenges;
  checks E066, W043):
  https://djangocontentstudio.org/docs/captcha.md
- Branding (on the site: `site_logo`, `site_logo_dark`, `site_favicon` as
  static paths or URLs, `accent_color` and `accent_color_dark` as CSS
  colors, `login_text`; the `ENVIRONMENT` setting, a name such as
  `"staging"` or `{"label": ..., "color": ...}`, shows a badge in the menu,
  on the login pages and in the tab title, none for production;
  `get_environment(request)` on the site overrides it; `configure()` reads
  `ENVIRONMENT`; checks E068, W044, W045):
  https://djangocontentstudio.org/docs/branding.md
- Logging (`content_studio.logs`: `RequestIdMiddleware` first in
  `MIDDLEWARE` for request IDs and an access log, `LOGGING =
  logging_settings("json")`, `get_request_id()`; `configure()` reads
  `LOG_FORMAT`, `LOG_LEVEL`, `LOG_ACCESS`; Huey's lines about hidden tasks
  like the heartbeat are left out):
  https://djangocontentstudio.org/docs/logging.md
- Languages (English, Dutch, German, French, Spanish, Italian, Brazilian
  Portuguese; each editor gets their own: the user menu's Language choice,
  then the browser, then `LANGUAGE_CODE`; no `LocaleMiddleware` needed;
  Django's `LANGUAGES` limits them; mark your own labels with
  `gettext_lazy`): https://djangocontentstudio.org/docs/languages.md
- Docker Compose (copyable `Dockerfile`, `entrypoint.sh`, `compose.yaml`,
  `compose.ports.yaml`, `caddy/Caddyfile`, `.env`; `COMPOSE_PROFILES=dev,db`
  or `prod,db`, Caddy for HTTPS, the settings package `config`):
  https://djangocontentstudio.org/docs/docker-compose.md
- Presence, the command palette, deployment and every system check:
  https://djangocontentstudio.org/docs/presence.md,
  https://djangocontentstudio.org/docs/command-palette.md,
  https://djangocontentstudio.org/docs/deployment.md
- Developer tools (while `DEBUG` is on: system check warnings, slow counts,
  server errors, many similar queries and log warnings behind a button, plus
  the admin API's requests; `content_studio.devtools.report()` adds your
  own): https://djangocontentstudio.org/docs/developer-tools.md

## Common mistakes

- Registering with `django.contrib.admin` instead of `content_studio.register`,
  or outside the app's `admin.py`: the model does not appear.
- Leaving out `rest_framework` or `django.contrib.admin` from
  `INSTALLED_APPS`.
- Using `list_display` for columns (works, but `W010`: rename it to
  `table_display`) or a dict in it (`E001`: that is `list_item_display`).
- `"calendar"` in `list_views` without `publishing` (`E059`): use
  `CalendarView("<date field>")` instead.
- `BoardView` on a field without choices that is not a foreign key
  (`E061`), or on a field missing from the edit page: the board shows
  but cards cannot be dragged.
- `"gallery"` without a `thumbnail` role in `list_item_display` (`W033`):
  every tile is a placeholder.
- A JSON, file or media field in `list_filter` (`W034`): the list page has
  no filter for it and leaves it out; use a `ListFilter` class.
- A required field missing from `edit_main`/`edit_sidebar` (`W001`), or
  read-only (`W002`): saving fails.
- Writing a custom `BaseWidget`, `BaseFormat`, `Component` or
  `DashboardWidget` subclass with a type of its own: the admin cannot show
  it (`W012` reports such dashboard widgets). Subclass the built-in ones.
- Text components or fields in `edit_header` (`E020`), or text components
  in a `FieldLayout`.
- Two components, widgets or extensions with the same settings and no
  explicit ID (`E003`–`E005`). Use a fixed UUID literal, never `uuid4()`.
- `when=` with a related lookup or transform, or a field the model does not
  have or the form excludes (`E040`).
- Studio method columns and `get_*_display` hooks take `(obj, request)`;
  permission hooks take `(request, obj=None)`.
- On a studio with `publishing`: the publish date or status field in
  `import_fields` (`E048`: the form never writes them, the Publishing card
  does), or a site that lists content without `live()`, which shows drafts.
- Bulk actions and buttons that change objects without `record_change`: the
  change is missing from the object's history.
- A local-memory cache in production: presence, login throttling and ended
  sessions need a shared cache (`CACHES`). See the deployment checklist.

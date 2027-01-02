# Django Content Studio - AI Agent Guide

## Project Overview

**Django Content Studio** is a modern, flexible alternative to the Django admin interface. It provides a React-based frontend with a Django REST Framework backend, offering a more contemporary and customizable admin experience.

- **Repository**: https://github.com/dwarsbit/djangocontentstudio
- **Package**: https://pypi.org/project/django-content-studio/
- **License**: MIT
- **Author**: Leon van der Grient (leon@dwarsbit.nl)
- **Version**: 1.44.1

### Design Principles

- **Not a CMS**: Content Studio manages the models you already have. Like the classic Django admin, it works with any plain Django model — register it and it is manageable.
- **Batteries included, never imposed**: Content Studio ships optional content fields (`content_studio.fields`: `HTMLField`, `TagField`, `FlexField`, `ColorField`, ...) and base models (`content_studio.models`: `ContentModel`, `SingletonModel`, `SoftDeletableModel`, ...), formerly provided by the now-merged and deprecated django-blueprint. Every capability must also be achievable with plain Django models and fields; never make a built-in field or model the only path to a feature.
- **The internal API stays internal**: the generated Django REST Framework backend is plumbing for the React app, not a public feature. Users who need an API for their own clients should use django-headless. Never document or expose API internals (endpoints, wire formats, the tenant header) in user-facing documentation.

---

## Architecture

### Backend (Python/Django)

```
content_studio/
├── __init__.py           # Package entry point, exports main functions
├── admin.py             # ModelStudio, InlineModelStudio, ContentStudioSite, registry
├── apps.py              # App configuration and registry
├── settings.py          # Content Studio specific settings (CONTENT_STUDIO namespace)
├── models.py            # The optional base models (ContentModel, SingletonModel, ...); activity is Django's LogEntry
├── serializers.py       # DRF serializers
├── viewsets.py          # DRF viewsets for API endpoints
├── views.py             # Traditional Django views
├── urls.py              # URL routing
├── router.py            # Custom DRF router
├── paginators.py        # Custom pagination classes
├── form.py              # Form and field definitions
├── dependent_choices.py # Dependent choices: Field(limit_choices_to=...) as a Q with F() for form values, ChoiceFilter or DependentChoices; serialization (lib/dependent-choices.ts mirrors it), the relations endpoint's narrowing and the save check (E071/W046)
├── fallbacks.py         # Fallback values: Fallback(*paths, label, on_save) in ModelStudio.fallbacks, for relations, many-to-many fields and plain values (field_kind, convert, per-language columns of translated fields); resolution, the serialized info and `__fallbacks__` on rows and details, the form's fallbacks endpoint (hooks/use-fallback.ts; widgets/fallback-frame.tsx shows it for every widget but the foreign key picker), on-save copying and E072
├── favorites.py         # Main menu favorites (MAIN_MENU_FAVORITES): the api/favorites endpoints over MenuFavorite in contrib preferences (list/create/delete/order, tenant-scoped, drops missing objects) and the discover info for favorites and recent (MAIN_MENU_RECENT); without the preferences app the frontend keeps favorites in local storage (hooks/use-favorites.ts), recent pages always (hooks/use-recent-items.ts)
├── conditions.py        # when= conditions: Q/Condition serialization and the evaluator mirrored by frontend/src/lib/conditions.ts (tests/conditions_cases.json keeps them in step)
├── fields.py            # Optional content fields (HTMLField, TagField, FlexField, ...)
├── blocks.py            # BlockField and Block: an ordered list of content blocks; text_block (text between blocks, the document editor), max_depth/BLOCK_MAX_DEPTH (depth-limited cleaning and serialization, blocks may hold their own type), Meta.layout/title_field/preview, CustomBlockPreview, BLOCK_EDITOR_CSS (data-block-<field> for choice/boolean fields: styled_by_value/style_attribute_name, mirrored by block-editor/schema.ts styleAttributeOf), E018/E075/E076/W049
├── managers.py          # Managers for the base models (SingletonManager, SoftDeletableManager, PublishableQuerySet)
├── sanitizers.py        # HTML sanitizer (allowlist based on nh3)
├── file_types.py        # Upload types never accepted (HTML, SVG, XML, scripts), by every extension and the mimetypes table; used by the FileWidget uploads (uploads.py, UPLOAD_ALLOWED_EXTENSIONS) and the media library
├── uniqueness.py        # Duplicate check for unique_together and multi-field UniqueConstraints
├── validators.py        # Field validators (JSONSchemaValidator, ChoiceOptionsValidator, ColorValidator)
├── branding.py          # Branding: the site's logo, favicon, accent color (CSS variables rendered in index.html, black or white text by contrast) and login text, the ENVIRONMENT badge (names, tones, get_environment) and the tab title; sent in api/info as branding
├── colors.py            # Color parsing and conversion (hex/rgb/hsl) for ColorField; mirrored by frontend/src/lib/colors.ts
├── widgets.py           # Widget definitions for field rendering
├── custom_components.py # CustomWidget/CustomFormat: name and script rules, script URLs, the import map of the admin page and E069's lookups
├── formats.py           # Format definitions for field display
├── postgres.py          # django.contrib.postgres fields (ArrayField, HStoreField, ranges), imported lazily: the range helpers (inclusive upper end for integer/date ranges, stored [)) used by RangeSerializerField, exports and imports
├── checks.py            # System checks (content_studio.E001-E064, E068-E075, W001-W039, W044-W050; E065/W040-W042 in contrib/settings, E066/W043 in contrib/captcha; E067 for contrib/audit_log)
├── utils.py             # Utility functions
├── actions.py           # Bulk actions (@bulk_action decorator, resolution), row_actions and edit_actions
├── action_forms.py      # Action input forms: fields= on @bulk_action/Button, serialized for the dialog and validated (model fields through the serializer, form fields through form_field.clean)
├── export.py            # Export of a list as CSV/Excel (display values)
├── importing.py         # Import from CSV/Excel/JSON (preview, matching, background jobs) and the "For import" export
├── publishing.py        # Draft, publish and scheduling: Publishing (ModelStudio.publishing), states from the dates, live(), the publishing endpoint's changes (apply), the Can publish permission (post_migrate), the built-in publishing:* actions' Status column/filter, and run_scheduled (Huey periodic task or content_studio_publish) recording what went live or came down
├── previews/            # Previews and shared draft links: staff preview tokens (signed, PREVIEW_MAX_AGE), get_preview/previewable for the site, page URLs per content language; the optional app (content_studio.previews) stores PreviewLink rows (hashed keys, expiry), creates the Can share permission (post_migrate), PreviewMiddleware (no-store, noindex, no-referrer) and content_studio_prune_previews; the preview_banner tag lives in templatetags
├── reordering.py        # Built-in reordering (reorder_field moves, ManualOrderModel renumbering)
├── user_agents.py       # Browser and operating system from a User-Agent (browser_and_system, describe_user_agent, device_kind), for the audit log and sessions
├── throttling.py        # ClientIPMixin: throttles identify clients by REMOTE_ADDR unless NUM_PROXIES is set
├── thumbnails.py        # Thumbnails of media images, PDFs and videos (Pillow, "small"/"large" WebP under THUMBNAIL_FOLDER); images made on first ask, PDFs/videos by a task after save (media_library/tasks.py)
├── presence.py          # Presence: who has an object open, kept in Django's cache (PRESENCE, PRESENCE_CACHE)
├── conflicts.py         # Edit conflicts (DETECT_CONFLICTS, ModelStudio.detect_conflicts): the edit page's save sends __base__/__changed__; merge() keeps fields only others changed and raises EditConflict (409) for fields both changed; save markers in the presence cache (mark_saved from record_change, get_saved for the heartbeat and __saved__ on detail/save responses); frontend lib/conflicts.ts, ConflictDialog, NewerSaveBanner
├── profile.py           # The profile page of the signed-in user: profile_fields (get_profile_fields), the activity overview and recent content from LogEntry, the password change, the sessions endpoints of contrib/sessions (api/profile)
├── users.py             # Managing other users: Set password (api/content/<user model>/<id>/password) and the guard for staff who are not superusers: is_superuser, and may_manage_account (password, link, two-factor reset, email only on accounts holding a subset of their permissions)
├── password_links.py    # Invite and password links: Django's default_token_generator, the emails (a Django task that gets the admin's root URL and makes the link itself, so no token is stored with the task; templates in templates/content_studio/users) and the public set-password endpoints (api/set-password)
├── task_records.py      # Removes finished records of Huey's Django tasks backend (djt.<id> keys) after TASK_RECORD_RETENTION days, and at once those holding a set-password link: the daily task_record_pruning periodic task and its status page row
├── permission_matrix.py # The permission matrix's options (api/content/<model>/permissions/<field>) and the guard: staff who are not superusers only grant permissions (and groups) they have
├── user_studios.py      # The default UserStudio and GroupStudio, registered when a project registers none
├── extensions.py        # Extension base classes
├── filters.py           # Filter definitions
├── bulk_edit.py         # Bulk edit: ModelStudio.bulk_edit / get_bulk_edit, the built-in "edit" bulk action's fields, the many-to-many modes (add/remove/replace) and the all-or-nothing save of each selected object through the viewset's update path (run from ContentViewSet.bulk), E074
├── table_edit.py        # Inline editing of the table: ModelStudio.table_edit (alias list_editable), get_table_edit's default, the field kinds a cell edits; the save is ContentViewSet.table_edit (api/content/<model>/<id>/table-edit)
├── translations.py      # Translated content: ModelStudio.translations, Translations, the adapters (columns, modeltranslation, parler), CONTENT_LANGUAGES, the Missing translation filter and the search expansion
├── languages.py         # The admin's languages (LANGUAGES), and the per-request pick: language cookie, Accept-Language, LANGUAGE_CODE; urls.py wraps every view with admin_language
├── logs.py              # Logging: RequestIdMiddleware (X-Request-ID, the access log on content_studio.access, quiet health check paths), RequestIdFilter, get_request_id(), JsonFormatter/PlainFormatter and logging_settings()
├── error_reports/       # Error reports (ERROR_REPORTS, off by default, only with DEBUG off): reading the settings and E064's errors (config.py), ErrorReportHandler with signature/hourly dedup/recipients and install_handler() (handler.py), the error_reports.server_error notification (notifying.py), Sentry init and before_send (sentry.py), the status page's Error reports row and Recent errors card data (status.py); set_up() runs in ready()
├── dashboard/
│   ├── __init__.py
│   ├── content_list.py  # Dashboard content list component
│   ├── statistic.py     # Dashboard statistic component
│   ├── activity_log.py  # Activity logging for dashboard
│   ├── scheduled_tasks.py
│   └── tasks.py         # Task dashboard: TaskAdapter, its widgets and the TaskDashboard page
├── analytics/           # Analytics: AnalyticsProvider interface (providers.py), UmamiProvider, AnalyticsExtension/AnalyticsPage/links, the Analytics component, dashboard widgets, report building and the api/analytics endpoint
├── health/              # Health checks for containers: checks (database, cache, worker: ok/error/off), the heartbeat (scheduled through the task adapters, hidden from the task lists), the /healthz /readyz /statusz views and urls, HealthCheckMiddleware (answers the probes before the Host check); the status page's Database, Cache and Worker rows use the same checks
├── snapshots.py         # Snapshots of an object's values around an admin save: the changed fields in the activity log (LogEntry change_message) and the history app's versions
├── history/             # Optional history app: Version (an object's values after a change, kept with its LogEntry), save_version/trim_versions (HISTORY_MAX_VERSIONS), the prune command; the activity/<entry_id> endpoint and the frontend's VersionDialog show and restore versions
├── notifications/       # Optional notifications app: models, the content_changed fan-out, register_event/notify, read filter, prune command, the admin endpoints (viewsets.py, with the page's filters and search), site defaults (defaults.py), the dashboard widget, the email digest (digest.py, templates in templates/content_studio/notifications), and the Huey periodic digest/pruning tasks with their status page rows (tasks.py)
├── review/              # Optional review app: Review (ModelStudio.review), ReviewRequest (one current request per object, the submitted and approved snapshots, the version fingerprint), submit/withdraw/approve/request_changes and close_on_publish (core.py), the notification events (notifying.py), the review_submitted/review_decided signals, the ReviewQueue dashboard widget; the content/<model>/<id>/review endpoint is in viewsets.py
├── comments/            # Optional comments app: Comment (threads one level deep, mentions, resolve, placeholder deletes), add_comment/get_comments and the comment_added signal (api.py), the notification events (notifying.py), the api/comments endpoints (viewsets.py) for the edit page's Comments card
├── media_library/       # Optional built-in media library app (models, migrations)
│   ├── sizes.py         # Image sizes (IMAGE_SIZES): made by tasks.py, recorded in metadata["sizes"], get_image_sizes
│   ├── renderers.py     # PDF first page (pypdfium2, [pdf] extra) and video frame (ffmpeg, FFMPEG_BINARY) as Pillow images for thumbnails; PDF page count and video size/duration (ffprobe) for metadata; ffmpeg runs with protocol/format whitelists and a timeout
│   └── viewsets.py      # Media library API endpoints
├── login_backends/
│   └── ...              # Authentication backends
├── token_backends/
│   └── jwt.py           # JWT token backend
├── contrib/
│   ├── huey.py          # HueyAdapter: the task dashboard for a Huey queue
│   ├── backups/         # Optional automatic backups: the Backup and Restore records (models.py), dumping/pruning/restoring fixtures (backup.py), reading dumpdata files for a restore (fixtures.py), tables no model owns from BACKUP_TABLES (tables.py: COPY on PostgreSQL, JSON rows elsewhere), BACKUP_SCHEDULE cron parsing (schedule.py), Huey's periodic task (huey.py), the status page rows (status.py), the Backups page endpoints (views.py), content_studio_backup/content_studio_restore
│   ├── captcha/         # Optional self-hosted captcha (the Cap protocol): Challenge and Token (models.py), Cap's proof of work (pow.py), one-time tokens and verify_captcha() (tokens.py), the challenge/redeem/solver.wasm endpoints and CaptchaThrottle (views.py, urls.py included by the project at any path, reversed by name), the DRF CaptchaField (fields.py), the forms CaptchaField/CaptchaWidget and CAPTCHA_CSP (forms.py), captcha_token() (testing.py), DailyCount solved/failed per day (counts.py) and CaptchaStatisticWidget (dashboard.py), E066/W043 (checks.py); vendored @cap.js/widget and @cap.js/wasm (Apache-2.0, NOTICE)
│   ├── audit_log/       # Optional audit log page: SignInEvent and EntryAction (models.py), the sign-in signal receivers, record_action(), pruning (recording.py; describe_user_agent() lives in content_studio/user_agents.py), filters and the merged cursor-paged timeline (entries.py), the list/change/export endpoints (views.py), content_studio_prune_audit_log, E067 in content_studio/checks.py
│   ├── email_activity/  # Optional email log: the logging EmailBackend that records each email (no body) and delivers it with EMAIL_DELIVERY_BACKEND (backends.py), SentEmail (models.py), writing/masking/pruning and the status row summary (log.py), kinds and email_kind() (kinds.py), the Email activity page and Send test email endpoints (views.py), content_studio_prune_emails
│   ├── status/          # Optional system status page: register_service/register_task_adapter/register_recurring_task (registry.py), the built-in checks (builtin.py), running and caching the checks (runner.py), the task lists from the task adapters (tasks.py), the maintenance commands: register_command, CommandRun with the latest run per command (models.py), running them as a task or in the request (commands.py) and the built-in ones with clean-up counts (builtin_commands.py), the endpoints (views.py)
│   ├── sessions/        # Optional sessions list on the profile's Security tab: UserSession, one row per JWT sid (models.py), written by the JWT backend's hooks (tracking.py: started/refreshed/touch/logged_out, refresh_allowed, end, prune, live_sessions with the password fingerprint), the new-login email behind SESSIONS_NEW_DEVICE_EMAIL (emails.py, templates/content_studio/sessions), content_studio_prune_sessions; the api/profile/sessions endpoints are in profile.py, W048 in content_studio/checks.py
│   └── password_reset/  # Password reset functionality
├── static/              # Static files (compiled frontend)
├── templates/           # Django templates
└── locale/              # Django catalogs (nl, de, fr, es, it, pt_BR); the frontend's are frontend/public/locales
```

### Frontend (React/TypeScript)

```
frontend/
├── index.html           # Entry HTML file
├── package.json         # Frontend dependencies
├── tsconfig.json        # TypeScript configuration
├── vite.config.ts       # Vite configuration
├── components.json      # ShadCN component configuration
├── eslint.config.js     # ESLint configuration
├── public/              # Public assets
└── src/
    ├── main.tsx         # Application entry point
    ├── routes/          # Route definitions
    ├── components/      # React components
    ├── hooks/           # Custom React hooks
    ├── lib/             # Utility libraries
    ├── types/           # TypeScript type definitions
    ├── stores/          # State management (Zustand)
    └── ...
```

### Key Technologies

| Area | Technology | Version |
|------|------------|---------|
| Backend | Python | >=3.12 |
| Framework | Django | >=5.2,<7.0 |
| API | Django REST Framework | >=3.16,<4 |
| Auth | JWT (PyJWT, own backend; refresh token in httpOnly cookie) | >=2,<3 |
| Frontend | React | 19.3.1 |
| Build | Vite | 8.4.6 |
| Styling | Tailwind CSS | 4.3.5 |
| State | TanStack Query | 5.109.0 |
| Forms | React Hook Form + Zod | 7.94.0 + 4.6.7 |
| UI | Radix UI + ShadCN | various |
| Editor | TipTap | 3.35.3 |

---

## Settings & Configuration

### Django Settings

Content Studio uses a namespaced settings system under `CONTENT_STUDIO`:

```python
# settings.py
CONTENT_STUDIO = {
    'ADMIN_SITE': 'content_studio.admin.admin_site',
    'LOGIN_BACKENDS': [
        'content_studio.login_backends.UsernamePasswordBackend',
    ],
    'EDITED_BY_ATTR': 'edited_by',
    'EDITED_AT_ATTR': 'edited_at',
    'CREATED_BY_ATTR': 'created_by',
    'CREATED_AT_ATTR': 'created_at',
    'MEDIA_LIBRARY_MODEL': None,
    'MEDIA_LIBRARY_FOLDER_MODEL': None,
    'MEDIA_LIBRARY_ALLOWED_EXTENSIONS': [...],  # images (no SVG), video, audio, documents
    'MEDIA_LIBRARY_MAX_UPLOAD_SIZE': 50 * 1024 * 1024,
    'HTML_SANITIZER': None,
    'UPLOAD_FOLDER': 'content_studio/uploads',  # FileWidget uploads wait here (default storage) until saved; content_studio_clear_uploads removes old ones
    'UPLOAD_MAX_SIZE': 50 * 1024 * 1024,  # FileWidget uploads
    'THUMBNAIL_FOLDER': 'content_studio/thumbnails',  # in the image's storage; None: the file itself
    'THUMBNAIL_CACHE': 'default',  # remembers which thumbnails exist; must be shared across processes
    'FFMPEG_BINARY': 'ffmpeg',  # video thumbnails; ffprobe next to it reads size/duration; None: off
    'IMAGE_SIZES': {},  # {name: {width, height, fit, format, quality, upscale}}: sizes for consumers, made by a Django task
    'IMAGE_SIZE_FOLDER': 'content_studio/sizes',  # in the image's storage
    'MEDIA_METADATA_ATTR': 'metadata',  # JSONField: read from the file on upload (site.get_media_metadata), read-only; off when the media model lacks it
    'MEDIA_PROPERTIES_ATTR': 'properties',  # JSONField: set by editors (focal_point), kept when the file changes; off when the media model lacks it
    'TENANT_MODEL': None,
    'PRESENCE': True,  # who has an object open; a studio opts out with presence = False
    'PRESENCE_CACHE': 'default',  # must be a shared cache across processes
    'PASSWORD_RESET_EXPIRATION_TIME': 10,
    'PASSWORD_RESET_THROTTLE_RATE': '10/hour',  # per IP; None disables it
    'LOGIN_THROTTLE_RATE': '10/min',  # per IP; None disables login throttling
    'REFRESH_COOKIE_SECURE': None,  # None: secure over HTTPS and whenever DEBUG is off
}
```

See `content_studio/settings.py` for full configuration options.

### Frontend Environment

```bash
# frontend/.env
VITE_DCS_STATIC_PREFIX=/
VITE_DCS_BASENAME=http://localhost:8000/admin/
```

---

## Development

### Setup

```bash
# Backend
pip install -e .

# Frontend
cd frontend
npm install
npm run dev
```

### Scripts

```bash
# Testing
poetry run python scripts/test_wrapper.py test          # Run tests
npm test                 # Frontend unit tests (from frontend/)
poetry run python scripts/test_wrapper.py test-verbose  # Run tests with verbose output
poetry run python scripts/test_wrapper.py test-cov      # Run tests with coverage

# Build
poetry run python scripts/test_wrapper.py build         # Quality gate + build
poetry run python scripts/test_wrapper.py publish       # Quality gate + publish
```

See `scripts/test_wrapper.py` for test configuration. These are development
scripts only: they are not package entry points and are not installed with
the wheel.

### Dependencies

- **Python**: Poetry for dependency management
- **Frontend**: npm for dependency management
- **Dev Tools**: black, pytest, pytest-django, mypy + django-stubs, pyright, vitest + testing-library, eslint, prettier, typescript

CI runs on GitHub Actions (`.github/workflows/ci.yml`): a backend matrix
(Python 3.12–3.14 x Django 5.2/6.0/6.1) with pytest + black, a typing job
(mypy and Pyright on `tests/typing/public_api.py`), a frontend job
with typecheck + Vitest + build, a dependency audit job (pip-audit on the
locked Python dependencies, `npm audit --omit=dev` on the frontend runtime
dependencies), and a packaging job that builds the wheel and verifies the
compiled assets and translations on a fresh install.

Releases: keep the next version's notes under a `## X.Y.Z (unreleased)`
heading (or `X.Y.Z-rc.N`) at the top of `CHANGELOG.md`, then run the
**Release** workflow (`release.yml`) from `main`; it takes no input and
releases the version of that heading. It requires green CI on `main` and
exactly one unreleased heading, sets the version with
`scripts/bump_version.py`, builds the package, commits and pushes the tag
`vX.Y.Z`, publishes to PyPI (trusted publishing, environment `pypi`) and
creates the GitHub Release. Its pushes use `GITHUB_TOKEN` and trigger no
other workflows, so anything a release needs is a job in `release.yml`.

---

## Public API

The public API is listed in `website/docs/public-api.mdx` and mirrored by
`__all__` in each public module; `tests/test_public_api.py` keeps the two
in sync. Adding, renaming or removing a public name means updating both
(and, from v1, a deprecation period for removals and renames). Everything
not listed is internal: the REST backend (serializers, viewsets, views,
router, permissions, filters, search), `utils`, `checks` (only the check
IDs are public), the login/token backend internals and the helpers in
`admin.py`. Custom login backends and token backends are not supported in
v1. Custom widgets and formats are: `CustomWidget`/`CustomFormat`
(`custom_components.py`) name a React component and a static script; the
frontend shares React and a fixed set of modules with them through an
import map (`frontend/src/runtime/`, the `runtime/*.js` shims the build
writes, and `frontend/runtime-types/content-studio.d.ts`). Every name in
`src/runtime/modules.ts` is public: removing one breaks projects' scripts.

The package ships its type hints (`content_studio/py.typed`), so hints on
public names are part of what users see: a too-narrow hint is a false error
in their type checker. Text shown to editors takes `StrOrPromise`
(`content_studio/_types.py`, so lazy translations pass), `when=` takes
`conditions.When`, optional arguments are `X | None`, hooks projects
override have an explicit return type (otherwise Pyright infers the base's
narrow one) and take `obj: Any`. `tests/typing/public_api.py` is typical
project code that must pass mypy and Pyright (CI's typing job); add the
pattern there when a hint changes.

---

## Writing Documentation

All user-facing text (the docs website, the README, and the changelog's
voice and terminology) follows the writing style guide in
`website/STYLE.md`: read it before writing or editing documentation. In
short: address the reader as "you", never "we"; Content Studio's interface
is "the admin", the classic one "the classic Django admin"; no stack beyond
Django, no internal API, no roadmap promises, no version history in prose,
no django-blueprint or DjangoStack; complete, runnable examples in the shared blog example
project.

### Docs for AI agents

The docs website also serves the documentation to AI agents. Keep both in
step with every user-facing change:

- `website/plugins/llms-txt.ts` generates `llms.txt`, `llms-full.txt` and
  a Markdown copy of each page (`/docs/<page>.md`) from `website/docs` at
  build time, in sidebar order. Nothing to edit by hand; a new docs page
  only needs its sidebar entry. `website/sidebars.ts` has two sidebars:
  `docs`, grouped into Core, Apps (with Content, Collaboration, Website
  and Operations), Development and Reference, and `guides`
  (`website/docs/guides/`). A new app also gets a row on the Apps overview
  page (`website/docs/apps.mdx`) and the home page's building blocks.
- `website/skills/django-content-studio/SKILL.md` is the agent skill for
  projects that use Content Studio, served at
  `/skills/django-content-studio/SKILL.md`. Update it when a feature is
  added or its API changes, as you update the docs: it is short, so add the
  essentials and link to the page for the rest.
- `tests/test_agent_docs.py` checks that every `content_studio` import in
  the docs, the README and the skill resolves, that the skill only imports
  public names, that its code parses, and that its page links and check
  IDs exist.

---

## Design System

`/design-system` is the admin's visual design system: the brand book
(`README.md`), the tokens (`tokens.json`) and one folder per component in
`frontend/src/components/ui` with guidelines and a live preview. It is
generated from the admin, never edited by hand where the admin is the source:

- Color values in `tokens.json` follow `frontend/src/index.css`; the usage
  notes are written by hand.
- `npm run build:design-system` (in `frontend/`) syncs the colors and
  builds `components/bundle.js` and `bundle.css` (git-ignored).
- A new UI component needs an export in `frontend/design-system/entry.tsx`,
  an entry in `COMPONENTS` in `frontend/design-system/build.mjs`, and a
  `design-system/components/<Name>/` folder with `README.md` and
  `preview.html`. CI runs `npm run build:design-system -- --check`, which
  fails on a missing piece or a color that drifted from `index.css`.

---

## Code Organization

### Model Registration

Models are registered with Content Studio using the `@register` decorator on
a `ModelStudio` subclass. Content Studio keeps its own registry (the site
configured as `ADMIN_SITE`); the classic Django admin's registry is not read:

```python
from content_studio import register
from content_studio.admin import ModelStudio

@register(Article)
class ArticleStudio(ModelStudio):
    table_display = ["title"]
```

The user model is registered automatically with a default studio unless a
project registers its own.

### Widget System

Content Studio uses a widget system to render fields. Default mappings are defined in `admin.py`:

- `CharField` → `InputWidget`
- `TextField` → `TextAreaWidget`
- `BooleanField` → `CheckboxWidget`
- `ForeignKey` → `ForeignKeyWidget`
- `DateField` → `DateWidget`
- `DateTimeField` → `DateTimeWidget`
- `TimeField` → `TimeWidget`
- `JSONField` → `JSONWidget`
- `HTMLField` → `RichTextWidget` (built into Content Studio)
- `TagField` → `TagWidget` (built into Content Studio)
- `BlockField` → `BlockWidget`, which picks `BlockEditorWidget` (Tiptap document editor in `frontend/src/components/widgets/block-editor/`, blocks ↔ ProseMirror doc in `convert.ts`; a block's HTMLFields are `csRich_*` nodes typed in place) with a `text_block`, else `BlockListWidget` (card list in `block-widget/`). Focus mode (full-screen editing of a block or rich text field, same Tiptap editor moved into a Radix dialog) is in `widgets/focus-mode/`. Blocks declare plain model fields and are not models
- `FlexField` → `JSONSchemaWidget`, `MultipleChoiceField` → `MultiSelectWidget`, `URLPathField` → `URLPathWidget`, `ColorField` → `ColorPickerWidget` (built into Content Studio)
- `MediaField` / `ManyMediaField` → media picker widgets (built into the optional `content_studio.media_library` app)

The content fields and base models formerly provided by django-blueprint are merged into Content Studio itself (`content_studio.fields`, `content_studio.models`); django-blueprint is deprecated. Never import the external `blueprint` package.

The mappings live on the `ContentStudioSite` (`default_widget_mapping`, `default_format_mapping`); there are no per-model overrides.

### Form System

Forms are defined using `FormSet`, `FormSetGroup`, `Field` and `Component` classes in `form.py`; table columns use `TableColumn` (field name or studio method, optional header and format).

### Extensions

Content Studio supports extensions for adding custom functionality: `MainMenuLink`, `MainMenuButton`, `IFramePage` and `DashboardPage` in `extensions.py` (base class `BaseExtension`, internal).

### Deterministic IDs

Extensions, dashboard widgets and form components derive their IDs deterministically (`utils.derive_uuid`) from the class plus the values returned by `get_id_parts()` — override that method to return the properties that define the object's identity. An explicit `extension_id`, `widget_id` or `component_id` (UUID) takes precedence and disambiguates duplicates — duplicate IDs are reported by the system checks in `checks.py`. Never use `uuid4()` for these IDs, and never let a base class inspect subclass attributes to derive IDs; use `get_id_parts()` overrides instead.

---

## API Endpoints

### Default URLs

```python
# content_studio/urls.py
urlpatterns = [
    path('api/auth/login/', ...),
    path('api/auth/logout/', ...),
    path('api/auth/me/', ...),
    path('api/<model>/', ...),
    path('api/<model>/<id>/', ...),
]
```

### Authentication

- Uses JWT tokens via Content Studio's own token backend (PyJWT; the refresh token lives in an httpOnly cookie)
- Token backend configured in `token_backends/jwt.py`
- Login backends in `login_backends/` directory

---

## File Locations

| Purpose | Location |
|---------|----------|
| Main README | `/README.md` |
| Changelog | `/CHANGELOG.md` |
| Backend package | `/content_studio/` |
| Frontend app | `/frontend/` |
| Tests | `/tests/` |
| Poetry config | `/pyproject.toml` |
| Git ignore | `/.gitignore` |
| Frontend git ignore | `/frontend/.gitignore` |
| ESLint config | `/frontend/eslint.config.js` |
| TypeScript config | `/frontend/tsconfig.json` |
| Vite config | `/frontend/vite.config.ts` |
| Docs website | `/website` (Docusaurus, `npm run build`; deployed by the Website workflow) |
| Writing style guide | `/website/STYLE.md` |
| Agent skill (for projects using Content Studio) | `/website/skills/django-content-studio/SKILL.md` |
| llms.txt generator | `/website/plugins/llms-txt.ts` |
| Design system | `/design-system` (tokens, component guidelines and previews; built by `frontend/design-system/build.mjs`) |

---

## Coding Standards

### Python

- **Formatter**: black (config in pyproject.toml)
- **Testing**: pytest with pytest-django
- **Type hints**: Encouraged
- **Style**: Follow PEP 8

### TypeScript/React

- **Formatter**: prettier
- **Linter**: ESLint with TypeScript
- **Components**: Use Radix UI primitives + ShadCN
- **Styling**: Tailwind CSS
- **State**: TanStack Query for server state, Zustand for client state
- **Forms**: React Hook Form with Zod validation

---

## Important Patterns

### 1. Model Registration

```python
# In your admin.py
from content_studio import register
from content_studio.admin import ModelStudio

@register(Article)
class ArticleStudio(ModelStudio):
    table_display = ["title"]
    list_item_display = {"title": "title", "description": "short_content"}
```

### 2. Widget Overrides

```python
from content_studio import widgets
from content_studio.form import Field, FormSet

edit_main = [FormSet(fields=[Field("summary", widget=widgets.TextAreaWidget)])]
# Or an instance with options (keyword-only, validated in __init__):
edit_main = [FormSet(fields=[Field("summary", widget=widgets.TextAreaWidget(rows=6))])]
```

Widgets and formats are given as a class or an instance; `utils.as_instance`
turns either into an instance, and `serialize()` sends
`{"name": ..., "options": {...}}` (unset options left out) to the admin,
where `WidgetRenderer` / `FormatRenderer` pass the options to the component.
`FormatRenderer` also passes `display`: `"cell"` (tables, the default) or
`"field"` (a read-only field on the edit page, which `HtmlFormat` renders
as formatted text). Format options are validated in `__init__`, like
widget options.

Only the built-in widgets and formats are supported in v1: the compiled
frontend has no renderer for custom `BaseWidget` / `BaseFormat` subclasses.

### 3. Settings Access

```python
from content_studio.settings import cs_settings

# Access a setting
admin_site = cs_settings.ADMIN_SITE
```

---

## Testing

- Tests are located in `/tests/`
- Uses pytest with pytest-django
- Coverage report generated to `.coverage`
- Test wrapper script in `scripts/test_wrapper.py`

Run tests:
```bash
poetry run python scripts/test_wrapper.py test        # Normal run
poetry run python scripts/test_wrapper.py test-cov    # With coverage
```

---

## Common Tasks

### Adding a New Feature

1. Add backend code in `content_studio/`
2. Add frontend code in `frontend/src/`
3. Add tests in `tests/`
4. Update documentation if needed

### Adding or changing a UI string

Add it to every language: `frontend/public/locales/*/translation.json` for
the interface, the `.po` catalogs in `content_studio/locale` for Python and
template strings (then `django-admin makemessages --all --no-obsolete` and
`compilemessages` in `content_studio/`). `tests/test_languages.py` checks
that every language has every string; see CONTRIBUTING.md, Translations.

### Adding a Model

1. Define the model in your app
2. Register with `@register` decorator
3. Optionally configure the table with `table_display` and the list view with `list_item_display`

### Customizing the Dashboard

1. Extend the `ContentStudioSite` class
2. Set custom dashboard component
3. Configure widgets and layout

---

## Contributing

- **Issues**: https://github.com/dwarsbit/djangocontentstudio/issues
- **Discussions**: https://github.com/dwarsbit/djangocontentstudio/discussions
- **Email**: leon@dwarsbit.nl

---

## Quick Reference

| Task | Command |
|------|---------|
| Install package | `pip install django-content-studio` |
| Run backend tests | `poetry run python scripts/test_wrapper.py test` |
| Run frontend tests | `cd frontend && npm test` |
| Run frontend dev | `cd frontend && npm run dev` |
| Build frontend | `cd frontend && npm run build` |
| Lint frontend | `cd frontend && npm run lint` |
| Format Python | `black .` |
| Format frontend | `cd frontend && prettier --write .` |
| Run docs site | `cd website && npm start` |
| Build docs site | `cd website && npm run build` |
| Build design system | `cd frontend && npm run build:design-system` |

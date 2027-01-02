"""
Settings for Django Content Studio are all namespaced in the CONTENT_STUDIO setting.
For example your project's `settings.py` file might look like this:

CONTENT_STUDIO = {
    'AUTH_STRATEGIES': [
        'content_studio.strategies.UsernamePasswordStrategy',
    ],
}

This module provides the `api_setting` object, that is used to access
Django Content Studio settings, checking for user settings first, then falling
back to the defaults.
"""

from django.conf import settings

from django.core.signals import setting_changed
from django.utils.module_loading import import_string

SETTINGS_NAMESPACE = "CONTENT_STUDIO"

# File extensions uploads accept by default, in the media library and in
# a FileWidget (lowercase, without the dot).
DEFAULT_ALLOWED_EXTENSIONS = [
    # Images (SVG is left out: it can carry scripts).
    "avif",
    "gif",
    "jpeg",
    "jpg",
    "png",
    "webp",
    # Video and audio.
    "m4a",
    "mov",
    "mp3",
    "mp4",
    "ogg",
    "wav",
    "webm",
    # Documents.
    "csv",
    "doc",
    "docx",
    "odp",
    "ods",
    "odt",
    "pdf",
    "ppt",
    "pptx",
    "txt",
    "xls",
    "xlsx",
]


DEFAULTS = {
    "ADMIN_SITE": "content_studio.admin.admin_site",
    "LOGIN_BACKENDS": [
        "content_studio.login_backends.UsernamePasswordBackend",
    ],
    "EDITED_BY_ATTR": "edited_by",
    "EDITED_AT_ATTR": "edited_at",
    "CREATED_BY_ATTR": "created_by",
    "CREATED_AT_ATTR": "created_at",
    "MEDIA_LIBRARY_MODEL": None,
    "MEDIA_LIBRARY_FOLDER_MODEL": None,
    # Sanitizer applied to HTMLField content on save: a callable or a
    # dotted import path; None uses the built-in allowlist sanitizer.
    "HTML_SANITIZER": None,
    # Attribute on the media item model holding the properties editors
    # set for some types of media, such as an image's focal point (a
    # JSONField). Used when the media model has a JSONField by that
    # name; None turns properties off.
    "MEDIA_PROPERTIES_ATTR": "properties",
    # Attribute on the media item model holding the metadata read from
    # its file (a JSONField, e.g. {"width": 1600, "height": 900}). Used
    # when the media model has a JSONField by that name; None turns
    # reading metadata off.
    "MEDIA_METADATA_ATTR": "metadata",
    # File extensions the media library accepts (lowercase, without the
    # dot); None accepts every extension.
    "MEDIA_LIBRARY_ALLOWED_EXTENSIONS": list(DEFAULT_ALLOWED_EXTENSIONS),
    # Maximum upload size of a media library file in bytes; None for no
    # limit.
    "MEDIA_LIBRARY_MAX_UPLOAD_SIZE": 50 * 1024 * 1024,
    # Folder, inside each file's own storage, that the thumbnails of
    # media library images, PDFs and videos are saved in (made with
    # Pillow, from the [images] extra; PDFs also need the [pdf] extra and
    # videos ffmpeg); None turns them off and shows the file itself.
    "THUMBNAIL_FOLDER": "content_studio/thumbnails",
    # The cache alias that remembers which thumbnails exist. Across
    # several processes or servers it must be a shared cache (Redis,
    # Memcached, database).
    "THUMBNAIL_CACHE": "default",
    # The ffmpeg program that makes the thumbnails of videos (a name on
    # PATH or a path; ffprobe, which reads their size and duration, is
    # looked up next to it). None turns video thumbnails off.
    "FFMPEG_BINARY": "ffmpeg",
    # Sizes every media library image is also made in, for the site and
    # other consumers: {name: {"width", "height", "fit", "format",
    # "quality", "upscale"}}. Empty makes none.
    "IMAGE_SIZES": {},
    # Folder, inside each image's own storage, the image sizes are
    # saved in.
    "IMAGE_SIZE_FOLDER": "content_studio/sizes",
    # How deep blocks may sit inside blocks in a BlockField: the number
    # of block lists below the field's own list. A BlockField's
    # max_depth overrides it.
    "BLOCK_MAX_DEPTH": 3,
    # Stylesheets for the block editor, as paths in your static files:
    # they style blocks by type, such as
    # .cs-block[data-block-type="callout"] { background: #fdf1b8; }, and
    # by the values of fields with choices and BooleanFields
    # (data-block-<field>, underscores as dashes).
    "BLOCK_EDITOR_CSS": [],
    # Folder, in the default storage, that files picked in a FileWidget
    # wait in until the object is saved. Unsaved uploads are removed by
    # the content_studio_clear_uploads command.
    "UPLOAD_FOLDER": "content_studio/uploads",
    # The alias in Django's STORAGES that uploads wait in until the
    # object is saved, and import files until they are imported. Best a
    # storage that is not served publicly.
    "UPLOAD_STORAGE": "default",
    # Maximum size of a file picked in a FileWidget, in bytes; None for
    # no limit.
    "UPLOAD_MAX_SIZE": 50 * 1024 * 1024,
    # File extensions a FileWidget accepts (lowercase, without the dot);
    # None accepts every extension. HTML, SVG, XML, scripts and other
    # types a browser runs are refused whatever this allows.
    "UPLOAD_ALLOWED_EXTENSIONS": list(DEFAULT_ALLOWED_EXTENSIONS),
    # Import: the most rows a file can have to be imported in the
    # request. Larger files run as a task when the task backend runs
    # tasks in the background, and are refused otherwise. None: no limit.
    "IMPORT_MAX_ROWS": 10_000,
    # Files with at least this many rows are imported as a task when the
    # task backend runs tasks in the background. None: always in the
    # request.
    "IMPORT_TASK_ROWS": 1_000,
    # Import: the most rows any file can have, also as a task; reading
    # stops at the first row beyond it. None: no limit.
    "IMPORT_FILE_MAX_ROWS": 100_000,
    # Import: the largest file accepted, in bytes; None for no limit.
    "IMPORT_MAX_SIZE": 10 * 1024 * 1024,
    # The map tiles MapWidget shows: a tile URL template with {z}, {x}
    # and {y}, and the attribution shown on the map (HTML).
    "MAP_TILE_URL": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "MAP_TILE_ATTRIBUTION": (
        '&copy; <a href="https://www.openstreetmap.org/copyright">'
        "OpenStreetMap</a> contributors"
    ),
    # The address search of MapWidget: a Nominatim search URL, called
    # from the editor's browser; None leaves the search box out.
    "MAP_GEOCODER_URL": "https://nominatim.openstreetmap.org/search",
    # The oEmbed providers EmbedWidget previews: None uses the built-in
    # list (content_studio.oembed.PROVIDERS); a list of {"name",
    # "endpoint", "patterns"} dicts replaces it.
    "OEMBED_PROVIDERS": None,
    "TENANT_MODEL": None,
    # Whether edit and list pages show which users have an object open;
    # a studio opts out with presence = False.
    "PRESENCE": True,
    # Whether edit pages keep unsaved changes in the editor's browser and
    # offer them back when the page opens again; a studio opts out with
    # recover_changes = False.
    "RECOVER_CHANGES": True,
    # Days unsaved changes stay in the browser before they are dropped.
    "RECOVERY_MAX_AGE": 7,
    # Whether a save from the edit page is checked against saves made
    # since the page loaded: fields only someone else changed keep their
    # value, and fields both changed are offered to choose from instead of
    # being overwritten. A studio opts out with detect_conflicts = False.
    "DETECT_CONFLICTS": True,
    # Whether editors can star models and objects as favorites, listed
    # at the top of the main menu. They are kept on the server with the
    # preferences app, in the editor's browser without it.
    "MAIN_MENU_FAVORITES": True,
    # How many of the edit pages an editor opened last the main menu's
    # Recent section lists (kept in the browser); 0 turns it off.
    "MAIN_MENU_RECENT": 5,
    # The cache alias presence is stored in. Across several processes or
    # servers it must be a shared cache (Redis, Memcached, database).
    "PRESENCE_CACHE": "default",
    # Hosts webhooks may reach although they resolve to a private,
    # loopback or link-local address, or are served over plain HTTP.
    "WEBHOOK_ALLOWED_HOSTS": [],
    # Attempts per webhook delivery before it is marked as failed.
    "WEBHOOK_MAX_ATTEMPTS": 5,
    # Seconds a webhook request may take, to connect and to respond.
    "WEBHOOK_TIMEOUT": 5,
    # Days finished webhook deliveries are kept; None keeps them.
    "WEBHOOK_DELIVERY_RETENTION": 30,
    # Days Huey keeps the records of finished Django tasks (their
    # arguments and results); None keeps them.
    "TASK_RECORD_RETENTION": 7,
    # Seconds the status page (content_studio.contrib.status) remembers
    # the services' results before checking them again; 0 checks on
    # every request.
    "STATUS_CACHE_TIMEOUT": 60,
    # Seconds after the worker's last heartbeat before the health checks
    # (content_studio.health) and content_studio_worker_alive report it
    # as stale. The heartbeat beats every minute, from a thread of the
    # worker process, also while every worker is busy.
    "HEALTH_WORKER_STALE_AFTER": 180,
    # Whether Huey's schedulers claim each periodic task and minute in the
    # default cache before they enqueue it, so that the task runs once
    # however many workers there are (content_studio.periodic). The cache
    # must be shared by the workers.
    "PERIODIC_TASK_CLAIMS": True,
    # Automatic backups (content_studio.contrib.backups): the alias in
    # Django's STORAGES the backups are saved in, and the folder there.
    "BACKUP_STORAGE": "default",
    "BACKUP_FOLDER": "content_studio/backups",
    # When backups run, as a cron expression (minute, hour, day, month,
    # day of the week); None turns scheduled backups off.
    "BACKUP_SCHEDULE": "0 3 * * *",
    # Backups kept per database; older ones are deleted. None keeps all.
    "BACKUP_KEEP": 14,
    # The database aliases backed up.
    "BACKUP_DATABASES": ["default"],
    # App labels ("app") or models ("app.Model") left out of backups, on
    # top of content types, permissions and sessions.
    "BACKUP_EXCLUDE": [],
    # Tables no Django model owns to back up too, such as another app's
    # in the same database: names or patterns ("website*", or
    # "schema.table" like "umami.*" on PostgreSQL). A list applies to
    # every database backed up, a dict maps aliases to lists. Only the
    # rows are saved: the tables must exist when a backup is restored.
    "BACKUP_TABLES": None,
    # The largest file a superuser may upload on the Backups page to
    # restore, in bytes; None has no limit (the web server may have one).
    "BACKUP_UPLOAD_MAX_SIZE": 1024**3,
    # Email activity (content_studio.contrib.email_activity): the backend
    # that delivers each email after the logging backend recorded it.
    "EMAIL_DELIVERY_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
    # Days sent emails stay in the log; None keeps them.
    "EMAIL_ACTIVITY_KEEP_DAYS": 30,
    # Store recipients masked (s***@example.com) and leave out subjects.
    "EMAIL_ACTIVITY_MASK": False,
    # Audit log (content_studio.contrib.audit_log): days activity log
    # entries and sign-in events are kept; None keeps them. Pruning an
    # entry also removes its history version.
    "AUDIT_LOG_KEEP_DAYS": None,
    # Error reports (content_studio.error_reports), only while DEBUG is
    # off: "email" mails each new error to ERROR_EMAIL (or the active
    # superusers) and notifies the superusers, "sentry" sends errors to
    # Sentry (the [sentry] extra), "off" reports nothing.
    "ERROR_REPORTS": "off",
    # Who gets the error emails: a list of addresses or a comma-separated
    # string; empty sends them to the active superusers with an address.
    "ERROR_EMAIL": [],
    # Sentry: the project's DSN, the environment and release events are
    # tagged with, and the share of requests traced (0 to 1).
    "SENTRY_DSN": "",
    "SENTRY_ENVIRONMENT": "production",
    "SENTRY_RELEASE": "",
    "SENTRY_TRACES_SAMPLE_RATE": 0,
    # Days read notifications are kept; None keeps them.
    "NOTIFICATION_RETENTION": 90,
    # Days unread notifications are kept; None (the default) keeps them.
    "NOTIFICATION_UNREAD_RETENTION": None,
    # Whether content_studio_send_notification_digest emails editors their
    # unread notifications; it needs ADMIN_URL for the links.
    "NOTIFICATION_EMAIL_DIGEST": False,
    # Versions the history app (content_studio.history) keeps per
    # object; older ones are removed on save. None keeps them all.
    "HISTORY_MAX_VERSIONS": 50,
    # The admin's absolute URL, like "https://example.com/admin/", for
    # links in emails.
    "ADMIN_URL": None,
    # Previews: the query parameter that carries a preview token on the
    # site's pages, and how long the links of Preview and Copy preview
    # link work, in seconds.
    "PREVIEW_PARAM": "preview",
    "PREVIEW_MAX_AGE": 60 * 60,
    "PASSWORD_RESET_EXPIRATION_TIME": 10,
    # Rate limit for the password reset endpoints, per IP; None disables
    # throttling.
    "PASSWORD_RESET_THROTTLE_RATE": "10/hour",
    # Rate limit for login attempts, per IP; None disables throttling.
    "LOGIN_THROTTLE_RATE": "10/min",
    # Wrong passwords per account (per username, from any IP), such as
    # "20/hour"; the account cannot log in once it is reached, until the
    # period has passed. None turns the limit off.
    "LOGIN_ACCOUNT_THROTTLE_RATE": "20/hour",
    # The captcha (content_studio.contrib.captcha): False makes every
    # check pass and renders no widget. A challenge has CAPTCHA_CHALLENGES
    # puzzles of CAPTCHA_DIFFICULTY hex characters each (about
    # 16^difficulty hashes a puzzle). CAPTCHA_THROTTLE_RATE limits
    # challenges and redeems together, per IP; None turns the limit off.
    "CAPTCHA": True,
    "CAPTCHA_CHALLENGES": 50,
    "CAPTCHA_DIFFICULTY": 4,
    "CAPTCHA_THROTTLE_RATE": "30/minute",
    # Who must log in with two-factor login (the two-factor app,
    # content_studio.contrib.two_factor): None (nobody, optional for
    # everyone), "superusers" or "all".
    "TWO_FACTOR_REQUIRED": None,
    # The name authenticator apps show for the account; None uses the
    # admin site's site_title.
    "TWO_FACTOR_ISSUER": None,
    # Wrong two-factor codes per account (on top of the login rate limit
    # per IP), such as "10/hour"; None turns the limit off.
    "TWO_FACTOR_THROTTLE_RATE": "10/hour",
    # Whether the sessions app (content_studio.contrib.sessions) emails
    # users when someone logs in to their account with a browser it has
    # not used in the last 30 days.
    "SESSIONS_NEW_DEVICE_EMAIL": False,
    # Token backend used to authenticate the admin API.
    "TOKEN_BACKEND": "content_studio.token_backends.JsonWebTokenBackend",
    # Access token lifetime in seconds; the token lives in browser memory.
    "TOKEN_LIFETIME": 60 * 60,
    # Refresh token lifetime in seconds; the token lives in an httpOnly cookie.
    "REFRESH_TOKEN_LIFETIME": 7 * 24 * 60 * 60,
    # Seconds during which a refresh token that was just used may be
    # presented again, as two tabs refreshing at once or a lost response
    # do, and renew the session. Presented again after that, it is
    # treated as copied and ends the session. 0 or None for no grace.
    "REFRESH_TOKEN_REUSE_INTERVAL": 10,
    # Seconds after login past which a session can no longer be renewed
    # and the user has to log in again; None for no maximum.
    "MAX_SESSION_LIFETIME": 30 * 24 * 60 * 60,
    # The cache alias used and logged-out tokens are recorded in. Across
    # several processes or servers it must be a shared cache (Redis,
    # Memcached, database), or a token revoked in one worker still works
    # in another.
    "TOKEN_CACHE": "default",
    # Whether the refresh token cookie is Secure (sent over HTTPS only).
    # None: secure for HTTPS requests and whenever DEBUG is off, so a
    # deployment behind a TLS-terminating proxy without
    # SECURE_PROXY_SSL_HEADER still gets a secure cookie.
    "REFRESH_COOKIE_SECURE": None,
    # Signing key for tokens; None falls back to the Django SECRET_KEY.
    "TOKEN_SIGNING_KEY": None,
    # Algorithm used to sign tokens (see PyJWT for the supported options).
    "TOKEN_ALGORITHM": "HS256",
    # Whether staff see the developer tools while DEBUG is on: a button
    # with the warnings and errors to act on, the admin API's requests
    # and the environment. They are never on without DEBUG.
    "DEVTOOLS": True,
    # Loggers, besides Content Studio's own, whose warnings and errors
    # show in the developer tools.
    "DEVTOOLS_LOGGERS": [],
    # The languages content is written in, as (code, name) pairs; the
    # first is the default. None uses settings.LANGUAGES.
    "CONTENT_LANGUAGES": None,
    # The environment the admin shows a badge for: None (no badge), a
    # name such as "staging" (production shows none) or a dict with a
    # "label" and a "color" (gray, blue, green, yellow, red or purple).
    "ENVIRONMENT": None,
}


# List of settings that may be in string import notation.
IMPORT_STRINGS = [
    "ADMIN_SITE",
    "LOGIN_BACKENDS",
    "MEDIA_LIBRARY_MODEL",
    "MEDIA_LIBRARY_FOLDER_MODEL",
    "HTML_SANITIZER",
    "TENANT_MODEL",
    "TOKEN_BACKEND",
]


# List of settings that have been removed
REMOVED_SETTINGS = []


def perform_import(val, setting_name):
    """
    If the given setting is a string import notation,
    then perform the necessary import or imports.
    """
    if val is None:
        return None
    elif isinstance(val, str):
        return import_from_string(val, setting_name)
    elif isinstance(val, (list, tuple)):
        return [import_from_string(item, setting_name) for item in val]
    return val


def import_from_string(val, setting_name):
    """
    Attempt to import a class from a string representation.
    """
    try:
        return import_string(val)
    except ImportError as e:
        msg = "Could not import '%s' for Content Studio setting '%s'. %s: %s." % (
            val,
            setting_name,
            e.__class__.__name__,
            e,
        )
        raise ImportError(msg)


class ContentStudioSettings:
    """
    A settings object that allows Django Content Studio settings to be accessed as
    properties. For example:

        from content_studio.settings import api_settings
        print(api_settings.AUTH_STRATEGIES)

    Any setting with string import paths will be automatically resolved
    and return the class, rather than the string literal.
    """

    def __init__(self, user_settings=None, defaults=None, import_strings=None):
        if user_settings:
            self._user_settings = self.__check_user_settings(user_settings)
        self.defaults = defaults or DEFAULTS
        self.import_strings = import_strings or IMPORT_STRINGS
        self._cached_attrs = set()

    @property
    def user_settings(self):
        if not hasattr(self, "_user_settings"):
            self._user_settings = getattr(settings, SETTINGS_NAMESPACE, {})
        return self._user_settings

    def __getattr__(self, attr):
        if attr not in self.defaults:
            raise AttributeError("Invalid Content Studio setting: '%s'" % attr)

        try:
            # Check if present in user settings
            val = self.user_settings[attr]
        except KeyError:
            # Fall back to defaults
            val = self.defaults[attr]

        # Coerce import strings into classes
        if attr in self.import_strings:
            val = perform_import(val, attr)

        # Cache the result
        self._cached_attrs.add(attr)
        setattr(self, attr, val)
        return val

    def __check_user_settings(self, user_settings):
        SETTINGS_DOC = "https://djangocontentstudio.org/docs/settings"
        for setting in REMOVED_SETTINGS:
            if setting in user_settings:
                raise RuntimeError(
                    "The '%s' setting has been removed. Please refer to '%s' for available settings."
                    % (setting, SETTINGS_DOC)
                )
        return user_settings

    def reload(self):
        for attr in self._cached_attrs:
            delattr(self, attr)
        self._cached_attrs.clear()
        if hasattr(self, "_user_settings"):
            delattr(self, "_user_settings")


cs_settings = ContentStudioSettings(None, DEFAULTS, IMPORT_STRINGS)


def reload_settings(*args, **kwargs):
    setting = kwargs["setting"]
    if setting == SETTINGS_NAMESPACE:
        cs_settings.reload()


setting_changed.connect(reload_settings)

allowed_cors_headers = ("x-dcs-tenant",)

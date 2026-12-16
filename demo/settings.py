"""
Django settings for the Content Studio demo project.

The demo mirrors the documented install: `django.contrib.admin` before
`content_studio`, the interface mounted under `admin/`, and models registered
with `@register`. It is intentionally plain Django — no third-party packages
are installed. One model is built on the built-in `HTMLField`
(see `demo/blog/models.py`), covering the rich text widget.
"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = "django-insecure-demo-key-not-for-production"
DEBUG = True
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    # Third-party fields with default widgets and formats (the Gear model).
    "djmoney",
    "django_countries",
    "taggit",
    "content_studio",
    "content_studio.contrib.password_reset",
    "content_studio.contrib.two_factor",
    "content_studio.contrib.status",
    "content_studio.contrib.backups",
    "content_studio.contrib.email_activity",
    "content_studio.contrib.audit_log",
    "content_studio.contrib.captcha",
    "content_studio.notifications",
    "content_studio.history",
    "content_studio.preferences",
    "content_studio.previews",
    "content_studio.comments",
    "content_studio.review",
    "demo.blog",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "content_studio.previews.middleware.PreviewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Django's Content-Security-Policy: only the site's contact page sets
    # one (csp_override), with what the captcha widget needs.
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]

ROOT_URLCONF = "demo.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.csp",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "demo" / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "demo" / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    # Backups hold the whole database: kept outside MEDIA_ROOT, unserved.
    "backups": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": BASE_DIR / "demo" / "backups"},
    },
}

# The demo has no Huey to run BACKUP_SCHEDULE; back up with
# `content_studio_backup` or Back up now.
SILENCED_SYSTEM_CHECKS = ["content_studio.W028"]

# Keep demo emails out of SMTP; password reset codes land in the console.
# They are logged on the Email activity page, then printed.
EMAIL_BACKEND = "content_studio.contrib.email_activity.backends.EmailBackend"

CONTENT_STUDIO = {
    # The languages content is written in (ArticleStudio.translations).
    "CONTENT_LANGUAGES": [("en", "English"), ("nl", "Dutch"), ("de", "German")],
    "ADMIN_SITE": "demo.blog.studio.admin_site",
    "MEDIA_LIBRARY_MODEL": "demo.blog.models.MediaItem",
    "MEDIA_LIBRARY_FOLDER_MODEL": "demo.blog.models.MediaFolder",
    "BACKUP_STORAGE": "backups",
    "EMAIL_DELIVERY_BACKEND": "django.core.mail.backends.console.EmailBackend",
    # The default per-IP rate (10/min) is fine for humans; the e2e suite
    # drives several parallel browser contexts through the same login form.
    "LOGIN_THROTTLE_RATE": "60/min",
    # Colors the Callout block in the block editor (Guides).
    "BLOCK_EDITOR_CSS": ["blog/studio/blocks.css"],
    # Sizes for the site, made for every media library image.
    "IMAGE_SIZES": {
        "card": {"width": 600, "height": 400, "fit": "cover"},
        "hero": {"width": 1920},
        "share": {"width": 1200, "height": 630, "fit": "cover", "format": "jpeg"},
    },
}

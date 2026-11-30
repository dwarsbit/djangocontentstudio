<p align="center">
  <img src="https://raw.githubusercontent.com/dwarsbit/djangocontentstudio/main/website/static/img/logo.svg" alt="Django Content Studio" width="96">
</p>

<h1 align="center">Django Content Studio</h1>

<p align="center">
  <a href="https://badge.fury.io/py/django-content-studio"><img src="https://badge.fury.io/py/django-content-studio.svg" alt="PyPI version"></a>
  <a href="https://pypi.org/project/django-content-studio/"><img src="https://img.shields.io/pypi/pyversions/django-content-studio.svg" alt="Python versions"></a>
  <a href="https://pypi.org/project/django-content-studio/"><img src="https://img.shields.io/pypi/frameworkversions/django/django-content-studio.svg" alt="Django versions"></a>
  <a href="https://github.com/dwarsbit/djangocontentstudio/actions/workflows/ci.yml"><img src="https://github.com/dwarsbit/djangocontentstudio/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License"></a>
</p>

Django Content Studio is a modern alternative to the classic Django admin.
Register the models you already have and manage them in an admin with list
pages, edit pages, a dashboard and a media library. Optional fields and
models help with content-driven projects.

<p align="center"><strong>Documentation: <a href="https://djangocontentstudio.org/">djangocontentstudio.org</a></strong></p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/dwarsbit/djangocontentstudio/main/website/static/img/screenshots/dashboard-dark.webp">
  <img src="https://raw.githubusercontent.com/dwarsbit/djangocontentstudio/main/website/static/img/screenshots/dashboard-light.webp" alt="The Content Studio dashboard with statistics, content lists and recent activity">
</picture>

## Features

- **Your models, as they are**: register a plain Django model, as in the
  classic Django admin. There is nothing to migrate to.
- **List pages** with search, filters, sorting, table, calendar, board and
  gallery views, inline editing, bulk actions, a trash and export.
- **Edit pages laid out in Python**, with widgets for dates, rich text,
  tags, colors, media and structured JSON, conditional fields, block
  fields, autosave, and widgets of your own.
- **A dashboard** with statistics, content lists, recent activity and
  background tasks.
- **Access control** that follows the permission hooks of the classic
  Django admin, down to single objects, with user management, two-factor
  login and multi-tenancy.

### CMS building blocks

Optional apps, switched on one at a time:

- **Content**: a media library with crops and image sizes, drafts and
  scheduled publishing, review and approval, previews and shared draft
  links, translated content, and history with restore.
- **Collaboration**: comments with @mentions, notifications and presence
  avatars.
- **Website**: webhooks, analytics in the admin and a self-hosted captcha.
- **Operations**: a system status page, health checks, backups, email
  activity, an audit log and error reports.

Built-in fields and models such as `HTMLField`, `ColorField` and
`ContentModel` are optional too.

Content Studio does not render your website. It manages content, the way
the classic Django admin does.

## Requirements

- Python 3.12 or later
- Django 5.2, 6.0 or 6.1

## Quick start

1. Install the package:

   ```bash
   pip install django-content-studio
   ```

2. Add the apps to your settings:

   ```python
   # mysite/settings.py
   INSTALLED_APPS = [
       "django.contrib.admin",
       "django.contrib.auth",
       "django.contrib.contenttypes",
       "django.contrib.sessions",
       "django.contrib.messages",
       "django.contrib.staticfiles",
       "rest_framework",
       "content_studio",
       "blog",
   ]
   ```

3. Mount the admin:

   ```python
   # mysite/urls.py
   from django.urls import include, path

   urlpatterns = [
       path("admin/", include("content_studio.urls")),
   ]
   ```

4. Register one of your models in your app's `admin.py`. The example uses
   an `Article` model with a `title` and a `status` field:

   ```python
   # blog/admin.py
   from content_studio import register
   from content_studio.admin import ModelStudio

   from .models import Article


   @register(Article)
   class ArticleStudio(ModelStudio):
       table_display = ["title", "status"]
       list_filter = ["status"]
       search_fields = ["title"]
   ```

5. Start the development server, open `/admin/` and log in with a staff
   account.

Continue with [Getting started](https://djangocontentstudio.org/docs/getting-started)
in the documentation.

## Documentation

The full documentation is at [djangocontentstudio.org](https://djangocontentstudio.org/).
Good places to start:

- [Introduction](https://djangocontentstudio.org/docs/intro): what Content Studio is, and what it is not
- [Getting started](https://djangocontentstudio.org/docs/getting-started): installation and your first model
- [Guides](https://djangocontentstudio.org/docs/guides/set-up): set up a project, move from the classic Django admin, build forms, display content and deploy
- [Apps overview](https://djangocontentstudio.org/docs/apps): the CMS building blocks and how to switch each one on
- [Registering models](https://djangocontentstudio.org/docs/registering-models): studio options, singletons and inlines
- [Edit page layout](https://djangocontentstudio.org/docs/edit-page): form sets, the sidebar and components
- [Access control](https://djangocontentstudio.org/docs/permissions): model and object permissions
- [Deployment](https://djangocontentstudio.org/docs/deployment): a deployment checklist and what Content Studio protects
- [How it compares](https://djangocontentstudio.org/docs/comparison): Content Studio next to admin themes and content management systems
- [AI agents](https://djangocontentstudio.org/docs/ai-agents): `llms.txt` and an agent skill for AI coding agents

See also [Django Headless](https://djangoheadless.org), if you need an API
for your own clients.

## Contributing and support

- Read [CONTRIBUTING.md](CONTRIBUTING.md) to set up the project and propose a change.
- Report bugs in [GitHub Issues](https://github.com/dwarsbit/djangocontentstudio/issues) and ask questions in [GitHub Discussions](https://github.com/dwarsbit/djangocontentstudio/discussions).
- Report security problems privately; see [SECURITY.md](SECURITY.md).

## License

MIT; see [LICENSE](LICENSE). Changes are listed in the [changelog](CHANGELOG.md).

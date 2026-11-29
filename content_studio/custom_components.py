"""
What CustomWidget and CustomFormat share: the component name and script
rules, the script's URL, and the lookups the system checks use.

A custom widget or format is a React component of the project's own,
in a static JavaScript file the admin loads the first time a page shows
it. The file registers the component by name (registerWidget or
registerFormat from "@content-studio/admin").
"""

import json
import re
from typing import Any, Iterator

from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage

# A component name: dot-separated words, such as "acme.StarMap". A
# prefix of your own keeps it apart from other projects' components.
COMPONENT_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z][A-Za-z0-9_-]*)*")

SCRIPT_EXTENSIONS = (".js", ".mjs")


# The modules the admin shares with custom scripts, and their files in
# content_studio/runtime/ (written by the frontend build; the frontend's
# src/runtime/modules.ts lists the same).
RUNTIME_MODULES = {
    "react": "react",
    "react/jsx-runtime": "react-jsx-runtime",
    "react/jsx-dev-runtime": "react-jsx-dev-runtime",
    "react-dom": "react-dom",
    "@content-studio/admin": "admin",
    "@content-studio/ui": "ui",
}


def import_map(token: str) -> str:
    """
    The admin page's import map, as JSON safe inside a script tag: it
    maps the bare module names a custom script imports to the admin's
    runtime modules.
    """
    imports = {
        name: f"{script_url(f'content_studio/runtime/{file}.js')}?v={token}"
        for name, file in RUNTIME_MODULES.items()
    }

    return json.dumps({"imports": imports}).replace("<", "\\u003c")


def component_error(owner: str, component) -> str | None:
    """Why component cannot name a custom component, or None."""
    if not isinstance(component, str) or not COMPONENT_NAME.fullmatch(component):
        return (
            f'{owner}.component must be a name like "acme.StarMap" (letters, '
            f"digits, _ and -, in dot-separated parts); got {component!r}."
        )

    return None


def script_error(owner: str, js) -> str | None:
    """Why js cannot be the path of a custom component's script, or None."""
    if not isinstance(js, str) or not js:
        return f"{owner}.js must be the path of a static file; got {js!r}."

    if "://" in js or js.startswith(("/", "\\")) or ".." in js.split("/"):
        return (
            f"{owner}.js must be a path inside your static files, such as "
            f'"blog/studio/star-map.js", not a URL or an absolute path; got {js!r}.'
        )

    if not js.endswith(SCRIPT_EXTENSIONS):
        return f"{owner}.js must be a .js or .mjs file; got {js!r}."

    return None


def check_class(cls):
    """
    Validates the component and js a subclass sets, when its class is
    defined. Either may be left for a further subclass to set.
    """
    owner = cls.__name__

    if "component" in cls.__dict__ and cls.component is not None:
        error = component_error(owner, cls.component)

        if error:
            raise ValueError(error)

    if "js" in cls.__dict__ and cls.js is not None:
        error = script_error(owner, cls.js)

        if error:
            raise ValueError(error)


def script_url(js: str) -> str:
    """
    The URL of a static script, through the static files storage, so a
    manifest storage gives the hashed name. A file the manifest lacks
    (the system checks report it) gets its plain static URL.
    """
    try:
        return staticfiles_storage.url(js)
    except ValueError:
        return f"{settings.STATIC_URL or '/static/'}{js}"


def serialize(obj, name: str) -> dict[str, Any]:
    """A custom widget or format, as the admin needs it."""
    owner = obj.__class__.__name__

    for error in (
        component_error(owner, obj.component),
        script_error(owner, obj.js),
    ):
        if error:
            raise ValueError(error)

    return {
        "name": name,
        "component": obj.component,
        "script": script_url(obj.js),
        "options": {
            key: value for key, value in obj.get_options().items() if value is not None
        },
    }


def custom_kind(value, base) -> type | None:
    """The custom widget or format class of value (a class or instance), or None."""
    cls = value if isinstance(value, type) else type(value)

    return cls if isinstance(cls, type) and issubclass(cls, base) else None


def iter_used(site) -> Iterator[tuple[str, Any]]:
    """
    Every widget and format the site's configuration names, with where:
    the default mappings, each studio's (and inline's) form fields and
    table columns, and the widget_class and format_class of the models'
    fields.
    """
    from .form import Field, TableColumn
    from .utils import flatten

    for key, widget in (getattr(site, "default_widget_mapping", None) or {}).items():
        yield f"default_widget_mapping[{key!r}]", widget

    for key, frmt in (getattr(site, "default_format_mapping", None) or {}).items():
        yield f"default_format_mapping[{key!r}]", frmt

    seen = set()

    def studios():
        for studio in getattr(site, "_registry", {}).values():
            yield studio

            for inline in getattr(studio, "inlines", None) or []:
                yield inline

    for studio in studios():
        name = getattr(studio, "__name__", None) or studio.__class__.__name__
        entries = (
            list(getattr(studio, "edit_main", None) or [])
            + list(getattr(studio, "edit_sidebar", None) or [])
            + list(getattr(studio, "edit_header", None) or [])
        )

        for field in flatten(
            [e.get_fields() if hasattr(e, "get_fields") else [e] for e in entries]
        ):
            if isinstance(field, Field) and field.widget is not None:
                yield f"{name} field {field.name!r}", field.widget

        for column in getattr(studio, "table_display", None) or []:
            if isinstance(column, TableColumn) and column.format is not None:
                yield f"{name} column {column.field!r}", column.format

        model = getattr(studio, "model", None)

        if model is None or model in seen:
            continue

        seen.add(model)

        for model_field in model._meta.get_fields():
            for attr in ("widget_class", "format_class"):
                value = getattr(model_field, attr, None)

                if value is not None:
                    yield (
                        f"{model._meta.label_lower}.{model_field.name}.{attr}",
                        value,
                    )


def errors(site, base) -> list[str]:
    """
    The custom widgets or formats (subclasses of base) the site uses
    that cannot load: no component or js, a script no static files
    finder has, or one component name for two different scripts.
    """
    messages = []
    by_name: dict[str, tuple[str, type]] = {}
    checked = set()

    for where, value in iter_used(site):
        cls = custom_kind(value, base)

        if cls is None or cls is base:
            if cls is base:
                messages.append(
                    f"{where}: use a subclass of {base.__name__} that sets "
                    "component and js."
                )
            continue

        if cls in checked:
            continue

        checked.add(cls)
        owner = cls.__name__

        if not cls.component or not cls.js:
            missing = " and ".join(
                attr for attr in ("component", "js") if not getattr(cls, attr)
            )
            messages.append(f"{owner} ({where}) does not set {missing}.")
            continue

        if not finders.find(cls.js):
            messages.append(
                f"{owner}.js names the static file {cls.js!r}, which no static "
                "files finder has."
            )

        other = by_name.get(cls.component)

        if other and other[0] != cls.js:
            messages.append(
                f"{owner} and {other[1].__name__} both use the component name "
                f"{cls.component!r} with different scripts ({cls.js!r} and "
                f"{other[0]!r}); give each component its own name."
            )
        else:
            by_name.setdefault(cls.component, (cls.js, cls))

    return messages

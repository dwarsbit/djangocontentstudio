"""
Short labels for browsers, such as "Firefox on macOS", and the kind of
device a browser runs on. Used by the audit log and the sessions app.
"""

import re

from django.utils.translation import gettext as _

# Browsers, most specific first: Edge and Opera say Chrome too, Chrome
# says Safari.
BROWSERS = [
    ("Edge", re.compile(r"Edg(?:e|A|iOS)?/")),
    ("Opera", re.compile(r"OPR/|Opera")),
    ("Samsung Internet", re.compile(r"SamsungBrowser/")),
    ("Firefox", re.compile(r"Firefox/|FxiOS/")),
    ("Chrome", re.compile(r"Chrome/|CriOS/")),
    ("Safari", re.compile(r"Safari/")),
]

SYSTEMS = [
    ("iOS", re.compile(r"iPhone|iPad|iPod")),
    ("Android", re.compile(r"Android")),
    ("ChromeOS", re.compile(r"CrOS")),
    ("Windows", re.compile(r"Windows")),
    ("macOS", re.compile(r"Mac OS X|Macintosh")),
    ("Linux", re.compile(r"Linux")),
]

TABLET = re.compile(r"iPad|Tablet|Android(?!.*Mobile)")
PHONE = re.compile(r"iPhone|iPod|Mobile|Android")


def browser_and_system(user_agent: str) -> tuple[str, str]:
    """The browser's and the operating system's names, "" when unknown."""
    if not user_agent:
        return "", ""

    browser = next(
        (name for name, pattern in BROWSERS if pattern.search(user_agent)), ""
    )
    system = next((name for name, pattern in SYSTEMS if pattern.search(user_agent)), "")

    return browser, system


def describe_user_agent(user_agent: str) -> str:
    """A short label for a user agent, such as "Firefox on macOS"."""
    if not user_agent:
        return ""

    browser, system = browser_and_system(user_agent)

    if browser and system:
        return _("%(browser)s on %(system)s") % {"browser": browser, "system": system}

    return browser or system or user_agent[:60]


def device_kind(user_agent: str) -> str:
    """ "tablet", "phone" or "desktop"."""
    if TABLET.search(user_agent or ""):
        return "tablet"

    if PHONE.search(user_agent or ""):
        return "phone"

    return "desktop"

"""Emails with a plain-text body, an HTML version and an illustration.

Every email Content Studio sends to a person (invites, password links and
reset codes, two-factor resets, email changes, new logins, the test email
and the notification digest) goes out as ``multipart/alternative``: the
plain-text body first, then an HTML version on the shared layout
``content_studio/email/base.html``. The HTML version shows one of the
pictures in ``illustrations/`` as an inline attachment (a Content-ID the
HTML points to with ``cid:``), so mail clients show it without loading
anything from the site.

The PNG files are drawn from the admin's SVG illustrations by
``npm run build:email-illustrations`` (frontend/scripts).
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import NamedTuple

from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

ILLUSTRATIONS = Path(__file__).resolve().parent / "illustrations"


class InlineImage(NamedTuple):
    cid: str
    content: bytes
    subtype: str
    filename: str


@cache
def _read(name: str) -> bytes:
    return (ILLUSTRATIONS / f"{name}.png").read_bytes()


def illustration(name: str) -> InlineImage:
    """The picture ``name`` (a file in ``illustrations/``) as an inline image."""
    return InlineImage(
        cid=f"illustration-{name}@content-studio",
        content=_read(name),
        subtype="png",
        filename=f"{name}.png",
    )


class StudioEmail(EmailMultiAlternatives):
    """An email whose HTML version shows inline images.

    The HTML alternative and its images go in a ``multipart/related`` part::

        multipart/alternative
          text/plain
          multipart/related
            text/html
            image/png (Content-ID, inline)

    The images are not in ``attachments``, so the email activity log does
    not list them as files someone attached.
    """

    def __init__(self, *args, inline_images=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.inline_images = list(inline_images)

    if hasattr(EmailMultiAlternatives, "_add_bodies"):
        # Django 6.0 and later build messages with the modern email API.

        def _add_bodies(self, msg):
            msg = super()._add_bodies(msg)

            if self.inline_images and self.alternatives:
                html = next(
                    (
                        part
                        for part in msg.iter_parts()
                        if part.get_content_type() == "text/html"
                    ),
                    None,
                )

                for image in self.inline_images if html is not None else ():
                    html.add_related(
                        image.content,
                        maintype="image",
                        subtype=image.subtype,
                        cid=f"<{image.cid}>",
                        disposition="inline",
                        filename=image.filename,
                    )

            return msg

    else:  # pragma: no cover - Django 5.2

        def _create_alternatives(self, msg):
            from email.mime.image import MIMEImage

            from django.core.mail.message import SafeMIMEMultipart

            msg = super()._create_alternatives(msg)

            if not (self.inline_images and self.alternatives):
                return msg

            encoding = self.encoding or "utf-8"
            parts = msg.get_payload()

            for index, part in enumerate(parts):
                if part.get_content_type() != "text/html":
                    continue

                related = SafeMIMEMultipart(_subtype="related", encoding=encoding)
                related.attach(part)

                for image in self.inline_images:
                    picture = MIMEImage(image.content, _subtype=image.subtype)
                    picture.add_header("Content-ID", f"<{image.cid}>")
                    picture.add_header(
                        "Content-Disposition", "inline", filename=image.filename
                    )
                    related.attach(picture)

                parts[index] = related
                break

            return msg


def build_email(
    *,
    subject: str,
    to: list[str],
    template: str,
    context: dict,
    picture: str,
    body: str | None = None,
    **kwargs,
) -> StudioEmail:
    """An email from ``<template>.txt`` and ``<template>.html``.

    ``picture`` names a file in ``illustrations/``. Pass ``body`` to use a
    ready plain-text body instead of rendering ``<template>.txt``.
    """
    image = illustration(picture)
    context = {**context, "subject": subject, "illustration_cid": image.cid}
    message = StudioEmail(
        subject=subject,
        body=body if body is not None else render_to_string(f"{template}.txt", context),
        to=to,
        inline_images=[image],
        **kwargs,
    )
    message.attach_alternative(
        render_to_string(f"{template}.html", context), "text/html"
    )
    return message


def send_email(**kwargs) -> int:
    """Build an email with :func:`build_email` and send it."""
    return build_email(**kwargs).send()

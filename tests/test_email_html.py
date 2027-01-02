"""Emails to people: a plain-text body plus an HTML version with an inline
illustration (multipart/related, Content-ID)."""

import pytest
from django.contrib.auth import models as auth_models
from django.core import mail

from content_studio.emails import ILLUSTRATIONS, build_email, illustration

PICTURES = [
    "invite",
    "password",
    "two-factor",
    "new-login",
    "email-changed",
    "test",
    "digest",
]


def html_of(message) -> str:
    return next(c for c, mimetype in message.alternatives if mimetype == "text/html")


def assert_html_with_picture(message, picture):
    cid = f"illustration-{picture}@content-studio"
    msg = message.message()

    assert msg.get_content_type() == "multipart/alternative"
    plain, related = msg.get_payload()
    assert plain.get_content_type() == "text/plain"
    assert related.get_content_type() == "multipart/related"

    html, image = related.get_payload()
    assert html.get_content_type() == "text/html"
    assert f'src="cid:{cid}"' in html_of(message)
    assert image.get_content_type() == "image/png"
    assert image["Content-ID"] == f"<{cid}>"
    assert image.get_content_disposition() == "inline"
    assert (
        image.get_payload(decode=True)
        == (ILLUSTRATIONS / f"{picture}.png").read_bytes()
    )

    # Not a file someone attached: the email log lists none.
    assert message.attachments == []


@pytest.mark.parametrize("picture", PICTURES)
def test_every_picture_ships(picture):
    content = illustration(picture).content

    assert content.startswith(b"\x89PNG")


def test_build_email(settings):
    message = build_email(
        subject="Test email from Site",
        to=["kim@example.com"],
        template="content_studio/email_activity/test",
        context={"site_title": "Site", "sender": "kim"},
        picture="test",
    )

    assert "This is a test email from Site" in message.body
    assert "<h1" in html_of(message) and "Test email from Site" in html_of(message)
    assert "Sent by Site" in html_of(message)
    assert_html_with_picture(message, "test")


def test_html_escapes_values():
    message = build_email(
        subject="Hi",
        to=["kim@example.com"],
        template="content_studio/users/email_changed",
        context={"name": "<b>Kim</b>", "site_title": "Site", "email": "a@b.c"},
        picture="email-changed",
    )

    assert "&lt;b&gt;Kim&lt;/b&gt;" in html_of(message)
    assert "<b>Kim</b>" in message.body


@pytest.fixture
def maya(db):
    return auth_models.User.objects.create_user(
        username="maya", email="maya@example.com", first_name="Maya", is_staff=True
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "kind,picture,label",
    [
        ("invite", "invite", "Set your password"),
        ("password", "password", "Set a new password"),
    ],
)
def test_link_emails(maya, kind, picture, label):
    from content_studio.password_links import _send_link_mail

    _send_link_mail(maya.pk, kind, "https://example.com/studio/", "Leon")

    message = mail.outbox[0]
    link = "https://example.com/studio/set-password?uid="
    assert link in message.body
    assert f'href="{link}' in html_of(message)
    assert label in html_of(message)
    assert "Leon" in html_of(message)
    assert_html_with_picture(message, picture)


@pytest.mark.django_db
def test_two_factor_reset_email(maya):
    from content_studio.contrib.two_factor.service import send_reset_mail

    send_reset_mail(maya.pk, "Leon")

    assert "Leon reset your two-factor login" in html_of(mail.outbox[0])
    assert_html_with_picture(mail.outbox[0], "two-factor")


def test_email_changed_email():
    from content_studio.profile import send_email_changed_mail

    send_email_changed_mail("old@example.com", "Maya")

    assert "old@example.com" in html_of(mail.outbox[0])
    assert_html_with_picture(mail.outbox[0], "email-changed")


def test_new_login_email():
    from content_studio.contrib.sessions.emails import send_new_login_mail

    send_new_login_mail(
        "maya@example.com",
        "Maya",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/17.0 Safari/605.1.15",
        "203.0.113.9",
        "2026-12-14T10:00:00+00:00",
        "https://example.com/admin/profile/security",
    )

    html = html_of(mail.outbox[0])
    assert "203.0.113.9" in html
    assert 'href="https://example.com/admin/profile/security"' in html
    assert "Review your sessions" in html
    assert_html_with_picture(mail.outbox[0], "new-login")


@pytest.mark.django_db
def test_password_reset_emails():
    from content_studio.contrib.password_reset import tasks
    from content_studio.contrib.password_reset.models import PasswordResetCode

    reset = PasswordResetCode.objects.create(email="a@example.com")
    tasks.send_reset_code.call(reset.pk)
    tasks.send_reset_confirmation.call("a@example.com")

    code, confirmation = mail.outbox
    assert code.body == "Your password reset code is: " + reset.code
    assert reset.code in html_of(code)
    assert_html_with_picture(code, "password")
    assert "Your password has been reset." in confirmation.body
    assert_html_with_picture(confirmation, "password")

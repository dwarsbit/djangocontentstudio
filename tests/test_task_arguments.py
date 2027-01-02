"""
What the studio's email tasks are given. A task backend may keep a task's
arguments long after it ran (Huey's Django tasks backend keeps a record
of every task), so the tasks get ids and look the rest up when sending:
no set-password token, and no address the task can find itself.
"""

import json
from unittest import mock

from django.contrib.auth import models as auth_models
from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient, APIRequestFactory

from content_studio import password_links, profile
from content_studio.contrib.password_reset import tasks as reset_tasks
from content_studio.contrib.password_reset import views as reset_views
from content_studio.contrib.password_reset.models import PasswordResetCode
from content_studio.contrib.sessions import emails as session_emails
from content_studio.settings import cs_settings
from content_studio.token_backends.jwt import create_access_token

User = auth_models.User


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {create_access_token(user)}")
    return client


def stored(enqueue):
    """What the task was enqueued with, as a backend would store it."""
    return json.dumps([[call.args, call.kwargs] for call in enqueue.call_args_list])


class SetPasswordLinkTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin", password="Admin-Secret-42", email="admin@example.com"
        )
        self.user = User.objects.create_user(
            username="maya", email="maya@example.com", is_staff=True
        )

    def send(self):
        with self.captureOnCommitCallbacks(execute=True):
            return client_for(self.admin).post(
                f"/api/content/auth.user/{self.user.pk}/password-link"
            )

    def test_the_task_gets_no_token(self):
        with mock.patch.object(password_links, "send_link_task") as task:
            self.assertEqual(self.send().status_code, 200)

        arguments = stored(task.enqueue)
        self.assertNotIn("token", arguments)
        self.assertNotIn("set-password", arguments)
        self.assertNotIn("maya@example.com", arguments)
        self.assertEqual(
            task.enqueue.call_args.args[:3],
            (self.user.pk, password_links.INVITE, "http://testserver/"),
        )

    def test_an_invite_on_user_creation_gets_no_token(self):
        with mock.patch.object(password_links, "send_link_task") as task:
            with self.captureOnCommitCallbacks(execute=True):
                response = client_for(self.admin).post(
                    "/api/content/auth.user",
                    {
                        "username": "noor",
                        "email": "noor@example.com",
                        "is_staff": True,
                        "is_active": True,
                    },
                    format="json",
                )

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(task.enqueue.call_count, 1)
        self.assertNotIn("token", stored(task.enqueue))

    def test_the_mail_has_a_working_link(self):
        self.send()

        body = mail.outbox[0].body
        self.assertIn("http://testserver/set-password?uid=", body)
        query = body.split("set-password?", 1)[1].split()[0]
        uid, token = (part.split("=", 1)[1] for part in query.split("&"))
        self.assertEqual(password_links.get_link_user(uid, token), self.user)

    @mock.patch.object(cs_settings, "ADMIN_URL", "https://example.com/studio")
    def test_the_mail_link_uses_admin_url(self):
        with mock.patch.object(password_links, "send_link_task") as task:
            self.send()

        self.assertEqual(task.enqueue.call_args.args[2], "https://example.com/studio/")
        password_links.send_link_mail(*task.enqueue.call_args.args)
        self.assertIn(
            "https://example.com/studio/set-password?uid=", mail.outbox[0].body
        )

    def test_a_task_with_a_complete_link_still_sends_it(self):
        # Enqueued by an older version, before an upgrade.
        link = password_links.make_link(self.user, root="https://example.com/old/")

        password_links.send_link_mail(
            self.user.pk, password_links.RESET, link, "Leon", "en"
        )

        self.assertIn(link, mail.outbox[0].body)


class EmailChangedTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="maya",
            email="maya@example.com",
            password="old-Secret-42",
            first_name="Maya",
            is_staff=True,
        )

    def test_the_task_gets_the_old_address_and_an_id(self):
        with mock.patch.object(profile, "send_email_changed_mail_task") as task:
            with self.captureOnCommitCallbacks(execute=True):
                response = client_for(self.user).patch(
                    "/api/profile",
                    {"email": "maya@example.org", "current_password": "old-Secret-42"},
                    format="json",
                )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(task.enqueue.call_args.args, ("maya@example.com",))
        self.assertEqual(task.enqueue.call_args.kwargs["user_id"], self.user.pk)
        self.assertNotIn("Maya", stored(task.enqueue))
        self.assertNotIn("maya@example.org", stored(task.enqueue))

    def test_the_mail_names_the_user(self):
        profile.send_email_changed_mail("maya@example.com", user_id=self.user.pk)

        self.assertEqual(mail.outbox[0].to, ["maya@example.com"])
        self.assertIn("Maya", mail.outbox[0].body)

    def test_old_arguments_still_send(self):
        profile.send_email_changed_mail("maya@example.com", "Maya", "en")

        self.assertIn("Maya", mail.outbox[0].body)


@override_settings(CONTENT_STUDIO={"SESSIONS_NEW_DEVICE_EMAIL": True})
class NewLoginTests(TestCase):
    CHROME = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    )
    SAFARI = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
    )

    def setUp(self):
        self.user = User.objects.create_user(
            username="alex",
            email="alex@example.com",
            password="Alex-Secret-42",
            is_staff=True,
        )

    def login(self, user_agent):
        client = APIClient(HTTP_USER_AGENT=user_agent)
        with self.captureOnCommitCallbacks(execute=True):
            response = client.post(
                "/api/login/usernamepassword",
                {"username": "alex", "password": "Alex-Secret-42"},
                format="json",
            )
        self.assertEqual(response.status_code, 200, response.content)

    def test_the_task_gets_the_session_not_the_address(self):
        self.login(self.CHROME)

        with mock.patch.object(session_emails, "send_new_login_mail_task") as task:
            self.login(self.SAFARI)

        self.assertEqual(task.enqueue.call_count, 1)
        arguments = stored(task.enqueue)
        self.assertIn("sid", task.enqueue.call_args.kwargs)
        self.assertNotIn("alex@example.com", arguments)
        self.assertNotIn("127.0.0.1", arguments)
        self.assertNotIn("iPhone", arguments)

        session_emails.send_new_login_mail(**task.enqueue.call_args.kwargs)

        message = mail.outbox[0]
        self.assertEqual(message.to, ["alex@example.com"])
        self.assertIn("Safari on iOS", message.body)
        self.assertIn("127.0.0.1", message.body)

    def test_old_arguments_still_send(self):
        session_emails.send_new_login_mail(
            "alex@example.com",
            "Alex",
            self.SAFARI,
            "203.0.113.9",
            "2026-12-14T10:00:00+00:00",
            "https://example.com/admin/profile/security",
        )

        self.assertIn("203.0.113.9", mail.outbox[0].body)

    def test_a_removed_session_sends_nothing(self):
        session_emails.send_new_login_mail(
            time="2026-12-14T10:00:00+00:00", url="https://example.com/", sid="gone"
        )

        self.assertEqual(mail.outbox, [])


class ResetConfirmationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="a", email="a@example.com", password="x", is_staff=True
        )

    def test_the_task_gets_an_id(self):
        code = PasswordResetCode.objects.create(email="a@example.com")

        with mock.patch.object(reset_views, "send_reset_confirmation") as task:
            with self.captureOnCommitCallbacks(execute=True):
                response = reset_views.PasswordResetSubmissionView.as_view()(
                    APIRequestFactory().post(
                        "/",
                        {
                            "email": "a@example.com",
                            "code": code.code,
                            "password": "new-password-123",
                        },
                        format="json",
                    )
                )

        self.assertEqual(response.status_code, 204)
        self.assertEqual(task.enqueue.call_args.kwargs["user_id"], self.user.pk)
        self.assertNotIn("a@example.com", stored(task.enqueue))

    def test_the_mail_goes_to_the_user(self):
        reset_tasks.send_reset_confirmation.call(user_id=self.user.pk)

        self.assertEqual(mail.outbox[0].to, ["a@example.com"])

    def test_old_arguments_still_send(self):
        reset_tasks.send_reset_confirmation.call("a@example.com", "en")

        self.assertEqual(mail.outbox[0].to, ["a@example.com"])

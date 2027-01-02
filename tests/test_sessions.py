"""
Tests for the sessions app (content_studio.contrib.sessions): the rows
the token backend keeps, the Security tab's endpoints, the new-login
email and pruning.
"""

import datetime
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import caches
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from content_studio.contrib.sessions import tracking
from content_studio.contrib.sessions.models import UserSession
from content_studio.settings import cs_settings
from content_studio.token_backends.jwt import create_refresh_token
from content_studio.user_agents import (
    browser_and_system,
    describe_user_agent,
    device_kind,
)

LOGIN_URL = "/api/login/usernamepassword"
REFRESH_URL = "/api/tokens/jsonwebtoken/refresh"
LOGOUT_URL = "/api/tokens/jsonwebtoken/logout"
PROFILE_URL = "/api/profile"
SESSIONS_URL = "/api/profile/sessions"
END_URL = "/api/profile/sessions/end"
END_OTHERS_URL = "/api/profile/sessions/end-others"

CHROME_MAC = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)
SAFARI_IPAD = (
    "Mozilla/5.0 (iPad; CPU OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)
FIREFOX_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0"
)


class SessionsTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="alex",
            email="alex@example.com",
            password="old-Secret-42",
            is_staff=True,
        )

    def login(self, user_agent=CHROME_MAC, username="alex", password="old-Secret-42"):
        """A logged-in client in a browser of its own."""
        client = APIClient(HTTP_USER_AGENT=user_agent)
        response = client.post(
            LOGIN_URL, {"username": username, "password": password}, format="json"
        )
        assert response.status_code == 200, response.content
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['access']}")
        return client

    def sessions(self, client):
        response = client.get(SESSIONS_URL)
        assert response.status_code == 200, response.content
        return response.json()["items"]


class RowTests(SessionsTestCase):
    def test_a_login_records_the_session(self):
        self.login()

        session = UserSession.objects.get()
        self.assertEqual(session.user, self.user)
        self.assertEqual(session.method, "password")
        self.assertEqual(session.user_agent, CHROME_MAC)
        self.assertEqual(session.ip_address, "127.0.0.1")
        self.assertIsNone(session.ended_at)
        self.assertAlmostEqual(
            (session.expires_at - timezone.now()).total_seconds(),
            cs_settings.REFRESH_TOKEN_LIFETIME,
            delta=5,
        )

    def test_a_refresh_follows_the_new_token(self):
        client = self.login()
        session = UserSession.objects.get()
        UserSession.objects.filter(pk=session.pk).update(
            last_active_at=timezone.now() - datetime.timedelta(hours=2),
            expires_at=timezone.now() + datetime.timedelta(days=1),
        )

        client.credentials()
        self.assertEqual(client.post(REFRESH_URL).status_code, 200)

        session.refresh_from_db()
        self.assertLess(timezone.now() - session.last_active_at, datetime.timedelta(1))
        self.assertGreater(
            session.expires_at, timezone.now() + datetime.timedelta(days=6)
        )
        self.assertEqual(UserSession.objects.count(), 1)

    def test_a_session_from_before_the_app_gets_its_row_on_refresh(self):
        auth_time = int(timezone.now().timestamp()) - 3600
        token = create_refresh_token(self.user, sid="a" * 32, auth_time=auth_time)
        client = APIClient(HTTP_USER_AGENT=FIREFOX_WINDOWS)
        client.cookies["__dcs-refresh__"] = token

        self.assertEqual(client.post(REFRESH_URL).status_code, 200)

        session = UserSession.objects.get(sid="a" * 32)
        self.assertEqual(int(session.created_at.timestamp()), auth_time)
        self.assertEqual(session.user_agent, FIREFOX_WINDOWS)

    def test_logging_out_ends_the_row(self):
        client = self.login()

        client.post(LOGOUT_URL)

        session = UserSession.objects.get()
        self.assertIsNotNone(session.ended_at)
        self.assertEqual(session.end_reason, UserSession.LOGGED_OUT)

    def test_use_is_recorded_at_most_every_few_minutes(self):
        client = self.login()
        session = UserSession.objects.get()
        caches[cs_settings.TOKEN_CACHE].delete(tracking._touch_key(session.sid))
        long_ago = timezone.now() - datetime.timedelta(hours=1)
        UserSession.objects.filter(pk=session.pk).update(last_active_at=long_ago)

        client.get(PROFILE_URL)
        session.refresh_from_db()
        touched = session.last_active_at
        self.assertGreater(touched, long_ago)

        UserSession.objects.filter(pk=session.pk).update(last_active_at=long_ago)
        client.get(PROFILE_URL)
        session.refresh_from_db()
        self.assertEqual(session.last_active_at, long_ago)

    def test_a_password_change_replaces_the_session_and_keeps_its_login_time(self):
        client = self.login()
        other = self.login(SAFARI_IPHONE)
        first = UserSession.objects.get(user_agent=CHROME_MAC)

        response = client.post(
            "/api/profile/password",
            {"current_password": "old-Secret-42", "new_password": "new-Secret-42"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['access']}")

        first.refresh_from_db()
        self.assertEqual(first.end_reason, UserSession.REPLACED)
        replacement = UserSession.objects.get(
            ended_at__isnull=True, user_agent=CHROME_MAC
        )
        self.assertEqual(replacement.created_at, first.created_at)
        self.assertEqual(replacement.method, "password")

        # The phone's session ended with the old password.
        items = self.sessions(client)
        self.assertEqual([item["label"] for item in items], ["Chrome on macOS"])
        self.assertEqual(other.get(PROFILE_URL).status_code, 401)


class EndpointTests(SessionsTestCase):
    def test_the_profile_offers_the_sessions(self):
        client = self.login()

        self.assertTrue(client.get(PROFILE_URL).json()["sessions"])

    def test_the_list_puts_this_browser_first(self):
        phone = self.login(SAFARI_IPHONE)
        client = self.login()

        items = self.sessions(client)

        self.assertEqual(
            [(item["label"], item["device"], item["current"]) for item in items],
            [("Chrome on macOS", "desktop", True), ("Safari on iOS", "phone", False)],
        )
        self.assertEqual(items[0]["ip_address"], "127.0.0.1")
        self.assertEqual(items[0]["method"], "password")
        self.assertTrue(self.sessions(phone)[0]["current"])

    def test_only_the_users_own_sessions(self):
        get_user_model().objects.create_user(
            username="sam", password="sam-Secret-42", is_staff=True
        )
        self.login(username="sam", password="sam-Secret-42")
        client = self.login()

        self.assertEqual(len(self.sessions(client)), 1)

    def test_ended_and_expired_sessions_are_not_listed(self):
        self.login(SAFARI_IPHONE).post(LOGOUT_URL)
        self.login(FIREFOX_WINDOWS)
        UserSession.objects.filter(user_agent=FIREFOX_WINDOWS).update(
            expires_at=timezone.now() - datetime.timedelta(minutes=1)
        )
        client = self.login()

        self.assertEqual(
            [item["label"] for item in self.sessions(client)], ["Chrome on macOS"]
        )

    def test_logging_out_another_session(self):
        phone = self.login(SAFARI_IPHONE)
        client = self.login()
        phone_session = UserSession.objects.get(user_agent=SAFARI_IPHONE)

        response = client.post(END_URL, {"id": phone_session.pk}, format="json")

        self.assertEqual(response.status_code, 204)
        phone_session.refresh_from_db()
        self.assertEqual(phone_session.end_reason, UserSession.ENDED)
        # Its access token stops working at once, and it cannot refresh.
        self.assertEqual(phone.get(PROFILE_URL).status_code, 401)
        phone.credentials()
        self.assertEqual(phone.post(REFRESH_URL).status_code, 401)
        self.assertEqual(client.get(PROFILE_URL).status_code, 200)

    def test_an_ended_session_cannot_refresh_after_the_cache_is_cleared(self):
        phone = self.login(SAFARI_IPHONE)
        client = self.login()
        phone_session = UserSession.objects.get(user_agent=SAFARI_IPHONE)
        client.post(END_URL, {"id": phone_session.pk}, format="json")

        caches[cs_settings.TOKEN_CACHE].clear()

        phone.credentials()
        self.assertEqual(phone.post(REFRESH_URL).status_code, 401)

    def test_an_ended_session_stays_ended_after_the_cache_is_cleared(self):
        """The access token too, not only the refresh (the row decides)."""
        phone = self.login(SAFARI_IPHONE)
        client = self.login()
        phone_session = UserSession.objects.get(user_agent=SAFARI_IPHONE)
        client.post(END_URL, {"id": phone_session.pk}, format="json")

        caches[cs_settings.TOKEN_CACHE].clear()

        self.assertEqual(phone.get(PROFILE_URL).status_code, 401)
        self.assertEqual(client.get(PROFILE_URL).status_code, 200)

    def test_a_logged_out_session_stays_ended_after_the_cache_is_cleared(self):
        client = self.login()
        client.post(LOGOUT_URL)

        caches[cs_settings.TOKEN_CACHE].clear()

        self.assertEqual(client.get(PROFILE_URL).status_code, 401)

    def test_this_session_is_not_ended_from_the_list(self):
        client = self.login()
        session = UserSession.objects.get()

        response = client.post(END_URL, {"id": session.pk}, format="json")

        self.assertEqual(response.status_code, 400)
        session.refresh_from_db()
        self.assertIsNone(session.ended_at)

    def test_another_users_session_is_not_found(self):
        get_user_model().objects.create_user(
            username="sam", password="sam-Secret-42", is_staff=True
        )
        sam = self.login(username="sam", password="sam-Secret-42")
        client = self.login()
        sams = UserSession.objects.get(user__username="sam")

        response = client.post(END_URL, {"id": sams.pk}, format="json")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(sam.get(PROFILE_URL).status_code, 200)

    def test_logging_out_everywhere_else(self):
        phone = self.login(SAFARI_IPHONE)
        tablet = self.login(SAFARI_IPAD)
        client = self.login()

        response = client.post(END_OTHERS_URL)

        self.assertEqual(response.json(), {"ended": 2})
        self.assertEqual(phone.get(PROFILE_URL).status_code, 401)
        self.assertEqual(tablet.get(PROFILE_URL).status_code, 401)
        self.assertEqual(client.get(PROFILE_URL).status_code, 200)
        self.assertEqual(len(self.sessions(client)), 1)

    def test_the_endpoints_need_a_login(self):
        anonymous = APIClient()

        self.assertEqual(anonymous.get(SESSIONS_URL).status_code, 401)
        self.assertEqual(anonymous.post(END_OTHERS_URL).status_code, 401)

    def test_without_the_app_there_are_no_sessions(self):
        client = self.login()

        with patch.object(tracking, "installed", return_value=False):
            self.assertFalse(client.get(PROFILE_URL).json()["sessions"])
            self.assertEqual(client.get(SESSIONS_URL).status_code, 404)
            self.assertEqual(client.post(END_OTHERS_URL).status_code, 404)


@override_settings(CONTENT_STUDIO={"SESSIONS_NEW_DEVICE_EMAIL": True})
class NewLoginEmailTests(SessionsTestCase):
    def login_and_send(self, user_agent):
        with self.captureOnCommitCallbacks(execute=True):
            return self.login(user_agent)

    def test_the_first_session_sends_nothing(self):
        self.login_and_send(CHROME_MAC)

        self.assertEqual(mail.outbox, [])

    def test_a_known_browser_sends_nothing(self):
        self.login_and_send(CHROME_MAC)
        self.login_and_send(CHROME_MAC)

        self.assertEqual(mail.outbox, [])

    def test_a_new_browser_sends_the_email(self):
        self.login_and_send(CHROME_MAC)
        self.login_and_send(SAFARI_IPHONE)

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["alex@example.com"])
        self.assertIn("New login to", message.subject)
        self.assertIn("Safari on iOS", message.body)
        self.assertIn("127.0.0.1", message.body)
        self.assertIn("/profile/security", message.body)

    def test_a_browser_unused_for_30_days_is_new_again(self):
        self.login_and_send(SAFARI_IPHONE)
        UserSession.objects.update(
            last_active_at=timezone.now() - datetime.timedelta(days=31)
        )
        self.login_and_send(CHROME_MAC)
        mail.outbox.clear()
        UserSession.objects.filter(user_agent=SAFARI_IPHONE).update(
            last_active_at=timezone.now() - datetime.timedelta(days=31)
        )

        self.login_and_send(SAFARI_IPHONE)

        self.assertEqual(len(mail.outbox), 1)

    @override_settings(CONTENT_STUDIO={"SESSIONS_NEW_DEVICE_EMAIL": False})
    def test_off_by_default(self):
        self.login_and_send(CHROME_MAC)
        self.login_and_send(SAFARI_IPHONE)

        self.assertEqual(mail.outbox, [])

    def test_a_password_change_sends_nothing(self):
        client = self.login_and_send(CHROME_MAC)
        self.login_and_send(CHROME_MAC)

        with self.captureOnCommitCallbacks(execute=True):
            client.post(
                "/api/profile/password",
                {"current_password": "old-Secret-42", "new_password": "new-Secret-42"},
                format="json",
            )

        self.assertEqual(mail.outbox, [])


class PruningTests(SessionsTestCase):
    def make(self, sid, **values):
        defaults = {"expires_at": timezone.now() + datetime.timedelta(days=7)}
        return UserSession.objects.create(
            user=self.user, sid=sid, **{**defaults, **values}
        )

    def test_old_ended_and_expired_sessions_are_deleted(self):
        long_ago = timezone.now() - datetime.timedelta(days=31)
        self.make("live")
        self.make("ended-recently", ended_at=timezone.now())
        self.make("ended-long-ago", ended_at=long_ago)
        self.make("expired-long-ago", expires_at=long_ago)

        call_command("content_studio_prune_sessions", verbosity=0)

        self.assertEqual(
            set(UserSession.objects.values_list("sid", flat=True)),
            {"live", "ended-recently"},
        )


class ChecksAndBackupsTests(TestCase):
    def test_another_token_backend_is_reported(self):
        from content_studio.checks import sessions_warnings

        self.assertEqual(sessions_warnings(), [])

        with patch.object(tracking, "available", return_value=False):
            self.assertEqual(
                [check_id for check_id, _ in sessions_warnings()],
                ["content_studio.W048"],
            )

    def test_a_small_database_token_cache_is_reported(self):
        from content_studio.checks import token_cache_warnings

        def ids(caches_setting):
            with override_settings(CACHES=caches_setting):
                return [check_id for check_id, _ in token_cache_warnings()]

        database = "django.core.cache.backends.db.DatabaseCache"
        self.assertEqual(
            ids({"default": {"BACKEND": database, "LOCATION": "t"}}),
            ["content_studio.W050"],
        )
        self.assertEqual(
            ids(
                {
                    "default": {
                        "BACKEND": database,
                        "LOCATION": "t",
                        "OPTIONS": {"MAX_ENTRIES": 1000},
                    }
                }
            ),
            ["content_studio.W050"],
        )
        self.assertEqual(
            ids(
                {
                    "default": {
                        "BACKEND": database,
                        "LOCATION": "t",
                        "OPTIONS": {"MAX_ENTRIES": 100_000},
                    }
                }
            ),
            [],
        )
        self.assertEqual(
            ids(
                {
                    "default": {
                        "BACKEND": "django.core.cache.backends.redis.RedisCache",
                        "LOCATION": "redis://cache:6379/0",
                    }
                }
            ),
            [],
        )

    def test_backups_leave_the_sessions_out(self):
        from content_studio.contrib.backups.backup import get_excludes

        self.assertIn("content_studio_sessions", get_excludes())


class UserAgentTests(TestCase):
    def test_labels(self):
        self.assertEqual(describe_user_agent(CHROME_MAC), "Chrome on macOS")
        self.assertEqual(describe_user_agent(FIREFOX_WINDOWS), "Firefox on Windows")
        self.assertEqual(browser_and_system(SAFARI_IPHONE), ("Safari", "iOS"))
        self.assertEqual(browser_and_system(""), ("", ""))

    def test_device_kinds(self):
        self.assertEqual(device_kind(CHROME_MAC), "desktop")
        self.assertEqual(device_kind(SAFARI_IPHONE), "phone")
        self.assertEqual(device_kind(SAFARI_IPAD), "tablet")
        self.assertEqual(
            device_kind(
                "Mozilla/5.0 (Linux; Android 14; Pixel 8) Mobile Safari/537.36"
            ),
            "phone",
        )
        self.assertEqual(
            device_kind("Mozilla/5.0 (Linux; Android 14; SM-X710) Safari/537.36"),
            "tablet",
        )


SMALL_DATABASE_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "sessions_test_cache",
        "OPTIONS": {"MAX_ENTRIES": 300},
    }
}


@override_settings(CACHES=SMALL_DATABASE_CACHES)
class CulledCacheTests(SessionsTestCase):
    """
    Django culls a database cache past MAX_ENTRIES in key order: the
    revocations ("content_studio:jwt:revoked:*") go before thumbnail
    states ("content_studio:thumbnail:*").
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        call_command("createcachetable", verbosity=0)

    def test_an_ended_session_stays_ended_when_thumbnails_fill_the_cache(self):
        cache = caches["default"]
        cache.clear()
        phone = self.login(SAFARI_IPHONE)
        client = self.login()
        phone_session = UserSession.objects.get(user_agent=SAFARI_IPHONE)
        client.post(END_URL, {"id": phone_session.pk}, format="json")
        self.assertEqual(phone.get(PROFILE_URL).status_code, 401)

        for i in range(330):
            cache.set(f"content_studio:thumbnail:{i:04d}", True, 3600)

        self.assertEqual(phone.get(PROFILE_URL).status_code, 401)


DATABASE_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "sessions_test_cache",
    }
}


@override_settings(CACHES=DATABASE_CACHES)
class DatabaseCacheTouchTests(TestCase):
    """
    On a database cache, add() of a key that exists is an INSERT that
    fails on the primary key: touch() reads first.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # In the class's transaction: rolled back with it.
        call_command("createcachetable", verbosity=0)

    def setUp(self):
        caches["default"].clear()
        self.user = get_user_model().objects.create_user(
            username="alex", password="old-Secret-42", is_staff=True
        )
        self.session = UserSession.objects.create(
            user=self.user,
            sid="b" * 32,
            fingerprint="",
            expires_at=timezone.now() + datetime.timedelta(days=1),
            last_active_at=timezone.now() - datetime.timedelta(hours=1),
        )
        from django.test import RequestFactory

        self.request = RequestFactory().get("/")

    def inserts_into_the_cache(self, queries) -> list:
        return [
            query["sql"]
            for query in queries
            if "INSERT" in query["sql"].upper()
            and "sessions_test_cache" in query["sql"]
        ]

    def test_a_second_touch_in_the_interval_does_not_insert(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        tracking.touch(self.session.sid, self.request)
        self.session.refresh_from_db()
        touched = self.session.last_active_at
        self.assertGreater(touched, timezone.now() - datetime.timedelta(minutes=1))

        with CaptureQueriesContext(connection) as queries:
            tracking.touch(self.session.sid, self.request)

        self.assertEqual(self.inserts_into_the_cache(queries.captured_queries), [])
        self.session.refresh_from_db()
        self.assertEqual(self.session.last_active_at, touched)

    def test_the_interval_is_decided_by_add_when_the_read_misses(self):
        # Another request set the key between this one's get() and add().
        cache = caches["default"]
        key = tracking._touch_key(self.session.sid)
        cache.set(key, True, tracking.TOUCH_INTERVAL)
        before = self.session.last_active_at

        with patch.object(type(cache), "get", return_value=None):
            tracking.touch(self.session.sid, self.request)

        self.session.refresh_from_db()
        self.assertEqual(self.session.last_active_at, before)

    def test_pruning_reads_first(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with patch.object(tracking, "prune") as prune:
            tracking.maybe_prune()
            with CaptureQueriesContext(connection) as queries:
                tracking.maybe_prune()

        prune.assert_called_once()
        self.assertEqual(self.inserts_into_the_cache(queries.captured_queries), [])

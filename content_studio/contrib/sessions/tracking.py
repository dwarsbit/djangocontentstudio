"""
Keeping the session rows in step with the token backend. The JWT backend
calls these functions while the app is installed (see
content_studio.token_backends.jwt); each failure is logged, never raised,
so a broken write cannot break a login or a refresh.

- started(): a login, or a new session that replaces the request's own
  after a password or two-factor change.
- refresh_allowed() and refreshed(): a refresh of an ended session is
  refused; otherwise the row follows the new refresh token.
- session_ended(): every request's access token is refused once its
  session ended, whatever the cache still holds. Sessions from
  before the app was installed get their row on their first refresh.
- touch(): the last activity, written at most every TOUCH_INTERVAL.
- logged_out(): the user logged out in that browser.
- end(): logging out another session from the Security tab.
"""

import datetime
import logging

from django.apps import apps
from django.core.cache import caches
from django.db import router, transaction
from django.utils import timezone

from ...settings import cs_settings
from ...throttling import client_ip
from ...user_agents import browser_and_system

logger = logging.getLogger("content_studio.sessions")

SESSIONS_APP = "content_studio.contrib.sessions"

# The request attribute content_studio.login.finish_login() sets: how the
# user logged in.
LOGIN_METHOD_ATTR = "_content_studio_login_method"

# The last activity is written at most this often (seconds).
TOUCH_INTERVAL = 5 * 60
TOUCH_KEY_PREFIX = "content_studio:sessions:touched"

# Ended and expired rows are kept this long. A browser used in this time
# is not new for the new-login email.
KEEP_DAYS = 30

# Pruning runs at most once an hour, after a login.
PRUNE_CACHE_KEY = "content_studio:sessions:pruned"
PRUNE_INTERVAL = 3600


def installed() -> bool:
    return apps.is_installed(SESSIONS_APP)


def _model():
    from .models import UserSession

    return UserSession


def _client(request) -> tuple:
    django_request = getattr(request, "_request", request)
    user_agent = str(django_request.META.get("HTTP_USER_AGENT") or "")[:500]

    return client_ip(django_request), user_agent


def _as_datetime(timestamp) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(int(timestamp), tz=datetime.timezone.utc)


def _atomic():
    # A savepoint: a failed write must not break the transaction of the
    # request it is part of.
    return transaction.atomic(using=router.db_for_write(_model()))


def started(
    user,
    request,
    *,
    sid: str,
    auth_time: int,
    expires_at: int,
    fingerprint: str,
    two_factor: bool,
    replaces: str | None = None,
):
    """
    Record a new session. replaces is the sid of the request's own
    session when a password or two-factor change starts a new one for the
    same browser: the new row keeps its login time and method.
    """
    UserSession = _model()
    django_request = getattr(request, "_request", request)
    ip_address, user_agent = _client(request)

    try:
        with _atomic():
            previous = (
                UserSession.objects.filter(sid=replaces, user=user).first()
                if replaces
                else None
            )
            new_browser = previous is None and is_new_browser(user, user_agent)

            UserSession.objects.create(
                user=user,
                sid=sid,
                fingerprint=fingerprint,
                method=(
                    previous.method
                    if previous is not None
                    else str(getattr(django_request, LOGIN_METHOD_ATTR, "") or "")
                )[:100],
                two_factor=two_factor,
                ip_address=ip_address,
                user_agent=user_agent,
                created_at=(
                    previous.created_at
                    if previous is not None
                    else _as_datetime(auth_time)
                ),
                expires_at=_as_datetime(expires_at),
            )

            if previous is not None and previous.ended_at is None:
                previous.ended_at = timezone.now()
                previous.end_reason = UserSession.REPLACED
                previous.save(update_fields=["ended_at", "end_reason"])
    except Exception:
        logger.exception("Could not record a new session.")
        return

    if new_browser and cs_settings.SESSIONS_NEW_DEVICE_EMAIL:
        from .emails import notify_new_login

        notify_new_login(
            user, request, user_agent=user_agent, ip_address=ip_address, sid=sid
        )

    maybe_prune()


def is_new_browser(user, user_agent: str) -> bool:
    """
    Whether no session of the user used this browser on this system in
    the last KEEP_DAYS days. A user's first session is not new: there is
    nothing to compare it with. An unknown browser is never new.
    """
    UserSession = _model()
    browser, system = browser_and_system(user_agent)

    if not browser and not system:
        return False

    sessions = UserSession.objects.filter(user=user)

    if not sessions.exists():
        return False

    cutoff = timezone.now() - datetime.timedelta(days=KEEP_DAYS)
    recent = sessions.filter(last_active_at__gte=cutoff).values_list(
        "user_agent", flat=True
    )

    return all(browser_and_system(other) != (browser, system) for other in recent)


def refresh_allowed(sid: str | None) -> bool:
    """Whether the session may be renewed: it was not ended."""
    if not sid:
        return True

    try:
        return not (_model().objects.filter(sid=sid, ended_at__isnull=False).exists())
    except Exception:
        logger.exception("Could not read session %s.", sid)
        return True


def session_ended(sid: str | None) -> bool:
    """
    Whether the session's row says it ended (logged out, ended from the
    Security tab, replaced). The cache's record of a revocation can be
    culled, evicted or flushed; the row can't. One query on the unique
    sid. A session without a row (from before the app) has not ended.
    """
    if not sid:
        return False

    return _model().objects.filter(sid=sid, ended_at__isnull=False).exists()


def refreshed(
    user,
    request,
    *,
    sid: str,
    auth_time: int,
    expires_at: int,
    fingerprint: str,
    two_factor: bool,
):
    """The session got a new refresh token: when it expires, who uses it."""
    UserSession = _model()
    ip_address, user_agent = _client(request)
    now = timezone.now()

    try:
        with _atomic():
            UserSession.objects.update_or_create(
                sid=sid,
                defaults={
                    "fingerprint": fingerprint,
                    "two_factor": two_factor,
                    "ip_address": ip_address,
                    "user_agent": user_agent,
                    "last_active_at": now,
                    "expires_at": _as_datetime(expires_at),
                },
                # A session from before the app: its login is the token's.
                create_defaults={
                    "user": user,
                    "fingerprint": fingerprint,
                    "two_factor": two_factor,
                    "ip_address": ip_address,
                    "user_agent": user_agent,
                    "created_at": _as_datetime(auth_time),
                    "last_active_at": now,
                    "expires_at": _as_datetime(expires_at),
                },
            )
    except Exception:
        logger.exception("Could not record the refresh of session %s.", sid)

    _token_cache().set(_touch_key(sid), True, TOUCH_INTERVAL)


def _token_cache():
    return caches[cs_settings.TOKEN_CACHE]


def _touch_key(sid: str) -> str:
    return f"{TOUCH_KEY_PREFIX}:{sid}"


def touch(sid: str | None, request):
    """Record that the session is in use, at most every TOUCH_INTERVAL."""
    if not sid:
        return

    try:
        cache, key = _token_cache(), _touch_key(sid)

        # Read first: on a database cache, add() of a key that exists is
        # an INSERT that fails on the primary key (an error in the
        # database's log and a dead row), and within the interval the key
        # nearly always exists. add() still decides between two requests
        # that arrive at the same moment.
        if cache.get(key) or not cache.add(key, True, TOUCH_INTERVAL):
            return

        ip_address, _user_agent = _client(request)

        with _atomic():
            _model().objects.filter(sid=sid, ended_at__isnull=True).update(
                last_active_at=timezone.now(), ip_address=ip_address
            )
    except Exception:
        logger.exception("Could not record the activity of session %s.", sid)


def logged_out(sid: str | None):
    """The user logged out of the session in its own browser."""
    if not sid:
        return

    UserSession = _model()

    try:
        with _atomic():
            UserSession.objects.filter(sid=sid, ended_at__isnull=True).update(
                ended_at=timezone.now(), end_reason=UserSession.LOGGED_OUT
            )
    except Exception:
        logger.exception("Could not record the logout of session %s.", sid)


def live_sessions(user):
    """
    The user's sessions that can still be used, most recently active
    first: not ended, not expired, and with tokens from the current
    password (a password or two-factor change ended the others).
    """
    from ...token_backends.jwt import password_fingerprint_matches

    sessions = _model().objects.filter(
        user=user, ended_at__isnull=True, expires_at__gt=timezone.now()
    )

    return [
        session
        for session in sessions
        if password_fingerprint_matches(user, session.fingerprint)
    ]


def end(session, reason: str | None = None):
    """
    End a session: its row is marked and its tokens are revoked at once,
    so the browser is logged out on its next request.
    """
    from ...token_backends.jwt import revoke_session

    UserSession = _model()

    with _atomic():
        UserSession.objects.filter(pk=session.pk, ended_at__isnull=True).update(
            ended_at=timezone.now(), end_reason=reason or UserSession.ENDED
        )

    revoke_session(session.sid, int(session.created_at.timestamp()))


def prune(now=None) -> int:
    """
    Delete the sessions that ended or expired more than KEEP_DAYS days
    ago: how many.
    """
    from django.db.models import Q

    cutoff = (now or timezone.now()) - datetime.timedelta(days=KEEP_DAYS)
    deleted, _rows = (
        _model()
        .objects.filter(Q(ended_at__lt=cutoff) | Q(expires_at__lt=cutoff))
        .delete()
    )

    return deleted


def maybe_prune():
    """Prune, at most once every PRUNE_INTERVAL seconds."""
    from django.core.cache import cache

    try:
        # Read first, as in touch(): add() of a key that exists is a failed
        # INSERT on a database cache.
        if not cache.get(PRUNE_CACHE_KEY) and cache.add(
            PRUNE_CACHE_KEY, True, PRUNE_INTERVAL
        ):
            prune()
    except Exception:
        logger.warning("Could not prune the sessions.", exc_info=True)


def available() -> bool:
    """
    Whether the Security tab lists sessions: the app is installed and the
    token backend is Content Studio's own, whose tokens carry a session
    id (W048 otherwise).
    """
    if not installed():
        return False

    from ...token_backends.jwt import JsonWebTokenBackend

    backend = cs_settings.ADMIN_SITE.token_backend.active_backend

    return isinstance(backend, type) and issubclass(backend, JsonWebTokenBackend)


def serialize(session, current_sid: str | None) -> dict:
    """A session as the Security tab shows it."""
    from ...user_agents import browser_and_system, describe_user_agent, device_kind

    browser, system = browser_and_system(session.user_agent)

    return {
        "id": session.pk,
        "browser": browser,
        "system": system,
        "label": describe_user_agent(session.user_agent),
        "device": device_kind(session.user_agent),
        "ip_address": session.ip_address,
        "method": session.method,
        "two_factor": session.two_factor,
        "created_at": session.created_at.isoformat(),
        "last_active_at": session.last_active_at.isoformat(),
        "current": bool(current_sid) and session.sid == current_sid,
    }

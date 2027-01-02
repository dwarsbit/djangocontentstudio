"""
The new-login email (SESSIONS_NEW_DEVICE_EMAIL): sent when someone logs
in with a browser the account has not used in the last 30 days, with a
link to the Security tab of the profile. Sent by a Django task after the
login's transaction commits; a failure is logged and never breaks the
login.
"""

import logging

from django.db import transaction
from django.utils import formats, timezone, translation
from django.utils.translation import get_language

from ...settings import cs_settings

logger = logging.getLogger("content_studio.sessions")


def security_url(request) -> str:
    """The absolute URL of the Security tab."""
    from ...password_links import admin_root_url

    django_request = getattr(request, "_request", request)

    return admin_root_url(django_request) + "profile/security"


def notify_new_login(
    user,
    request,
    *,
    user_agent: str,
    ip_address: str | None,
    sid: str | None = None,
):
    """
    Email the user about a login from a new browser. With the session's
    sid, the task reads the address, browser and IP address from its row
    instead of carrying them.
    """
    from ...password_links import _display_name, get_email

    email = get_email(user)

    if not email:
        return

    try:
        url = security_url(request)
    except Exception:
        logger.exception("Could not build the Security tab's URL.")
        return

    values = {
        "time": timezone.now().isoformat(),
        "url": url,
        "language": get_language(),
    }

    if sid:
        values["sid"] = sid
    else:
        values.update(
            email=email,
            name=_display_name(user),
            user_agent=user_agent,
            ip_address=ip_address or "",
        )

    transaction.on_commit(lambda: send_new_login_mail_task.enqueue(**values))


def send_new_login_mail(
    email=None,
    name=None,
    user_agent="",
    ip_address="",
    time=None,
    url="",
    language=None,
    sid=None,
):
    from django.utils.dateparse import parse_datetime
    from django.utils.translation import gettext

    from ...password_links import _display_name, get_email
    from ...user_agents import describe_user_agent
    from ...emails import send_email
    from ..email_activity.kinds import NEW_LOGIN, email_kind

    if sid:
        from .models import UserSession

        session = UserSession.objects.select_related("user").filter(sid=sid).first()

        # Removed since it was enqueued: nothing to send.
        if session is None or not get_email(session.user):
            return

        email, name = get_email(session.user), _display_name(session.user)
        user_agent, ip_address = session.user_agent, session.ip_address

    with translation.override(language):
        site_title = str(getattr(cs_settings.ADMIN_SITE, "site_title", "") or "")
        moment = timezone.localtime(parse_datetime(time))
        context = {
            "name": name,
            "site_title": site_title,
            "browser": describe_user_agent(user_agent) or gettext("Unknown browser"),
            "ip_address": ip_address or gettext("Unknown"),
            "time": "%s (%s)"
            % (formats.date_format(moment, "DATETIME_FORMAT"), moment.tzname()),
            "url": url,
        }

        try:
            with email_kind(NEW_LOGIN):
                send_email(
                    subject=gettext("New login to %(site)s") % {"site": site_title},
                    to=[email],
                    template="content_studio/sessions/new_login",
                    context=context,
                    picture="new-login",
                )
        except Exception:
            logger.exception("Could not send the new-login email.")


def _new_login_task():
    from ...password_links import _as_task

    return _as_task(send_new_login_mail)


# Workers import tasks by module and function name, so the task keeps the
# name of the function it wraps.
send_new_login_mail_task = _new_login_task()

"""
Sessions: the devices an editor is logged in on, shown on the Security
tab of their profile, where they log out one session or every other
one. Optional: add ``content_studio.contrib.sessions`` to INSTALLED_APPS.

The token backend keeps one UserSession row per login (its ``sid``):
written at login, kept up to date on refresh and while the session is
used, and ended at logout. Ending a session revokes its tokens at once,
and a refresh of an ended session is refused even if the token cache
was cleared.
"""

"""
Markers for tests that depend on how the test database was made.

On PostgreSQL (TEST_POSTGRES_HOST) the test database is made without
migrations (tests/settings.py), so nothing is recorded in
django_migrations and migrate finds the tables already there.
"""

import pytest
from django.conf import settings

MIGRATED = settings.DATABASES["default"].get("TEST", {}).get("MIGRATE", True)

needs_migrations = pytest.mark.skipif(
    not MIGRATED, reason="The test database is made without migrations."
)

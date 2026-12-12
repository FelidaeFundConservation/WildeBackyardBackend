# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
"""PostGIS-backed test settings.

Mirrors ``config/settings/test.py``, but runs the suite against a real PostgreSQL
+ PostGIS server instead of in-memory SpatiaLite.

Why this module exists: the default suite cannot see either of the two things the
Django 5.2 / Python 3.12 upgrade most affects.

1. ``config/settings/test.py`` uses ``django.contrib.gis.db.backends.spatialite``.
   Production (``config/settings/wildebackyard_api.py``) uses PostGIS, so every
   spatial code path is validated against a different engine than the one it ships on.
2. ``pytest.ini`` sets ``--no-migrations``, so the suite builds the schema
   straight from the models and never applies a single migration. That is exactly
   the layer where the previous ``django-simple-history`` bump failed
   (``UNIQUE constraint failed: users_historicaluser.email``).

Intended consumer is CI, where a throwaway server is supplied by a GitHub Actions
service container:

    services:
      postgres:
        image: postgis/postgis:14-3.4

so connection details come from the environment, with container-friendly defaults.
Nothing here touches Cloud SQL, and no production database name is assumed: Django
creates and drops its own ``test_<NAME>`` database per run.
"""

from .base import *  # noqa

DEBUG = True

# Same override as config/settings/test.py, and for the same reason: tests never
# run collectstatic, but WhiteNoise's CompressedManifestStaticFilesStorage requires
# a staticfiles manifest, which makes every {% static %} reference in the admin
# templates raise ValueError("Missing staticfiles manifest entry ...").
STORAGES = {
    **STORAGES,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Real PostgreSQL + PostGIS (see module docstring).
#
# No TEST.TEMPLATE is set: Django's PostGIS backend creates the test database and
# enables the postgis extension on it itself. The template_postgis convention used
# by config/settings/local.py does not exist in the service container.
DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": env.str("DB_NAME", "wildebackyard"),
        "USER": env.str("DB_USER", "postgres"),
        "PASSWORD": env.str("DB_PASSWORD", "postgres"),
        "HOST": env.str("DB_HOST", "localhost"),
        "PORT": env.int("DB_PORT", 5432),
    }
}

# Skip email verification for tests
ACCOUNT_EMAIL_VERIFICATION = "none"

# Email backend for testing
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Disable Azure Storage for tests
AZURE_STORAGE_ACCOUNT_NAME = "test-account"
AZURE_STORAGE_CONTAINER_NAME = "test-container"

# GCS bucket name for tests (tests use mocks, so this won't access real GCS)
GCS_BUCKET_NAME = "test-wildepod-backyard"

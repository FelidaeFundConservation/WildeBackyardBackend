# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
"""Test-specific settings that use SQLite and don't require external services"""

from .base import *  # noqa

DEBUG = True

# Tests never run collectstatic, but the inherited
# CompressedManifestStaticFilesStorage requires a staticfiles manifest, which makes
# every {% static %} reference in the admin templates raise
# ValueError("Missing staticfiles manifest entry ...").
# NOTE: on Django >= 5.0, STORAGES and STATICFILES_STORAGE are mutually exclusive
# (setting both raises ImproperlyConfigured), so this must override
# STATICFILES_STORAGE by name while base.py still sets the legacy setting.
# Phase 2 of the Python 3.14 migration converts base.py to STORAGES.
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

# Use pysqlite3 for better spatialite support in tests
import sys
sys.modules['sqlite3'] = __import__('pysqlite3')

# Use SQLite with Spatialite extension for testing GeoDjango
DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.spatialite",
        "NAME": ":memory:",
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

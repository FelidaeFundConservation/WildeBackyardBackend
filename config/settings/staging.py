# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
from .base import *  # noqa
from config.secret_manager import get_django_secret_key, get_secret_for_settings  # noqa: E402

# SECURITY
# ------------------------------------------------------------------------------
# Resolved from the DJANGO_SECRET_KEY environment variable, or from the
# `django_settings` secret's DJANGO_SECRET_KEY pair when that variable is absent.
# No default is passed: base.py's public "test-secret-key-change-in-production"
# would sign sessions with a value anyone can read in this repository.
SECRET_KEY = get_django_secret_key()


# HOSTS CONFIG
# ------------------------------------------------------------------------------
# Staging allows all hosts by default to support temporary deployments and versioned URLs
# This is appropriate for staging as it's behind App Engine security and not user-facing
# Always allow all hosts for staging to prevent "disallowed host" errors with versioned URLs
ALLOWED_HOSTS = ["*"]

# App Engine joins version, service, and project with "-dot-" in version URLs,
# so trust the exact URL for this version rather than using a hostname wildcard.
CSRF_TRUSTED_ORIGINS = [
    "https://wildebackyard-api-staging-dot-wildepod-339517.wl.r.appspot.com",
]
if os.getenv("GAE_VERSION"):
    CSRF_TRUSTED_ORIGINS.append(
        f"https://{os.environ['GAE_VERSION']}-dot-wildebackyard-api-staging-dot-"
        "wildepod-339517.wl.r.appspot.com"
    )


# DEBUG MODE
# ------------------------------------------------------------------------------
DEBUG = env.bool("DJANGO_DEBUG", default=True)

# https://docs.djangoproject.com/en/dev/ref/settings/#wsgi-application
WSGI_APPLICATION = "config.wsgi.staging.application"


# DATABASES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#databases
# Use the deployed App Engine environment's database identifiers and Secret
# Manager credential. Local development can still use a URL or DB_* variables.
STAGING_DATABASE_URL = env.str("CLOUD_SQL_DATABASE_URL_STAGING", default="")
USE_CLOUD_SQL = env.bool("USE_CLOUD_SQL", default=False) or bool(os.getenv("GAE_APPLICATION") or os.getenv("GAE_ENV"))

if USE_CLOUD_SQL and not STAGING_DATABASE_URL:
    DB_CONNECTION_NAME = env.str("CLOUD_SQL_CONNECTION_NAME")
    STAGING_DB_PASSWORD = get_secret_for_settings(
        env.str("STAGING_DB_PASSWORD_SECRET_ID"),
        env.str("STAGING_DB_PASSWORD_SECRET_VERSION", default="latest") or "latest",
    )
    DATABASES = {
        "default": {
            "ENGINE": "django.contrib.gis.db.backends.postgis",
            "NAME": env.str("CLOUD_SQL_DATABASE_NAME_STAGING"),
            "USER": env.str("CLOUD_SQL_DATABASE_USER_STAGING"),
            "PASSWORD": STAGING_DB_PASSWORD,
            "HOST": f"/cloudsql/{DB_CONNECTION_NAME}",
            "PORT": 5432,
        }
    }
elif STAGING_DATABASE_URL:
    DATABASES = {"default": env.db("CLOUD_SQL_DATABASE_URL_STAGING")}

    if USE_CLOUD_SQL:
        DB_CONNECTION_NAME = env.str("CLOUD_SQL_CONNECTION_NAME")
        DATABASES["default"]["HOST"] = f"/cloudsql/{DB_CONNECTION_NAME}"
        if "OPTIONS" in DATABASES["default"]:
            DATABASES["default"]["OPTIONS"].pop("host", None)
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.contrib.gis.db.backends.postgis",
            "NAME": env.str("DB_NAME_STAGING", "wildepod_staging"),
            "HOST": env.str("DB_HOST", "localhost"),
            "USER": env.str("DB_USER", "wildepod_staging_user"),
            "PASSWORD": env.str("DB_PASSWORD", ""),
            "PORT": env.int("DB_PORT", 5432),
        }
    }


# MEDIA
# ------------------------------------------------------------------------------
# Media files are uploaded directly to GCS via google.cloud.storage client
# See siteapps/socialmedia/views.py for GCS upload implementation


# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
# https://docs.djangoproject.com/en/dev/ref/settings/#email-timeout
EMAIL_TIMEOUT = 5


# LOGGING
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#logging
# See https://docs.djangoproject.com/en/dev/topics/logging for
# more details on how to customize your logging configuration.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"verbose": {"format": "%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s"}},
    "handlers": {
        "console": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        }
    },
    "root": {"level": "INFO", "handlers": ["console"]},
}


# CUSTOM VARIABLES
# ------------------------------------------------------------------------------

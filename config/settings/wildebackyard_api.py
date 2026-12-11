# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
"""Django settings for wildebackyard-api environment"""

import os
from pathlib import Path

import environ

# Initialize environ first, before importing base
env = environ.Env(DEBUG=(bool, False))

# Override to prevent Azure Key Vault lookup in base.py
# Set a dummy file path to trigger env file read path instead of Azure

ROOT_DIR = Path(__file__).resolve(strict=True).parent.parent.parent
env_file = ROOT_DIR / ".env.gcp_dummy"

# NOTE: this module used to call
#   os.environ.setdefault("DJANGO_SECRET_KEY", "temp-change-me-in-secret-manager")
# which meant a deployment with no DJANGO_SECRET_KEY silently signed sessions,
# password-reset tokens and CSRF tokens with a constant that is public in this
# repository. That made forged session cookies possible against production. The
# fallback is gone; SECRET_KEY is resolved below and a deploy that cannot resolve
# a real key now fails loudly.

# Import Google Cloud Logging
import google.cloud.logging as gcp_logging

from .base import *  # noqa
from config.secret_manager import get_django_secret_key, get_secret_for_settings  # noqa: E402

# HOSTS CONFIG
# ------------------------------------------------------------------------------
# Allow all hosts for App Engine deployments including versioned deployments
# This is safe as App Engine provides its own security layer via IAP and service authentication
# Pattern: {version}-dot-{service}-dot-{project}.{region}.r.appspot.com
# Always allow all hosts for staging to prevent "disallowed host" errors with versioned URLs
ALLOWED_HOSTS = ["*"]

# DEBUG MODE
# ------------------------------------------------------------------------------
DEBUG = True

# SECURITY
# ------------------------------------------------------------------------------
# Resolved at startup from the DJANGO_SECRET_KEY environment variable, or from
# the `django_settings` secret's DJANGO_SECRET_KEY pair when that variable is
# absent. No default is passed on purpose: see the note near the top of this file.
SECRET_KEY = get_django_secret_key()

# https://docs.djangoproject.com/en/dev/ref/settings/#wsgi-application
WSGI_APPLICATION = "config.wsgi.wildebackyard_api.application"

# DATABASES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#databases
if env.bool("USE_CLOUD_SQL", default=False):
    DATABASES = {
        "default": {
            "ENGINE": "django.contrib.gis.db.backends.postgis",
            "NAME": env.str("DB_NAME"),
            "USER": env.str("DB_USER"),
            "PASSWORD": get_secret_for_settings(env.str("DB_PASSWORD_SECRET_ID")),
        }
    }
else:
    DATABASES = {"default": env.db("WILDEBACKYARD_API_DATABASE_URL")}
    DATABASES["default"]["ENGINE"] = "django.contrib.gis.db.backends.postgis"

# Cloud SQL connection configuration
DB_CONNECTION_NAME = env.str("CLOUD_SQL_CONNECTION_NAME", default="wildepod-339517:us-west2:wildepoddb")

# Enable Cloud SQL connection when in production (GAE_APPLICATION or GAE_ENV for flex)
# Always use Cloud SQL socket for this settings file since it's for GCP deployment
if env.bool("USE_CLOUD_SQL", default=False) or os.getenv("GAE_APPLICATION", None) or os.getenv("GAE_ENV", None) or os.getenv("PYTHON_ENV") == "production":
    DATABASES["default"]["HOST"] = f"/cloudsql/{DB_CONNECTION_NAME}"
    # Remove any host setting from OPTIONS to avoid conflicts with HOST
    # (django-environ may have parsed it from DATABASE_URL query string)
    if "OPTIONS" in DATABASES["default"] and "host" in DATABASES["default"]["OPTIONS"]:
        del DATABASES["default"]["OPTIONS"]["host"]

CSRF_TRUSTED_ORIGINS = ["https://wildebackyard-api-dot-wildepod-339517.wl.r.appspot.com"]
if os.getenv("GAE_VERSION"):
    CSRF_TRUSTED_ORIGINS.append(
        f"https://{os.environ['GAE_VERSION']}-dot-wildebackyard-api-dot-"
        "wildepod-339517.wl.r.appspot.com"
    )

# CACHES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#caches
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "",
    }
}

# SECURITY
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-ssl-redirect
SECURE_SSL_REDIRECT = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-secure
SESSION_COOKIE_SECURE = False

# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-secure
CSRF_COOKIE_SECURE = False

# STORAGES
# ------------------------------------------------------------------------------
# django-storages GCS backend settings
# https://django-storages.readthedocs.io/en/latest/backends/gcloud.html
GS_BUCKET_NAME = "wildepod-339517-wildebackyard-api-media"
GS_DEFAULT_ACL = "publicRead"
GS_FILE_OVERWRITE = False
GS_LOCATION = "media"

# STORAGES replaces DEFAULT_FILE_STORAGE and STATICFILES_STORAGE, both removed in
# Django 5.1. base.py already points "staticfiles" at WhiteNoise's manifest
# storage, so only "default" needs overriding here.
#
# NOTE: the previous value, "siteapps.my_utils.storages.MediaStorage", referenced a
# module that does not exist anywhere in this repository - a dangling setting that
# Django 5.0 would only have failed on if something ever resolved
# default_storage. Media is uploaded to GCS directly by the views
# (see siteapps/socialmedia/views.py), not through Django's storage API, so the
# built-in filesystem storage is the correct default.
STORAGES = {
    **STORAGES,
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
}

# ADMIN
# ------------------------------------------------------------------------------
ADMIN_URL = "admin/"

# EMAIL
# ------------------------------------------------------------------------------
# Mail is sent over Mailgun SMTP. EMAIL_HOST / EMAIL_PORT / EMAIL_HOST_USER come
# from base.py; the password is resolved at runtime from Secret Manager by
# config.email_backend.SecretBackedSMTPBackend, so it can be rotated without
# deploying a new version (see config/secret_manager.py).

# ALLAUTH
# ------------------------------------------------------------------------------
ACCOUNT_EMAIL_VERIFICATION = "mandatory"

# LOGGING
# ------------------------------------------------------------------------------
# Configure Google Cloud Logging with structlog
import logging

import structlog

# Initialize Google Cloud Logging client
gcp_logging_client = gcp_logging.Client()
gcp_logging_client.setup_logging(log_level=logging.INFO)

# Configure structlog to work with Google Cloud Logging
# This ensures extra dict parameters are properly captured as structured JSON
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_logger_name,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        # Use JSONRenderer to ensure structured output
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

# Django's LOGGING configuration
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {"format": "%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s"},
        "json": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processor": structlog.processors.JSONRenderer(),
        },
    },
    "handlers": {
        "console": {
            "level": "INFO",
            "class": "logging.StreamHandler",
            "formatter": "json",
        },
    },
    "root": {"level": "INFO", "handlers": ["console"]},
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

# MIDDLEWARE
# ------------------------------------------------------------------------------
# Add Google Cloud Logging RequestMiddleware to track requests
MIDDLEWARE = MIDDLEWARE + [
    "google.cloud.logging_v2.handlers.middleware.request.RequestMiddleware",
]

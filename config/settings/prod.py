# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
from .base import *  # noqa
from config.secret_manager import get_django_secret_key  # noqa: E402

# SECURITY
# ------------------------------------------------------------------------------
# Resolved from the DJANGO_SECRET_KEY environment variable, or from the
# `django_settings` secret's DJANGO_SECRET_KEY pair when that variable is absent.
# No default is passed: base.py's public "test-secret-key-change-in-production"
# would sign sessions with a value anyone can read in this repository.
SECRET_KEY = get_django_secret_key()


# HOSTS CONFIG
# ------------------------------------------------------------------------------
# NOTE: SECURITY WARNING: App Engine's security features ensure that it is safe to
# have ALLOWED_HOSTS = ['*'] when the app is deployed. If you deploy a Django
# app not on App Engine, make sure to set an appropriate host here.
ALLOWED_HOSTS = [
    "127.0.0.1",
    "localhost",
    os.environ["WEBSITE_HOSTNAME"] if "WEBSITE_HOSTNAME" in os.environ else SECRETS.get("HOST-NAME"),
]

# DEBUG MODE
# ------------------------------------------------------------------------------
DEBUG = False

# https://docs.djangoproject.com/en/dev/ref/settings/#wsgi-application
WSGI_APPLICATION = "config.wsgi.prod.application"


# DATABASES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#databases
# Use PostgreSQL for GCP Cloud SQL deployment
DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": env.str("DB_NAME_PROD", "wildepod_prod"),
        "HOST": env.str("DB_HOST", SECRETS.get("DB-HOST", "localhost")),
        "USER": env.str("DB_USER", SECRETS.get("DB-USER", "wildepod_prod_user")),
        "PASSWORD": env.str("DB_PASSWORD", SECRETS.get("DB-PASSWORD", "")),
        "PORT": env.int("DB_PORT", 5432),
    }
}


# MEDIA
# ------------------------------------------------------------------------------
# Media files are uploaded directly to GCS via google.cloud.storage client
# See siteapps/socialmedia/views.py for GCS upload implementation


# EMAIL
# ------------------------------------------------------------------------------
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

REST_FRAMEWORK = {
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 10,
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
}

# CUSTOM VARIABLES
# ------------------------------------------------------------------------------

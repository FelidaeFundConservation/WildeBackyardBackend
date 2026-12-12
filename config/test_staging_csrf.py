import importlib
import os
import sys
from unittest import TestCase
from unittest.mock import patch

from django.http import HttpResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.test import RequestFactory, override_settings


class StagingCsrfOriginTests(TestCase):
    def test_versioned_app_engine_origin_is_trusted_but_unrelated_origin_is_not(self):
        from django.conf import settings

        if not settings.configured:
            settings.configure(DEFAULT_CHARSET="utf-8", CSRF_TRUSTED_ORIGINS=[])

        staging_settings = self._load_staging_settings()
        trusted_origins = staging_settings.CSRF_TRUSTED_ORIGINS

        self.assertIn(
            "https://f72fd83-1211b-dot-wildebackyard-api-staging-dot-"
            "wildepod-339517.wl.r.appspot.com",
            trusted_origins,
        )

        with override_settings(CSRF_TRUSTED_ORIGINS=trusted_origins):
            middleware = CsrfViewMiddleware(lambda request: HttpResponse())
            versioned_request = RequestFactory().post(
                "/",
                HTTP_ORIGIN=(
                    "https://f72fd83-1211b-dot-wildebackyard-api-staging-dot-"
                    "wildepod-339517.wl.r.appspot.com"
                ),
            )
            unrelated_request = RequestFactory().post(
                "/",
                HTTP_ORIGIN="https://unrelated.example.com",
            )
            previous_version_request = RequestFactory().post(
                "/",
                HTTP_ORIGIN=(
                    "https://previous-version-dot-wildebackyard-api-staging-dot-"
                    "wildepod-339517.wl.r.appspot.com"
                ),
            )

            self.assertTrue(middleware._origin_verified(versioned_request))
            self.assertFalse(middleware._origin_verified(unrelated_request))
            self.assertFalse(middleware._origin_verified(previous_version_request))

    @staticmethod
    def _load_staging_settings():
        with patch.dict(
            os.environ,
            {
                "DJANGO_SECRET_KEY": "test-staging-key",
                "CLOUD_SQL_DATABASE_URL_STAGING": "postgres://test:test@localhost/test",
                "GAE_APPLICATION": "",
                "GAE_ENV": "",
                "GAE_VERSION": "f72fd83-1211b",
            },
            clear=False,
        ):
            settings_module = sys.modules.get("config.settings.staging")
            if settings_module is None:
                return importlib.import_module("config.settings.staging")
            return importlib.reload(settings_module)

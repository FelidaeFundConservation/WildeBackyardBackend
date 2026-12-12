import importlib
import os
import sys
from unittest import TestCase
from unittest.mock import patch


class ProductionDeploymentTests(TestCase):
    def test_explicit_cloud_sql_uses_required_secret_without_gae_markers(self):
        environment = {
            "DJANGO_SECRET_KEY": "test-key",
            "USE_CLOUD_SQL": "true",
            "CLOUD_SQL_CONNECTION_NAME": "test-project:region:instance",
            "DB_NAME": "production-db",
            "DB_USER": "production-user",
            "DB_PASSWORD_SECRET_ID": "db-secret",
            "GAE_VERSION": "test-version",
        }
        with patch.dict(os.environ, environment, clear=True):
            with patch("config.secret_manager.get_secret_for_settings", return_value="password") as read:
                with patch("google.cloud.logging.Client"):
                    module = sys.modules.get("config.settings.wildebackyard_api")
                    production = importlib.reload(module) if module else importlib.import_module(
                        "config.settings.wildebackyard_api"
                    )

        read.assert_called_once_with("db-secret")
        self.assertEqual(production.DATABASES["default"]["HOST"], "/cloudsql/test-project:region:instance")
        self.assertEqual(production.DATABASES["default"]["NAME"], "production-db")
        self.assertEqual(production.DATABASES["default"]["PASSWORD"], "password")
        self.assertIn(
            "https://test-version-dot-wildebackyard-api-dot-wildepod-339517.wl.r.appspot.com",
            production.CSRF_TRUSTED_ORIGINS,
        )

    def test_cloud_sql_secret_failure_stops_settings_loading(self):
        environment = {
            "DJANGO_SECRET_KEY": "test-key",
            "USE_CLOUD_SQL": "true",
            "DB_NAME": "production-db",
            "DB_USER": "production-user",
            "DB_PASSWORD_SECRET_ID": "db-secret",
        }
        with patch.dict(os.environ, environment, clear=True):
            with patch("config.secret_manager.get_secret_for_settings", side_effect=PermissionError("denied")):
                with self.assertRaises(PermissionError):
                    module = sys.modules.get("config.settings.wildebackyard_api")
                    if module:
                        importlib.reload(module)
                    else:
                        importlib.import_module("config.settings.wildebackyard_api")

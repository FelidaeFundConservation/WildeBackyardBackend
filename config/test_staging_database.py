import importlib
import os
import sys
from unittest import TestCase
from unittest.mock import patch


class StagingDatabaseTests(TestCase):
    def test_explicit_cloud_sql_works_without_gae_environment_variables(self):
        environment = {
            "DJANGO_SECRET_KEY": "test-key",
            "DJANGO_DEBUG": "false",
            "USE_CLOUD_SQL": "true",
            "CLOUD_SQL_CONNECTION_NAME": "test-project:region:instance",
            "CLOUD_SQL_DATABASE_NAME_STAGING": "staging-db",
            "CLOUD_SQL_DATABASE_USER_STAGING": "staging-user",
            "STAGING_DB_PASSWORD_SECRET_ID": "staging-secret",
        }
        with patch.dict(os.environ, environment, clear=True):
            with patch("config.secret_manager.get_secret_for_settings", return_value="password") as read_secret:
                staging = self._load_staging()

        read_secret.assert_called_once_with("staging-secret", "latest")
        self.assertEqual(staging.DATABASES["default"]["HOST"], "/cloudsql/test-project:region:instance")
        self.assertEqual(staging.DATABASES["default"]["NAME"], "staging-db")
        self.assertEqual(staging.DATABASES["default"]["USER"], "staging-user")
        self.assertEqual(staging.DATABASES["default"]["PASSWORD"], "password")
        self.assertFalse(staging.DEBUG)

    def test_local_staging_without_cloud_sql_keeps_local_database(self):
        with patch.dict(os.environ, {"DJANGO_SECRET_KEY": "test-key"}, clear=True):
            with patch("config.secret_manager.get_secret_for_settings") as read_secret:
                staging = self._load_staging()

        read_secret.assert_not_called()
        self.assertEqual(staging.DATABASES["default"]["HOST"], "localhost")

    @staticmethod
    def _load_staging():
        module = sys.modules.get("config.settings.staging")
        return importlib.reload(module) if module else importlib.import_module("config.settings.staging")

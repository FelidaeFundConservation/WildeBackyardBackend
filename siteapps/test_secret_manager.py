# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
"""Tests for runtime Secret Manager resolution and the Mailgun SMTP backend.

These are unit tests: the Secret Manager client is always mocked, so they need no
credentials and make no network calls.
"""

import importlib
import os
import sys
from unittest.mock import MagicMock, patch

from django.core.exceptions import ImproperlyConfigured
from django.core.mail import get_connection
from django.test import TestCase, override_settings

from config.email_backend import SecretBackedSMTPBackend
from config.secret_manager import (
    _parse_kv,
    clear_cache,
    get_django_secret_key,
    get_mailgun_smtp_password,
    get_secret,
    get_secret_field,
    get_secret_for_settings,
)

# Every test resolves the project from settings, not from the ambient
# environment, so results do not depend on where the suite runs.
NO_PROJECT_ENV = {"GOOGLE_CLOUD_PROJECT": ""}

SETTINGS = override_settings(
    GCP_PROJECT_ID="test-project",
    SECRET_MANAGER_ENABLED=True,
    SECRET_CACHE_TTL=300,
    MAILGUN_SMTP_SECRET_ID="mailgun_smtp_password",
    EMAIL_HOST_PASSWORD="env-fallback-password",
)


def fake_client(payload=b"secret-value"):
    """Return a MagicMock standing in for SecretManagerServiceClient."""
    client = MagicMock()
    client.access_secret_version.return_value.payload.data = payload
    return client


@SETTINGS
class GetSecretTests(TestCase):
    """get_secret() reads Secret Manager, caches, and degrades safely."""

    def setUp(self):
        clear_cache()

    def test_returns_fallback_when_disabled(self):
        with override_settings(SECRET_MANAGER_ENABLED=False):
            self.assertEqual(get_secret("some-secret", fallback="fallback-value"), "fallback-value")

    def test_disabled_does_not_call_the_client(self):
        with override_settings(SECRET_MANAGER_ENABLED=False):
            with patch("config.secret_manager._get_client") as mock_client:
                get_secret("some-secret", fallback="fallback-value")

        mock_client.assert_not_called()

    def test_returns_fallback_when_no_project_can_be_determined(self):
        with patch.dict("os.environ", NO_PROJECT_ENV):
            with override_settings(GCP_PROJECT_ID="", CLOUD_SQL_CONNECTION_NAME=""):
                with patch("config.secret_manager._get_client") as mock_client:
                    result = get_secret("some-secret", fallback="fallback-value")

        self.assertEqual(result, "fallback-value")
        mock_client.assert_not_called()

    def test_project_falls_back_to_cloud_sql_connection_name(self):
        with patch.dict("os.environ", NO_PROJECT_ENV):
            with override_settings(
                GCP_PROJECT_ID="",
                CLOUD_SQL_CONNECTION_NAME="wildepod-339517:us-west2:wildepoddb",
            ):
                client = fake_client()
                with patch("config.secret_manager._get_client", return_value=client):
                    get_secret("some-secret", fallback="fallback-value")

        requested = client.access_secret_version.call_args.kwargs["request"]["name"]
        self.assertEqual(
            requested, "projects/wildepod-339517/secrets/some-secret/versions/latest"
        )

    def test_returns_secret_value_and_requests_latest_version(self):
        client = fake_client(b"the-real-password")
        with patch("config.secret_manager._get_client", return_value=client):
            result = get_secret("some-secret", fallback="fallback-value")

        self.assertEqual(result, "the-real-password")
        self.assertEqual(
            client.access_secret_version.call_args.kwargs["request"]["name"],
            "projects/test-project/secrets/some-secret/versions/latest",
        )

    def test_value_is_cached_within_ttl(self):
        client = fake_client()
        clock = MagicMock(return_value=1000.0)

        with patch("config.secret_manager._get_client", return_value=client):
            with patch("config.secret_manager.time.monotonic", clock):
                get_secret("some-secret", fallback=None, ttl=300)
                clock.return_value = 1200.0  # still inside the 300s window
                get_secret("some-secret", fallback=None, ttl=300)

        self.assertEqual(client.access_secret_version.call_count, 1)

    def test_value_is_refetched_after_ttl(self):
        client = fake_client()
        clock = MagicMock(return_value=1000.0)

        with patch("config.secret_manager._get_client", return_value=client):
            with patch("config.secret_manager.time.monotonic", clock):
                get_secret("some-secret", fallback=None, ttl=300)
                clock.return_value = 1000.0 + 301  # past the window
                get_secret("some-secret", fallback=None, ttl=300)

        self.assertEqual(client.access_secret_version.call_count, 2)

    def test_force_bypasses_the_cache(self):
        client = fake_client()
        with patch("config.secret_manager._get_client", return_value=client):
            get_secret("some-secret", fallback=None)
            get_secret("some-secret", fallback=None, force=True)

        self.assertEqual(client.access_secret_version.call_count, 2)

    def test_client_failure_returns_fallback_and_does_not_raise(self):
        client = MagicMock()
        client.access_secret_version.side_effect = RuntimeError("permission denied")

        with patch("config.secret_manager._get_client", return_value=client):
            with self.assertLogs("config.secret_manager", level="WARNING"):
                result = get_secret("some-secret", fallback="fallback-value")

        self.assertEqual(result, "fallback-value")

    def test_failure_is_not_cached(self):
        """A transient failure must be retried, not remembered for the whole TTL."""
        client = MagicMock()
        client.access_secret_version.side_effect = RuntimeError("transient")

        with patch("config.secret_manager._get_client", return_value=client):
            with self.assertLogs("config.secret_manager", level="WARNING"):
                get_secret("some-secret", fallback="fallback-value")
                get_secret("some-secret", fallback="fallback-value")

        self.assertEqual(client.access_secret_version.call_count, 2)

    def test_missing_client_library_returns_fallback(self):
        """The SDK is imported lazily, so a missing library must not break callers."""
        with patch(
            "config.secret_manager._get_client",
            side_effect=ImportError("No module named 'google.cloud.secretmanager'"),
        ):
            with self.assertLogs("config.secret_manager", level="WARNING"):
                result = get_secret("some-secret", fallback="fallback-value")

        self.assertEqual(result, "fallback-value")


@SETTINGS
class GetMailgunSmtpPasswordTests(TestCase):
    """get_mailgun_smtp_password() prefers Secret Manager over the env var."""

    def setUp(self):
        clear_cache()

    def test_prefers_secret_manager_value(self):
        client = fake_client(b"rotated-password")
        with patch("config.secret_manager._get_client", return_value=client):
            self.assertEqual(get_mailgun_smtp_password(), "rotated-password")

    def test_falls_back_to_environment_password(self):
        with override_settings(SECRET_MANAGER_ENABLED=False):
            self.assertEqual(get_mailgun_smtp_password(), "env-fallback-password")

    def test_falls_back_to_environment_password_on_error(self):
        client = MagicMock()
        client.access_secret_version.side_effect = RuntimeError("unavailable")

        with patch("config.secret_manager._get_client", return_value=client):
            with self.assertLogs("config.secret_manager", level="WARNING"):
                self.assertEqual(get_mailgun_smtp_password(), "env-fallback-password")

    def test_uses_configured_secret_id(self):
        client = fake_client(b"from-configured-secret")
        with override_settings(MAILGUN_SMTP_SECRET_ID="custom_smtp_secret"):
            with patch("config.secret_manager._get_client", return_value=client):
                get_mailgun_smtp_password()

        requested = client.access_secret_version.call_args.kwargs["request"]["name"]
        self.assertEqual(
            requested, "projects/test-project/secrets/custom_smtp_secret/versions/latest"
        )


class SecretBackedSMTPBackendTests(TestCase):
    """The backend swaps in the resolved password at construction time."""

    def test_backend_subclasses_djangos_smtp_backend(self):
        from django.core.mail.backends.smtp import EmailBackend as SMTPEmailBackend

        self.assertTrue(issubclass(SecretBackedSMTPBackend, SMTPEmailBackend))

    def test_password_comes_from_the_resolver(self):
        with patch(
            "config.email_backend.get_mailgun_smtp_password", return_value="resolved-password"
        ):
            backend = SecretBackedSMTPBackend()

        self.assertEqual(backend.password, "resolved-password")

    def test_environment_password_is_kept_when_resolution_yields_nothing(self):
        """Secret Manager being unavailable must preserve today's behaviour."""
        with override_settings(EMAIL_HOST_PASSWORD="env-fallback-password"):
            with patch("config.email_backend.get_mailgun_smtp_password", return_value=""):
                backend = SecretBackedSMTPBackend()

        self.assertEqual(backend.password, "env-fallback-password")

    def test_django_get_connection_uses_the_resolved_password(self):
        """Exercises Django's real wiring, not just the class in isolation."""
        with override_settings(EMAIL_BACKEND="config.email_backend.SecretBackedSMTPBackend"):
            with patch(
                "config.email_backend.get_mailgun_smtp_password",
                return_value="rotated-password",
            ):
                connection = get_connection()

        self.assertEqual(connection.password, "rotated-password")


class ParseKvTests(TestCase):
    """_parse_kv tolerates the shapes these settings blobs are authored in."""

    def test_basic_pairs(self):
        self.assertEqual(_parse_kv("A=1\nB=2"), {"A": "1", "B": "2"})

    def test_ignores_blank_lines_and_comments(self):
        self.assertEqual(_parse_kv("# comment\n\nA=1\n   \n#B=2"), {"A": "1"})

    def test_strips_export_prefix_and_surrounding_quotes(self):
        self.assertEqual(_parse_kv("export A=\"one\"\nB='two'"), {"A": "one", "B": "two"})

    def test_value_may_contain_equals(self):
        self.assertEqual(
            _parse_kv("PROD_DATABASE_URL=postgres://u:p@h/db?opt=1"),
            {"PROD_DATABASE_URL": "postgres://u:p@h/db?opt=1"},
        )

    def test_handles_crlf_line_endings(self):
        self.assertEqual(_parse_kv("A=1\r\nB=2\r\n"), {"A": "1", "B": "2"})

    def test_last_duplicate_key_wins(self):
        self.assertEqual(_parse_kv("A=1\nA=2"), {"A": "2"})

    def test_preserves_spaces_inside_a_value(self):
        self.assertEqual(_parse_kv("A=one two three"), {"A": "one two three"})

    def test_hash_inside_quotes_is_kept(self):
        # A generated Django key can contain '#', which would otherwise be read
        # as the start of a comment and silently truncate the key.
        self.assertEqual(_parse_kv('K="a#b"'), {"K": "a#b"})


@SETTINGS
class GetSecretFieldTests(TestCase):
    """get_secret_field() reads one key out of a KEY=VALUE secret payload."""

    def setUp(self):
        clear_cache()

    def test_returns_the_named_field(self):
        client = fake_client(b"DJANGO_SECRET_KEY=abc123\nOTHER=x\n")
        with patch("config.secret_manager._get_client", return_value=client):
            self.assertEqual(
                get_secret_field("django_settings", "DJANGO_SECRET_KEY"), "abc123"
            )

    def test_missing_field_returns_fallback(self):
        client = fake_client(b"OTHER=x\n")
        with patch("config.secret_manager._get_client", return_value=client):
            self.assertEqual(
                get_secret_field("django_settings", "NOPE", fallback="fb"), "fb"
            )

    def test_unreadable_secret_returns_fallback(self):
        client = MagicMock()
        client.access_secret_version.side_effect = RuntimeError("denied")
        with patch("config.secret_manager._get_client", return_value=client):
            with self.assertLogs("config.secret_manager", level="WARNING"):
                self.assertEqual(
                    get_secret_field("django_settings", "DJANGO_SECRET_KEY", fallback="fb"),
                    "fb",
                )

    def test_payload_is_cached_across_field_reads(self):
        client = fake_client(b"A=1\nB=2\n")
        with patch("config.secret_manager._get_client", return_value=client):
            get_secret_field("django_settings", "A")
            get_secret_field("django_settings", "B")

        self.assertEqual(client.access_secret_version.call_count, 1)


class GetDjangoSecretKeyTests(TestCase):
    """get_django_secret_key() is the settings-time resolver.

    It reads os.environ only (never django.conf.settings), so these tests patch
    the environment rather than using override_settings.
    """

    ENV = {
        "DJANGO_SECRET_KEY": "",
        "GOOGLE_CLOUD_PROJECT": "test-project",
        "GCP_PROJECT_ID": "",
        "CLOUD_SQL_CONNECTION_NAME": "",
        "SECRET_MANAGER_ENABLED": "true",
        "DJANGO_SETTINGS_SECRET_ID": "",
        "DJANGO_SETTINGS_SECRET_FIELD": "",
    }

    def test_environment_variable_wins_without_touching_secret_manager(self):
        with patch.dict(os.environ, {**self.ENV, "DJANGO_SECRET_KEY": "from-env"}, clear=False):
            with patch("config.secret_manager._get_client") as client:
                self.assertEqual(get_django_secret_key(), "from-env")

        client.assert_not_called()

    def test_reads_the_field_from_the_settings_secret(self):
        client = fake_client(b"DJANGO_SECRET_KEY=from-secret\nOTHER=x\n")
        with patch.dict(os.environ, self.ENV, clear=False):
            with patch("config.secret_manager._get_client", return_value=client):
                self.assertEqual(get_django_secret_key(), "from-secret")

        requested = client.access_secret_version.call_args.kwargs["request"]["name"]
        self.assertEqual(
            requested, "projects/test-project/secrets/django_settings/versions/latest"
        )

    def test_project_falls_back_to_cloud_sql_connection_name(self):
        # Production and staging App Engine versions set CLOUD_SQL_CONNECTION_NAME
        # but not GOOGLE_CLOUD_PROJECT, so this fallback is load-bearing.
        env = {
            **self.ENV,
            "GOOGLE_CLOUD_PROJECT": "",
            "CLOUD_SQL_CONNECTION_NAME": "wildepod-339517:us-west2:wildepoddb",
        }
        client = fake_client(b"DJANGO_SECRET_KEY=from-secret")
        with patch.dict(os.environ, env, clear=False):
            with patch("config.secret_manager._get_client", return_value=client):
                self.assertEqual(get_django_secret_key(), "from-secret")

        requested = client.access_secret_version.call_args.kwargs["request"]["name"]
        self.assertEqual(
            requested,
            "projects/wildepod-339517/secrets/django_settings/versions/latest",
        )

    def test_secret_id_and_field_are_configurable(self):
        env = {
            **self.ENV,
            "DJANGO_SETTINGS_SECRET_ID": "other_secret",
            "DJANGO_SETTINGS_SECRET_FIELD": "MY_KEY",
        }
        client = fake_client(b"MY_KEY=custom-value")
        with patch.dict(os.environ, env, clear=False):
            with patch("config.secret_manager._get_client", return_value=client):
                self.assertEqual(get_django_secret_key(), "custom-value")

    def test_raises_when_nothing_can_be_resolved(self):
        env = {**self.ENV, "SECRET_MANAGER_ENABLED": "false"}
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaises(ImproperlyConfigured):
                get_django_secret_key()

    def test_default_is_returned_when_nothing_can_be_resolved(self):
        env = {**self.ENV, "SECRET_MANAGER_ENABLED": "false"}
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(get_django_secret_key(default="dev-default"), "dev-default")

    def test_raises_when_secret_manager_is_unavailable(self):
        client = MagicMock()
        client.access_secret_version.side_effect = RuntimeError("permission denied")
        with patch.dict(os.environ, self.ENV, clear=False):
            with patch("config.secret_manager._get_client", return_value=client):
                with self.assertLogs("config.secret_manager", level="WARNING"):
                    with self.assertRaises(ImproperlyConfigured):
                        get_django_secret_key()

    def test_raises_when_the_field_is_absent_from_the_blob(self):
        client = fake_client(b"SOME_OTHER_KEY=x\n")
        with patch.dict(os.environ, self.ENV, clear=False):
            with patch("config.secret_manager._get_client", return_value=client):
                with self.assertRaises(ImproperlyConfigured):
                    get_django_secret_key()

    def test_does_not_use_the_public_placeholder(self):
        """The whole point: a missing key must never resolve to a known constant."""
        env = {**self.ENV, "GOOGLE_CLOUD_PROJECT": "", "SECRET_MANAGER_ENABLED": "false"}
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaises(ImproperlyConfigured):
                get_django_secret_key(default=None)


class GetSecretForSettingsTests(TestCase):
    """Required settings-time secrets fail loudly when they cannot be resolved."""

    def test_reads_the_configured_secret_version(self):
        client = fake_client(b"database-password")
        with patch.dict(
            os.environ,
            {
                "GOOGLE_CLOUD_PROJECT": "test-project",
                "GCP_PROJECT_ID": "",
                "CLOUD_SQL_CONNECTION_NAME": "",
            },
            clear=False,
        ):
            with patch("config.secret_manager._get_client", return_value=client):
                result = get_secret_for_settings("staging_db_password", "4")

        self.assertEqual(result, "database-password")
        self.assertEqual(
            client.access_secret_version.call_args.kwargs["request"]["name"],
            "projects/test-project/secrets/staging_db_password/versions/4",
        )

    def test_raises_when_no_project_is_configured(self):
        with patch.dict(
            os.environ,
            {
                "GOOGLE_CLOUD_PROJECT": "",
                "GCP_PROJECT_ID": "",
                "CLOUD_SQL_CONNECTION_NAME": "",
            },
            clear=False,
        ):
            with patch("config.secret_manager._get_client") as client:
                with self.assertRaises(ImproperlyConfigured):
                    get_secret_for_settings("staging_db_password")

        client.assert_not_called()

    def test_does_not_hide_secret_manager_errors(self):
        client = MagicMock()
        client.access_secret_version.side_effect = RuntimeError("permission denied")
        with patch.dict(
            os.environ,
            {"GOOGLE_CLOUD_PROJECT": "test-project"},
            clear=False,
        ):
            with patch("config.secret_manager._get_client", return_value=client):
                with self.assertRaisesRegex(RuntimeError, "permission denied"):
                    get_secret_for_settings("staging_db_password")

    def test_raises_when_secret_payload_is_empty(self):
        client = fake_client(b"")
        with patch.dict(
            os.environ,
            {"GOOGLE_CLOUD_PROJECT": "test-project"},
            clear=False,
        ):
            with patch("config.secret_manager._get_client", return_value=client):
                with self.assertRaises(ImproperlyConfigured):
                    get_secret_for_settings("staging_db_password")


class StagingDatabaseSettingsTests(TestCase):
    """The App Engine staging settings use the live Cloud SQL and secret config."""

    def test_reads_database_password_from_secret_manager(self):
        with patch.dict(
            os.environ,
            {
                "GAE_APPLICATION": "test-project",
                "PYTHON_ENV": "staging",
                "DJANGO_SECRET_KEY": "test-django-key",
                "CLOUD_SQL_DATABASE_URL_STAGING": "",
                "CLOUD_SQL_CONNECTION_NAME": "test-project:us-west2:test-db",
                "CLOUD_SQL_DATABASE_NAME_STAGING": "wildebackyard_api_staging",
                "CLOUD_SQL_DATABASE_USER_STAGING": "staging-user",
                "STAGING_DB_PASSWORD_SECRET_ID": "staging_db_password",
                "STAGING_DB_PASSWORD_SECRET_VERSION": "4",
            },
            clear=False,
        ):
            with patch(
                "config.secret_manager.get_secret_for_settings",
                return_value="database-password",
            ) as get_password:
                staging_settings = sys.modules.get("config.settings.staging")
                if staging_settings is None:
                    staging_settings = importlib.import_module("config.settings.staging")
                else:
                    staging_settings = importlib.reload(staging_settings)

        get_password.assert_called_once_with("staging_db_password", "4")
        self.assertEqual(
            staging_settings.DATABASES["default"],
            {
                "ENGINE": "django.contrib.gis.db.backends.postgis",
                "NAME": "wildebackyard_api_staging",
                "USER": "staging-user",
                "PASSWORD": "database-password",
                "HOST": "/cloudsql/test-project:us-west2:test-db",
                "PORT": 5432,
            },
        )

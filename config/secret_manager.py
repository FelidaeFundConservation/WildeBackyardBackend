# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
"""Read credentials from Google Secret Manager at runtime.

Why this exists
---------------
App Engine captures a version's ``env_variables`` at deploy time, so a credential
supplied that way cannot be changed without deploying a new version. That is a
poor fit for rotating a mail password, where the operator wants to rotate in
Secret Manager and have the running service pick it up.

Reading the secret at runtime removes that coupling: rotate the secret, and the
next send uses the new value.

Cost and latency
----------------
Secret Manager bills per access, and a network round trip on every email would be
wasteful, so resolved values are cached in-process for ``SECRET_CACHE_TTL``
seconds (default 300). Each gunicorn worker caches independently, so a rotation
converges per worker within that window rather than instantly; pass ``force=True``
to bypass the cache.

Failures are deliberately *not* cached, so a transient error is retried on the
next call rather than being remembered for the whole TTL.

Failure policy
--------------
This module never raises into the request path. If Secret Manager is disabled,
unreachable, misconfigured, or the client library is not installed, the caller's
``fallback`` is returned instead and the failure is logged. That keeps local
development and CI working (neither has credentials) and means a Secret Manager
outage degrades the credential to the environment variable rather than breaking
the service.
"""

import logging
import os
import threading
import time

from django.conf import settings

logger = logging.getLogger(__name__)

# Guards _CACHE; keyed by (project, secret_id, version) -> (value, expires_at).
_LOCK = threading.Lock()
_CACHE = {}

# Guards the lazily created SDK client.
_client_instance = None
_client_lock = threading.Lock()


def _get_client():
    """Return a cached Secret Manager client, creating it on first use.

    Imported lazily so that neither the SDK nor any credentials are needed to
    import this module -- settings modules and most management commands never
    touch Secret Manager at all.
    """
    global _client_instance

    if _client_instance is None:
        with _client_lock:
            if _client_instance is None:
                from google.cloud import secretmanager

                _client_instance = secretmanager.SecretManagerServiceClient()
    return _client_instance


def _project_id():
    """Resolve the GCP project id, or return None when it cannot be determined."""
    project = os.environ.get("GOOGLE_CLOUD_PROJECT") or getattr(settings, "GCP_PROJECT_ID", "")
    if project:
        return project

    # App Engine and Cloud SQL both express the project as the first segment of
    # the connection name (project:region:instance).
    connection_name = getattr(settings, "CLOUD_SQL_CONNECTION_NAME", "") or ""
    if ":" in connection_name:
        return connection_name.split(":", 1)[0]

    return None


def _env_project_id():
    """Resolve the GCP project id from the environment only.

    Used by the settings-time path, which must not touch ``django.conf.settings``
    (see :func:`get_django_secret_key`). Mirrors :func:`_project_id`, including the
    Cloud SQL fallback, because the deployed App Engine versions set
    ``CLOUD_SQL_CONNECTION_NAME`` but not always ``GOOGLE_CLOUD_PROJECT``.
    """
    project = os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("GCP_PROJECT_ID")
    if project:
        return project

    connection_name = os.environ.get("CLOUD_SQL_CONNECTION_NAME", "")
    if ":" in connection_name:
        return connection_name.split(":", 1)[0]

    return None


def _parse_kv(payload):
    """Parse an env-style ``KEY=VALUE`` blob into a dict.

    Some secrets hold a whole settings blob rather than a single value (the
    ``django_settings`` secret is one). This tolerates the shapes such blobs are
    actually authored in: a leading ``export``, surrounding single or double
    quotes, ``#`` comments, blank lines, CRLF line endings, and values that
    themselves contain ``=``. A repeated key keeps the last value, matching shell
    semantics.
    """
    values = {}

    for raw_line in payload.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue

        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()

        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]

        if key:
            values[key] = value

    return values


def _read_secret(project, secret_id, version="latest"):
    """Fetch a secret payload. Returns None on any failure; never raises.

    Deliberately broad exception handling: a missing secret, a missing permission,
    absent credentials and a network failure must all be reported to the caller as
    "unavailable" rather than propagating into whatever needed the value.
    """
    name = f"projects/{project}/secrets/{secret_id}/versions/{version}"

    try:
        response = _get_client().access_secret_version(request={"name": name})
        return response.payload.data.decode("utf-8")
    except Exception:
        logger.warning("Could not read secret %s, using fallback", secret_id, exc_info=True)
        return None


def clear_cache():
    """Drop every cached value.

    Intended for tests and for forcing an immediate re-read; normal rotation is
    handled by the TTL.
    """
    with _LOCK:
        _CACHE.clear()


def get_secret(secret_id, version="latest", ttl=None, fallback=None, force=False):
    """Return the payload of ``secret_id``, or ``fallback`` if unavailable.

    ``ttl`` overrides ``settings.SECRET_CACHE_TTL`` for this call. ``force``
    bypasses a cached value and re-reads from Secret Manager.
    """
    if not getattr(settings, "SECRET_MANAGER_ENABLED", True):
        return fallback

    project = _project_id()
    if not project:
        logger.warning(
            "Secret Manager unavailable for %s: no GCP project id determined, using fallback",
            secret_id,
        )
        return fallback

    if ttl is None:
        ttl = getattr(settings, "SECRET_CACHE_TTL", 300)

    cache_key = (project, secret_id, version)

    if not force:
        with _LOCK:
            cached = _CACHE.get(cache_key)
            if cached is not None and time.monotonic() < cached[1]:
                return cached[0]

    value = _read_secret(project, secret_id, version)
    if value is None:
        return fallback

    with _LOCK:
        _CACHE[cache_key] = (value, time.monotonic() + ttl)

    return value


def get_mailgun_smtp_password(force=False):
    """Return the Mailgun SMTP password, read from Secret Manager at runtime.

    Falls back to ``settings.EMAIL_HOST_PASSWORD`` (the ``MAILGUN_SMTP_PASSWORD``
    environment variable) whenever Secret Manager is disabled or unavailable.
    """
    fallback = getattr(settings, "EMAIL_HOST_PASSWORD", "") or ""
    secret_id = getattr(settings, "MAILGUN_SMTP_SECRET_ID", "mailgun_smtp_password")

    value = get_secret(secret_id, fallback=fallback, force=force)

    return value if value else fallback


def get_secret_field(secret_id, field, version="latest", fallback=None, force=False):
    """Return one key from an env-style ``KEY=VALUE`` secret payload.

    Used for secrets that hold a whole settings blob rather than a single value -
    ``django_settings`` is one, and it is where the real ``DJANGO_SECRET_KEY``
    lives. The whole payload is cached, so reading several keys from the same
    secret costs one Secret Manager access per TTL.
    """
    payload = get_secret(secret_id, version=version, fallback=None, force=force)
    if not payload:
        return fallback

    return _parse_kv(payload).get(field, fallback)


def get_secret_for_settings(secret_id, version="latest"):
    """Read a required secret without consulting Django settings.

    Settings modules call this during import, before ``django.conf.settings`` is
    ready. Unlike the runtime secret helpers, a missing project or secret is fatal:
    callers must not start with an empty database credential.
    """
    from django.core.exceptions import ImproperlyConfigured

    project = _env_project_id()
    if not project:
        raise ImproperlyConfigured(
            f"Cannot read required Secret Manager secret {secret_id!r}: "
            "no GCP project id is configured."
        )

    name = f"projects/{project}/secrets/{secret_id}/versions/{version}"
    response = _get_client().access_secret_version(request={"name": name})
    value = response.payload.data.decode("utf-8")
    if not value:
        raise ImproperlyConfigured(
            f"Required Secret Manager secret {secret_id!r} version {version!r} is empty."
        )
    return value


def get_django_secret_key(default=None):
    """Resolve Django's ``SECRET_KEY``: environment first, then Secret Manager.

    The key is stored in the ``django_settings`` secret as a ``KEY=VALUE`` pair, so
    a deployment never needs the value in an environment variable (App Engine
    version env vars are readable by anyone holding ``appengine.versions.get``).

    Import-safe by design: this runs *while* a settings module is being executed,
    so it reads configuration from ``os.environ`` only and never touches
    ``django.conf.settings`` - doing the latter from inside a settings module would
    re-enter settings loading.

    ``default`` is returned when nothing can be resolved. Settings modules for
    deployed environments deliberately pass no default, so a misconfigured deploy
    fails loudly instead of silently running with a key that is public in the
    repository - which is exactly how production ended up signing sessions with a
    known constant.
    """
    from django.core.exceptions import ImproperlyConfigured

    env_value = os.environ.get("DJANGO_SECRET_KEY")
    if env_value:
        return env_value

    enabled = os.environ.get("SECRET_MANAGER_ENABLED", "true").strip().lower()
    if enabled in ("1", "true", "yes", "on"):
        # `or` rather than a dict default: an empty environment variable is a
        # common result of a misconfigured deploy and should fall back, not
        # override the default with "".
        secret_id = os.environ.get("DJANGO_SETTINGS_SECRET_ID") or "django_settings"
        field = os.environ.get("DJANGO_SETTINGS_SECRET_FIELD") or "DJANGO_SECRET_KEY"
        project = _env_project_id()

        if project:
            payload = _read_secret(project, secret_id)
            if payload:
                value = _parse_kv(payload).get(field)
                if value:
                    return value

    if default is not None:
        return default

    secret_id = os.environ.get("DJANGO_SETTINGS_SECRET_ID") or "django_settings"
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is not set and could not be read from Secret Manager "
        f"(project={_env_project_id()!r}, secret={secret_id!r}, field='DJANGO_SECRET_KEY'). "
        "Set DJANGO_SECRET_KEY, or grant roles/secretmanager.secretAccessor to the "
        "runtime service account and set GOOGLE_CLOUD_PROJECT (or CLOUD_SQL_CONNECTION_NAME)."
    )

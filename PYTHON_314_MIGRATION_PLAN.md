# Python 3.14 Migration Plan

**Status:** In progress — Phase 0 complete, Phase 1 partially complete
**Owner:** backend team
**Last updated:** 2026-11-21
**Branch:** `chore/python-3.14-port`

---

## 1. Purpose

Move Wilde Backyard Backend from Python 3.10 to Python 3.14, upgrading the
dependency stack to 3.14-compatible versions while minimising regression risk.

This is **not** purely an interpreter bump. Django 5.0.2 (pinned today) supports
only Python 3.10-3.12, so Python 3.14 *requires* a Django upgrade. The Django
upgrade is the larger and riskier half of the work.

---

## 2. Locked decisions

| # | Decision | Choice |
|---|----------|--------|
| 1 | Sequence | Do not race the in-flight repo pull. Sync first, then migrate. |
| 2 | Django target | **5.2 LTS** (not 6.0) |
| 3 | Dead dependencies | Remove deps with zero code references |
| 4 | Database driver | **Stay on `psycopg2`** this pass. See §8 (deferred) |
| 5 | CI test gate | Fix CI so the test step **fails the build** (currently it cannot) |
| 6 | Baseline test state | Was unknown - now **measured**, see §3 |

**Rationale for Django 5.2 LTS over 6.0:** 5.2 supports Python 3.10-3.14
(3.14 support added in 5.2.8), so it does not force a simultaneous drop of
Python 3.10/3.11 from `requires-python`. Django 6.0 supports only 3.12-3.14 and
adds another round of deprecation fixes.

---

## 3. Measured baseline (the regression reference)

This is the authoritative "before" state. Any migration change must be compared
against it.

**Environment:** `python:3.10-slim` (matches the vendored `Dockerfile` and CI),
plus the CI's GIS system packages (`gdal-bin libgdal-dev libpq-dev
libsqlite3-mod-spatialite libspatialite-dev`), installing `requirements.txt`,
with `DJANGO_SETTINGS_MODULE=config.settings.test` (Spatialite, in-memory).

```
15 failed, 156 passed, 1 skipped, 95 warnings   (172 tests, ~13s)
PYTEST_EXIT=1
```

**The long-standing claim that the suite is "58 passing / 71 failing" is
incorrect.** The real failure rate is ~8.7%, not ~55%.

### The 15 failures decompose into two root causes

| Count | Root cause | Nature |
|-------|-----------|--------|
| 9 | `ValueError: Missing staticfiles manifest entry for 'admin/css/base.css'` | **Environmental.** `ManifestStaticFilesStorage` needs `collectstatic` to have run. All 9 are `users/test_admin.py`. |
| 3 | `TypeError: MediaPost() got unexpected keyword arguments: 'true_location_*' / 'private_location_*'` | **Stale tests** referencing model fields removed by later migrations. |
| 2 | `test_spatial.py::ManagementCommandTestCase` failures | **Stale tests** referencing removed fields. |
| 1 | `FieldError: Cannot resolve keyword 'public_location_spatial'` | **Stale test** referencing a removed field. |

**Implication:** no baseline failure is caused by the Python version. 9 are a
harness artifact (fixable by running `collectstatic` or using a non-manifest
storage in the test settings); 6 are stale tests that must be repaired before
the suite can serve as a trustworthy migration gate.

### Phase 2 reconnaissance (measured, container-only - repo untouched)

Before starting Phase 2, the target Django stack was installed into a throwaway
container to size the work. Two runs:

**Run A - Django/DRF/allauth only:** `Django 5.2.19`, `DRF 3.18.3`,
`allauth 65.19.7` -> result collapsed to **141 failed, 31 passed**. However
**137 of the 141 were one single systemic error**:

```
django.db.utils.IntegrityError: UNIQUE constraint failed: users_historicaluser.email
```

`django-simple-history` 3.5.0 is incompatible with Django 5.2 - it applies a
UNIQUE constraint to the generated historical model. Also, `pip` reported that
`mssql-django 1.4.2 requires django<5.1`, i.e. **`mssql-django` would have
hard-blocked the Django 5.2 upgrade.** Its removal (Phase 1) was a prerequisite,
not just cleanup.

**Run B - coordinated upgrade:** adding `django-simple-history 3.13.0`,
`django-model-utils 5.0.0` and `whitenoise >= 6.8` to Run A gave:

```
6 failed, 165 passed, 1 skipped        <-- BETTER than the 15-failure baseline
```

The remaining 6 failures are **exactly the pre-existing stale tests** from §3
(same 3 + 2 + 1 root causes) - none is new, and none is caused by the upgrade.
The 9 environmental staticfiles failures also disappeared.

**Conclusion:** the Django upgrade is materially *lower* risk than the original
estimate assumed, and it is net-improving on the test suite. Phases 2-3 should
be budgeted accordingly.

### Notable baseline warnings

- `RemovedInDjango51Warning: The STATICFILES_STORAGE setting is deprecated. Use STORAGES instead.`
- `RemovedInDjango60Warning` (allauth openid `URLField` default scheme)
- `google.api_core`: `FutureWarning: You are using a non-supported Python version (3.10.22)`
- `defusedxml.cElementTree is deprecated` (from `python3-openid`)

## 4. Verified dependency matrix

Wheel availability for CPython 3.14, read from `uv.lock`.

### Compiled packages with **no** Python 3.14 wheel (must be upgraded)

| Package | Pinned | Target | Notes |
|---------|--------|--------|-------|
| `psycopg2-binary` | 2.9.9 | **>= 2.9.13** | 2.9.13 advertises 3.13/3.14/3.15. Required by GeoDjango's PostGIS backend. |
| `Pillow` | 10.2.0 | **>= 11.3** | Used by 4 files (image handling). |
| `pydantic-core` (via `pydantic`) | 2.23.4 / 2.9.2 | **pydantic >= 2.12** | Rust core; no 3.14 wheel at this version. |

### Verified OK on 3.14 (pure-Python, `abi3`, or cp314 wheels present)

`argon2-cffi` + `argon2-cffi-bindings`, `cffi` 2.0.0, `cryptography` 46.0.3,
`google-crc32c`, `grpcio` 1.78.0, `protobuf`, `PyYAML`, `sqlparse`, `asgiref`,
`PyJWT`, `msal`, `pycparser`, `charset-normalizer`, `urllib3`, `rpds-py`,
`referencing`, `jsonschema`, and the `azure-*` / `google-cloud-*` pure-Python set.

### Django-ecosystem packages that must move for Django 5.2 LTS

Purely to satisfy Django 5.2 / Python 3.14 (not wheel availability):

`Django` 5.0.2 -> **5.2.x (>= 5.2.8)**, `djangorestframework` 3.14.0 -> **3.16+**,
`django-allauth` 0.61.1 -> **65.x**, `dj-rest-auth` (match allauth),
`drf-spectacular`, `django-simple-history`, `django-model-utils`,
`django-storages`, `whitenoise`, `requests` 2.27.1 -> **>= 2.32.3**
(brings urllib3 v2), `gunicorn` 20.1.0 -> **>= 23**.

### Removed (zero code references)

`s2cell`, `mssql-django`, `pyodbc`, `geopy` (plus transitive `geographiclib`).
Removing `pyodbc` + `mssql-django` eliminated the worst 3.14 blocker - a C++
extension needing `unixODBC` and ODBC Driver 17 for code that does not exist.
This was confirmed empirically: `import pyodbc` fails on this developer machine
with `Library not loaded: libodbc.2.dylib`.

---

## 5. Confirmed code changes required

### Django 5.1 removals (these will break on Django 5.2)

| File | Setting | Action |
|------|---------|--------|
| `config/settings/base.py:77` | `USE_L10N = True` | Remove (removed in Django 5.0) |
| `config/settings/base.py:228` | `STATICFILES_STORAGE` | Move into `STORAGES` (removed in Django 5.1) |
| `config/settings/wildebackyard_api.py:96` | `DEFAULT_FILE_STORAGE` | Move into `STORAGES` (removed in Django 5.1) |
| `config/settings/wildebackyard_api.py:100` | `STATICFILES_STORAGE` | Move into `STORAGES` (removed in Django 5.1) |

### django-allauth 65.x removals

| File | Setting | Action |
|------|---------|--------|
| `config/settings/base.py:240` | `ACCOUNT_AUTHENTICATION_METHOD` | -> `ACCOUNT_LOGIN_METHODS` |
| `config/settings/base.py:241` | `ACCOUNT_EMAIL_REQUIRED` | -> `ACCOUNT_SIGNUP_FIELDS` |
| `config/settings/base.py:245` | `ACCOUNT_USERNAME_REQUIRED` | -> `ACCOUNT_SIGNUP_FIELDS` |

### Python 3.14 / stdlib audit: LOW risk

Searched for every module removed in 3.13/3.14 (`distutils`, `imp`, `cgi`,
`cgitb`, `imghdr`, `sndhdr`, `pipes`, `crypt`, `nntplib`, `telnetlib`, `uu`,
`xdrlib`, `chunk`, `audioop`, `sunau`, `aifc`, `mailcap`, `ossaudiodev`,
`asynchat`, `asyncore`, `smtpd`, `lib2to3`, `locale`) - **zero hits**.
Also zero hits for `datetime.utcnow`, `pkg_resources`, `pkgutil.find_loader`,
`importlib.machinery`, `asyncio.get_event_loop`.

**PEP 649 (deferred annotations)** is the one behavioural watch item. Exposure is
low (minimal `typing` usage; no `from __future__ import annotations`; no
`get_type_hints`). Mitigate by ensuring `pydantic >= 2.12` and exercising all DRF
serializers and Pydantic schemas under 3.14.

## 6. Phases and status

### Phase 0 - Sync and baseline - COMPLETE

- [x] Resolve repo state (a history rewrite had left local diverged 221/223
      commits; resolved by the fresh reclone; a new worktree was re-established
      on `chore/python-3.14-port` from `origin/main`)
- [x] Confirm tree matches `origin/main`
- [x] Measure the baseline (see §3)
- [x] Add the missing `structlog` to `pyproject.toml`

> **Live bug fixed:** `structlog` was imported by real code
> (`siteapps/socialmedia/views.py:10`) and by the production settings module, but
> was absent from `pyproject.toml`. Any `uv sync` / `uv pip install -e .`
> environment therefore could not import the socialmedia app. Docker and CI were
> unaffected because they install `requirements.txt`, which did contain it.

### Phase 1 - Remove dead weight - COMPLETE

- [x] Remove `s2cell`, `mssql-django`, `pyodbc`, `geopy` from both dependency
      files
- [x] Re-lock: 92 -> 88 packages, removing exactly those five (incl.
      `geographiclib`) and adding only `structlog`
- [x] Validate: test result unchanged (`15 failed, 156 passed, 1 skipped`), and
      the real `structlog` consumer now imports (`socialmedia.views OK`)
- [ ] Split `requirements-dev.txt`: drop the `gdal==3.8.4` pin and the
      Jupyter/`djlint` bulk (deferred - see §9)

### Phase 2 - Modernise Django on Python 3.12 - RECONNAISSANCE DONE

Keep Python at 3.12 while doing this so the interpreter change and the framework
change are never in the same commit.

Reconnaissance (§3) reduced this from the highest-risk phase to a low-risk one.
The verified working version set is:

| Package | From | To (verified in probe) |
|---------|------|------------------------|
| `Django` | 5.0.2 | 5.2.19 |
| `djangorestframework` | 3.14.0 | 3.18.3 |
| `django-allauth` | 0.61.1 | 65.19.7 |
| `django-simple-history` | 3.5.0 | 3.13.0 |
| `django-model-utils` | 4.4.0 | 5.0.0 |
| `whitenoise` | 6.7.0 | >= 6.8 |

**Must be upgraded together.** `django-simple-history` alone was responsible for
137 test failures when bumped in isolation; the coordinated set produced only the
6 pre-existing stale-test failures.

- [x] Measure the upgrade's impact in a throwaway container
- [ ] Django 5.0.2 -> 5.2.x (>= 5.2.8)
- [ ] `django-simple-history` -> >= 3.13 **in the same change** (required)
- [ ] `django-model-utils` -> 5.0, `whitenoise` -> >= 6.8
- [ ] DRF -> 3.16+ (`dj-rest-auth` must match the allauth version)
- [ ] Apply the `USE_L10N` / `STORAGES` changes from §5
- [ ] `django-allauth` -> 65.x + the settings renames from §5 (warnings today,
      removals later - do it now while it is cheap)
- [ ] Re-run the suite; expect the 6 stale-test failures to remain until §9 item 7
      is addressed, and nothing else

### Phase 3 - Flip the interpreter to 3.14 - NOT STARTED

- [ ] `requires-python` -> `>=3.12`
- [ ] `Dockerfile`: `python:3.10-slim` -> `python:3.14-slim` (pin by digest);
      update apt GIS packages for the new Debian base
- [ ] `psycopg2-binary` -> `>= 2.9.13`
- [ ] `Pillow` -> `>= 11.3`, `pydantic` -> `>= 2.12`, `requests` -> `>= 2.32.3`,
      `gunicorn` -> `>= 23`
- [ ] Regenerate the lock on 3.14; confirm **zero** source builds via
      `uv sync --dry-run`
- [ ] Verify bare imports: `django`, `psycopg2`, `PIL`, `pydantic`

### Phase 4 - Python 3.14 verification - NOT STARTED

- [ ] Run under `-X dev` with `PYTHONWARNINGS=error::DeprecationWarning`
- [ ] Exercise PEP 649 surfaces: all DRF serializers, Pydantic schemas
- [ ] Verify GeoDjango against real PostGIS (not just Spatialite)
- [ ] Verify GCS upload, email verification, static files
- [ ] Smoke-test the App Engine flex custom container locally

### Phase 5 - Harden CI - NOT STARTED

- [ ] Remove `|| echo "Some tests failed but continuing"` from
      `.github/workflows/build-test-coverage.yml:98` so tests gate the build
- [ ] Add a real coverage step (`pytest --cov`) and remove the committed
      `.coverage` artifact; make the 70% threshold meaningful
- [ ] Add a Python version matrix (3.12 + 3.14 during transition)
- [ ] Align local `pytest.ini` settings with CI

### Phase 6 - Deploy and cutover - NOT STARTED

- [ ] Staging first; canary the App Engine version; validate migrations and
      static files; then promote to production

---

## 7. Risk register

| Risk | Severity | Mitigation |
|------|----------|-----------|
| Test suite cannot gate the migration | **High** | Fix 6 stale tests + 9 staticfiles failures; un-gate CI (Phase 5) |
| Django 5.0.2 cannot run on 3.14 | ~~High~~ **Low** | Django 5.2.x - reconnaissance (§3) measured 6 failed / 165 passed, *better* than the baseline |
| `django-simple-history` must move with Django | **High if missed** | Bump to >= 3.13 **in the same change**. Bumped alone with Django 5.2 it caused 137 failures (`UNIQUE constraint failed: users_historicaluser.email`) |
| `mssql-django` blocks Django 5.2 | Resolved | Already removed in Phase 1 - it pins `django<5.1` |
| `psycopg2` 2.9.9 has no 3.14 wheel | **High** | Upgrade to >= 2.9.13 (staying on psycopg2 per decision #4) |
| PEP 649 deferred annotations | Low-Med | pydantic >= 2.12; exercise serializers |
| `requests` 2.32 / urllib3 v2 behaviour change | Medium | Audit the 6 files using `requests` |
| Local vs CI run different DB engines | Medium | Standardise on Spatialite for unit tests + a PostGIS integration job |
| App Engine custom image rebuild (new Debian base) | Medium | Pin base image by digest; local container smoke test |
| Dev machines cannot run the suite | Medium | It requires Linux + GDAL; see §9 |

## 8. Deferred / future upgrade steps

Recorded so the intent is not lost. **Not** part of this migration.

1. **`psycopg2` -> `psycopg` (v3).** Decision #4 defers this deliberately.
   psycopg2 is in maintenance mode and receives no new features; psycopg 3 is
   its successor. Migrating will also touch the GeoDjango PostGIS backend
   configuration. Treat as its own scoped project with its own test pass.
2. **Django 6.0.** Once 5.2 LTS is proven, evaluate 6.0 (requires dropping
   Python 3.10/3.11; `requires-python >= 3.12`). Note the already-emitted
   `RemovedInDjango60Warning` for the allauth openid `URLField` scheme.
3. **Remove `pydantic` if it stays unused.** `pydantic` / `pydantic-settings`
   are currently consumed only by `siteapps/users/schemas.py` and
   `siteapps/users/views_example.py`; `views_example.py` is referenced nowhere
   (not in `config/urls.py`). If this dead code is removed, `pydantic` becomes
   removable - and with it the `pydantic-core` 3.14 blocker. It is retained for
   now because the project documents Pydantic as part of its stack
   (`PYDANTIC_GUIDE.md`, copilot instructions).
4. **Consolidate dependency sources.** `requirements.txt` and `pyproject.toml`
   disagree: `pyproject.toml` lists `azure-identity`, `azure-keyvault`,
   `azure-storage-blob`, `django-storages`, `pydantic`, `pydantic-settings`
   which `requirements.txt` omits. Docker and CI install `requirements.txt`;
   local setup uses `uv`. Recommend one source of truth with the other
   generated, done as its own tested change (it alters the production image).

---

## 9. Open items / blockers

1. **The suite cannot run on macOS developers' machines.** `django.contrib.gis`
   requires GDAL (absent), and `config/settings/test.py` forces `pysqlite3`,
   whose wheels are Linux-only (`manylinux` x86_64). Running the suite therefore
   requires Linux/Docker. Recommend documenting this, or adding a
   `docker compose` test target.
2. **`pytest.ini` vs CI settings mismatch.** `pytest.ini` sets
   `DJANGO_SETTINGS_MODULE = config.settings.local` (needs a live PostGIS and a
   `jnovak` DB role); CI overrides it to `config.settings.test`. Local and CI
   thus exercise different database backends.
3. **`requirements-dev.txt` is not installable as written.** It pins
   `gdal==3.8.4` (not a wheel-installable pin; it must match system GDAL) and
   bundles unrelated Jupyter tooling.
4. **`.coverage` is committed to the repository** and CI's coverage gate reads
   it without ever running `pytest --cov`, so the gate is not meaningful.
5. **Security:** the pre-reclone local history contained a plaintext staging
   database password in `config/test_database_config.py` and six deployment
   files. `origin/main` has redacted it, but the credential is in git history
   and should be rotated.
6. **`requirements-dev.txt` test deps are pruned by `uv sync`.** `uv sync` makes
   the environment match the lock exactly, so test tooling installed ad hoc is
   removed. Consider a `[dependency-groups]` / extra for dev tooling.
7. **6 stale tests block a zero-failure suite.** They reference model fields that
   were removed by later migrations, so they fail identically before and after
   the migration:
   - `socialmedia/test_models_comprehensive.py::MediaPostModelTestCase::test_media_post_privacy_settings`
   - `socialmedia/test_geo_privacy.py::PrivacyLatLonReturnTestCase::{test_obscured_post_has_true_location, test_private_post_has_private_location}`
   - `socialmedia/test_spatial.py::ManagementCommandTestCase::{test_populate_spatial_fields_dry_run, test_populate_spatial_fields_from_existing_data}`
   - `socialmedia/test_api_comprehensive.py::SocialMediaAPITestCase::test_privacy_based_location_return`

   Fix these first: they are the only thing standing between the current suite and
   0 failures on the *new* stack (measured: 6 failed / 165 passed after the
   coordinated upgrade, with these being the entire failure set).

---

## 10. How to reproduce the baseline

Requires Linux or Docker (GDAL plus Linux-only `pysqlite3` wheels).

The baseline image was built once as `wbb-baseline-py310`:

```
FROM --platform=linux/amd64 python:3.10-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      gcc g++ gdal-bin libgdal-dev libpq-dev libsqlite3-mod-spatialite libspatialite-dev \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip install --no-cache-dir pytest==8.0.0 pytest-django==4.7.0 pytest-cov==4.1.0 coverage==7.4.1 pysqlite3-binary==0.5.4
WORKDIR /app
```

Then:

```bash
docker run --rm --platform linux/amd64 \
  -v "$PWD:/app" -w /app \
  -e DJANGO_SETTINGS_MODULE=config.settings.test \
  wbb-baseline-py310 bash -c "pytest -v --tb=short -p no:cacheprovider"
```

Expected: `15 failed, 156 passed, 1 skipped`.




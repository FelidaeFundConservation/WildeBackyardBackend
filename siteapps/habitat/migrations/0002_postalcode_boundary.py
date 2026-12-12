# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
"""Add the ``boundary`` geometry column to ``postal_codes``.

``PostalCode.boundary`` was added to the model (see siteapps/habitat/models.py)
without a matching migration, so Django's migration state and the model disagreed.
``manage.py makemigrations --check`` failed on this drift, and any test database
built from migrations came out without the column, which broke every ORM query on
``PostalCode`` (Django selects all model fields).

A plain ``AddField`` would NOT be safe here, because the column already exists in
the deployed databases: ``postal_codes`` is created out-of-band by
``data/postal_codes/create_postal_code_schema.sql``, which calls
``AddGeometryColumn('postal_codes', 'boundary', 4326, 'MULTIPOLYGON', 2)``. A plain
``AddField`` would fail on deploy with "column already exists".

So the operation is split deliberately:

* ``state_operations`` records the field in migration state, so the model and the
  migration graph agree again and ``makemigrations --check`` passes.
* ``database_operations`` adds the column only when it is missing, which makes the
  migration correct in both situations:

  - a database built from migrations (fresh dev/staging/CI) gets the column;
  - an existing database that already has it (production, staging) is left untouched.

This is why the SQL is hand-written rather than delegated to ``AddField``.
"""

import django.contrib.gis.db.models.fields
from django.db import migrations


def _column_names(schema_editor, table):
    """Return the column names currently present on ``table``.

    Uses Django's introspection so the check works on both PostgreSQL and
    SQLite/SpatiaLite, rather than assuming a server.
    """
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        description = connection.introspection.get_table_description(cursor, table)
    return {column.name for column in description}


def add_boundary_column(apps, schema_editor):
    """Add ``postal_codes.boundary`` if, and only if, it is not already there."""
    connection = schema_editor.connection
    table = "postal_codes"
    column = "boundary"

    if column in _column_names(schema_editor, table):
        # Already present: this is the deployed case, where the column comes from
        # data/postal_codes/create_postal_code_schema.sql. Nothing to do.
        return

    if connection.vendor == "postgresql":
        # Typmod geometry column: PostGIS registers it in geometry_columns for us
        # (PostGIS 2.0+), matching what AddGeometryColumn produces.
        schema_editor.execute(
            f'ALTER TABLE "{table}" ADD COLUMN "{column}" geometry(MultiPolygon, 4326)'
        )
    elif connection.vendor == "spatialite":
        schema_editor.execute(
            f"SELECT AddGeometryColumn('{table}', '{column}', 4326, 'MULTIPOLYGON', 2)"
        )
    else:
        raise NotImplementedError(
            f"Boundary column creation is not implemented for vendor '{connection.vendor}'."
        )


def remove_boundary_column(apps, schema_editor):
    """Reverse of :func:`add_boundary_column`, guarded so it stays idempotent."""
    connection = schema_editor.connection
    table = "postal_codes"
    column = "boundary"

    if column not in _column_names(schema_editor, table):
        return

    if connection.vendor == "postgresql":
        schema_editor.execute(f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS "{column}"')
    elif connection.vendor == "spatialite":
        schema_editor.execute(f"SELECT DropGeoColumn('{table}', '{column}')")
    else:
        raise NotImplementedError(
            f"Boundary column removal is not implemented for vendor '{connection.vendor}'."
        )


class Migration(migrations.Migration):

    dependencies = [
        ("habitat", "0001_initial"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            # Record the field in migration state so the model and the migration
            # graph agree (fixes `makemigrations --check`).
            state_operations=[
                migrations.AddField(
                    model_name="postalcode",
                    name="boundary",
                    field=django.contrib.gis.db.models.fields.MultiPolygonField(
                        blank=True,
                        help_text="PostGIS MultiPolygon for ZIP/postal code boundaries",
                        null=True,
                        srid=4326,
                    ),
                ),
            ],
            # Bring the actual schema in line, but only where the column is absent
            # (see module docstring).
            database_operations=[
                migrations.RunPython(add_boundary_column, remove_boundary_column),
            ],
        ),
    ]

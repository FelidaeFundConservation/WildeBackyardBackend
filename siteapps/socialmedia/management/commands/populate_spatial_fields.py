# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
"""
Backfill the canonical ``true_location_spatial`` column from the legacy
``public_location_latitude`` / ``public_location_longitude`` float columns.

Background
----------
``true_location_spatial`` (PostGIS ``PointField``, SRID 4326) is the canonical
store for all location data. Privacy is applied when a post is *read*, never when
it is written - see ``serialize_post`` in ``siteapps/socialmedia/views.py``.

The older per-privacy columns this command used to work from were removed by
migration ``0014_remove_public_private_spatial_fields``:

* ``true_location_latitude`` / ``true_location_longitude`` - replaced by
  ``true_location_spatial``
* ``private_location_latitude`` / ``private_location_longitude`` - removed
* ``public_location_spatial`` / ``private_location_spatial`` - removed

Only **public** posts are backfilled. For an obscured or private post the only
float coordinates left on the row are the public-facing ones, which are
deliberately imprecise; writing those into ``true_location_spatial`` would record
an obfuscated point as the exact location. Such rows are counted and skipped
rather than guessed at.
"""

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand
from django.db import transaction

from siteapps.socialmedia.models import MediaPost

# Single source of truth for legacy integer-code geoprivacy values.
from siteapps.socialmedia.views import _GEOPRIVACY_CODES


class Command(BaseCommand):
    help = 'Populate true_location_spatial from public latitude/longitude (public posts only)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--batch-size',
            type=int,
            default=500,
            help='Number of records to process in each batch (default: 500)',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Perform a dry run without saving changes',
        )

    def handle(self, *args, **options):
        batch_size = options['batch_size']
        dry_run = options['dry_run']

        if dry_run:
            self.stdout.write(self.style.WARNING('Running in DRY RUN mode - no changes will be saved'))

        total_posts = MediaPost.objects.count()
        self.stdout.write(f'Found {total_posts} total MediaPost objects')

        candidates = MediaPost.objects.filter(
            public_location_latitude__isnull=False,
            public_location_longitude__isnull=False,
            true_location_spatial__isnull=True,
        )
        candidate_count = candidates.count()
        self.stdout.write(
            f'Found {candidate_count} MediaPost objects with public coordinates but no spatial point'
        )

        if candidate_count == 0:
            self.stdout.write(self.style.SUCCESS('All spatial fields are already populated!'))
            return

        updated_count = 0
        skipped_count = 0

        for start in range(0, candidate_count, batch_size):
            batch = list(candidates[start:start + batch_size])

            with transaction.atomic():
                for post in batch:
                    geoprivacy = _GEOPRIVACY_CODES.get(post.geoprivacy, post.geoprivacy)

                    if geoprivacy != settings.PRIVACY_SETTING_PUBLIC:
                        # The exact location cannot be recovered from the
                        # public-facing coordinates stored on these rows.
                        skipped_count += 1
                        continue

                    post.true_location_spatial = Point(
                        post.public_location_longitude,
                        post.public_location_latitude,
                        srid=4326,
                    )
                    if not dry_run:
                        post.save(update_fields=['true_location_spatial'])
                    updated_count += 1

            self.stdout.write(
                f'Processed {min(start + batch_size, candidate_count)}/{candidate_count} posts'
            )

        self.stdout.write(self.style.SUCCESS('\nSummary:'))
        self.stdout.write(f'  Posts updated: {updated_count}')
        self.stdout.write(f'  Skipped (not public): {skipped_count}')

        if dry_run:
            self.stdout.write(self.style.WARNING('\nDRY RUN complete - no changes were saved'))
        else:
            self.stdout.write(self.style.SUCCESS('\nSpatial data population complete!'))

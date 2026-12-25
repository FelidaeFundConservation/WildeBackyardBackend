# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from siteapps.socialmedia.models import IUCNHabitatClassification, MediaPost

User = get_user_model()


class HabitatQueryConsolidationTestCase(TestCase):
    query_path = "/v1/habitat/api/query/"

    @patch(
        "siteapps.socialmedia.iucn_habitat_utils.get_iucn_habitat_codes",
        return_value={
            "iucn_habitat_lvl1_code": 100,
            "iucn_habitat_lvl2_code": 101,
            "iucn_habitat_lvl1_name": "Auto Level 1",
            "iucn_habitat_lvl2_name": "Auto Level 2",
        },
    )
    def test_in_coverage_query_uses_shared_lookup(self, mock_lookup):
        response = APIClient().get(self.query_path, {"lat": 45.0, "lon": -100.0})

        self.assertEqual(response.status_code, 200)
        mock_lookup.assert_called_once_with(45.0, -100.0)
        data = response.json()
        self.assertEqual(data["habitatLevel1"], {"code": 100, "name": "Forest"})
        self.assertEqual(data["habitatLevel2"], {"code": 101, "name": "Forest - Boreal"})


class ManualHabitatCodesTestCase(TestCase):
    create_path = "/v1/socialmedia/api/posts/create/"
    edit_path = "/v1/socialmedia/api/posts/edit/"

    def setUp(self):
        self.user = User.objects.create_user(
            email="habitat-user@example.com",
            password="testpassword123",
            is_staff=True,
            is_superuser=True,
        )
        self.token = Token.objects.create(user=self.user)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION="Token " + self.token.key)

        self.lvl1_forest = IUCNHabitatClassification.objects.create(
            level="level1", code=100, name="Forest"
        )
        self.lvl1_grassland = IUCNHabitatClassification.objects.create(
            level="level1", code=200, name="Grassland"
        )
        self.lvl2_forest = IUCNHabitatClassification.objects.create(
            level="level2", code=101, name="Forest - Boreal"
        )
        self.lvl2_grassland = IUCNHabitatClassification.objects.create(
            level="level2", code=201, name="Grassland - Dry"
        )

        self.base_encounter = timezone.now().isoformat()

    def create_payload(self, **overrides):
        payload = {
            "postTitle": "Habitat Sighting",
            "privacySetting": "public",
            "latitude": 45.0,
            "longitude": -100.0,
            "accuracyMeters": 10,
            "encounterDatetime": self.base_encounter,
            "geocodedLocationCountry": "USA",
        }
        payload.update(overrides)
        return payload

    def post_create(self, payload):
        return self.client.post(
            self.create_path, json.dumps(payload), content_type="application/json"
        )

    def post_edit(self, payload):
        return self.client.post(
            self.edit_path, json.dumps(payload), content_type="application/json"
        )

    def post_location_update(self, post, payload):
        return self.client.post(
            f"/v1/socialmedia/api/posts/{post.id}/location/",
            payload,
            format="json",
        )

    def make_post(self, **overrides):
        defaults = {
            "created_by": self.user,
            "title": "Existing Sighting",
            "encounter_datetime": timezone.now(),
            "geoprivacy": "public",
            "true_location_spatial": Point(-100.0, 45.0, srid=4326),
            "public_location_latitude": 45.0,
            "public_location_longitude": -100.0,
        }
        defaults.update(overrides)
        return MediaPost.objects.create(**defaults)

    def edit_payload(self, post, **overrides):
        payload = {
            "postId": str(post.id),
            "postTitle": "Updated Sighting",
            "privacySetting": "public",
            "latitude": 46.0,
            "longitude": -101.0,
            "accuracyMeters": 10,
            "encounterDatetime": self.base_encounter,
            "geocodedLocationCountry": "USA",
        }
        payload.update(overrides)
        return payload

    @staticmethod
    def lookup_result(lvl1_code, lvl2_code):
        return {
            "iucn_habitat_lvl1_code": lvl1_code,
            "iucn_habitat_lvl2_code": lvl2_code,
            "iucn_habitat_lvl1_name": "Auto Level 1",
            "iucn_habitat_lvl2_name": "Auto Level 2",
        }

    def test_create_with_manual_pair_stores_fks_and_skips_lookup(self):
        with patch(
            "siteapps.socialmedia.iucn_habitat_utils.get_iucn_habitat_codes",
            return_value=self.lookup_result(200, 201),
        ) as mock_lookup:
            response = self.post_create(
                self.create_payload(
                    iucn_habitat_lvl1_code=100,
                    iucn_habitat_lvl2_code=101,
                )
            )

        self.assertEqual(response.status_code, 201)
        post = MediaPost.objects.get()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_forest)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_forest)
        mock_lookup.assert_not_called()

    def test_location_update_with_manual_pair_stores_fks_and_skips_lookup(self):
        post = self.make_post(
            iucn_habitat_lvl1=self.lvl1_grassland, iucn_habitat_lvl2=self.lvl2_grassland
        )

        with patch(
            "siteapps.socialmedia.iucn_habitat_utils.get_iucn_habitat_codes",
            return_value=self.lookup_result(200, 201),
        ) as mock_lookup:
            response = self.post_location_update(
                post,
                {
                    "latitude": 46.0,
                    "longitude": -101.0,
                    "privacy_setting": "public",
                    "iucn_habitat_lvl1_code": 100,
                    "iucn_habitat_lvl2_code": 101,
                },
            )

        self.assertEqual(response.status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_forest)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_forest)
        mock_lookup.assert_not_called()

    def test_edit_can_update_manual_pair_without_changing_coordinates(self):
        original_point = Point(-100.0, 45.0, srid=4326)
        post = self.make_post(
            true_location_spatial=original_point,
            public_location_latitude=45.0,
            public_location_longitude=-100.0,
            iucn_habitat_lvl1=self.lvl1_grassland,
            iucn_habitat_lvl2=self.lvl2_grassland,
        )

        with patch(
            "siteapps.socialmedia.iucn_habitat_utils.get_iucn_habitat_codes",
            return_value=self.lookup_result(200, 201),
        ) as mock_lookup:
            response = self.post_edit(
                {
                    "postId": str(post.id),
                    "iucn_habitat_lvl1_code": 100,
                    "iucn_habitat_lvl2_code": 101,
                }
            )

        self.assertEqual(response.status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_forest)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_forest)
        self.assertEqual(post.true_location_spatial, original_point)
        self.assertEqual(post.public_location_latitude, 45.0)
        self.assertEqual(post.public_location_longitude, -100.0)
        mock_lookup.assert_not_called()

    def test_edit_manual_pair_takes_precedence_when_coordinates_present(self):
        post = self.make_post()

        with patch(
            "siteapps.socialmedia.iucn_habitat_utils.get_iucn_habitat_codes",
            return_value=self.lookup_result(200, 201),
        ) as mock_lookup:
            response = self.post_edit(
                self.edit_payload(
                    post,
                    iucn_habitat_lvl1_code=100,
                    iucn_habitat_lvl2_code=101,
                )
            )

        self.assertEqual(response.status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_forest)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_forest)
        mock_lookup.assert_not_called()

    def test_partial_manual_pair_returns_400_without_writing(self):
        create_response = self.post_create(
            self.create_payload(iucn_habitat_lvl1_code=100)
        )
        self.assertEqual(create_response.status_code, 400)
        self.assertFalse(MediaPost.objects.exists())

        post = self.make_post(
            iucn_habitat_lvl1=self.lvl1_grassland,
            iucn_habitat_lvl2=self.lvl2_grassland,
        )
        edit_response = self.post_edit(
            {
                "postId": str(post.id),
                "iucn_habitat_lvl2_code": 101,
            }
        )
        self.assertEqual(edit_response.status_code, 400)

        location_response = self.post_location_update(
            post,
            {
                "latitude": 46.0,
                "longitude": -101.0,
                "privacy_setting": "public",
                "iucn_habitat_lvl1_code": 100,
            },
        )
        self.assertEqual(location_response.status_code, 400)

        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_grassland)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_grassland)
        self.assertEqual(post.true_location_spatial, Point(-100.0, 45.0, srid=4326))

    def test_invalid_manual_codes_return_400_without_writing(self):
        invalid_pairs = [
            ("boolean", True, 101),
            ("non-integer", "100", "101"),
            ("unknown level 1 code", 999, 101),
            ("unknown level 2 code", 100, 999),
            ("wrong level", 101, 101),
        ]

        for label, lvl1_code, lvl2_code in invalid_pairs:
            with self.subTest(label=label):
                response = self.post_create(
                    self.create_payload(
                        iucn_habitat_lvl1_code=lvl1_code,
                        iucn_habitat_lvl2_code=lvl2_code,
                    )
                )
                self.assertEqual(response.status_code, 400)
                self.assertFalse(MediaPost.objects.exists())

    def test_create_outside_coverage_without_manual_codes_returns_400_and_logs(self):
        with self.assertLogs("siteapps.socialmedia.views", level="ERROR") as logs:
            response = self.post_create(self.create_payload(latitude=10.0, longitude=10.0))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "error": (
                    "Sighting location is outside the supported habitat lookup area (US and Canada). "
                    "Supply iucn_habitat_lvl1_code and iucn_habitat_lvl2_code manually."
                ),
                "code": "habitat_codes_required",
            },
        )
        self.assertFalse(MediaPost.objects.exists())
        self.assertIn("10.0", "\n".join(logs.output))

    def test_edit_outside_coverage_without_manual_codes_returns_400_and_logs(self):
        post = self.make_post(
            iucn_habitat_lvl1=self.lvl1_grassland,
            iucn_habitat_lvl2=self.lvl2_grassland,
        )

        with self.assertLogs("siteapps.socialmedia.views", level="ERROR") as logs:
            response = self.post_edit(self.edit_payload(post, latitude=10.0, longitude=10.0))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "error": (
                    "Sighting location is outside the supported habitat lookup area (US and Canada). "
                    "Supply iucn_habitat_lvl1_code and iucn_habitat_lvl2_code manually."
                ),
                "code": "habitat_codes_required",
            },
        )
        post.refresh_from_db()
        self.assertEqual(post.title, "Existing Sighting")
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_grassland)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_grassland)
        self.assertEqual(post.true_location_spatial, Point(-100.0, 45.0, srid=4326))
        self.assertIn("10.0", "\n".join(logs.output))

    def test_location_update_outside_coverage_without_manual_codes_returns_400_and_logs(self):
        post = self.make_post(
            iucn_habitat_lvl1=self.lvl1_grassland,
            iucn_habitat_lvl2=self.lvl2_grassland,
        )

        with self.assertLogs("siteapps.socialmedia.views", level="ERROR") as logs:
            response = self.post_location_update(
                post,
                {
                    "latitude": 10.0,
                    "longitude": 10.0,
                    "privacy_setting": "public",
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "error": (
                    "Sighting location is outside the supported habitat lookup area (US and Canada). "
                    "Supply iucn_habitat_lvl1_code and iucn_habitat_lvl2_code manually."
                ),
                "code": "habitat_codes_required",
            },
        )
        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_grassland)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_grassland)
        self.assertEqual(post.true_location_spatial, Point(-100.0, 45.0, srid=4326))
        self.assertIn("10.0", "\n".join(logs.output))

    def test_outside_coverage_with_manual_pair_succeeds_on_create_edit_and_location(self):
        create_response = self.post_create(
            self.create_payload(
                latitude=10.0,
                longitude=10.0,
                iucn_habitat_lvl1_code=100,
                iucn_habitat_lvl2_code=101,
            )
        )
        self.assertEqual(create_response.status_code, 201)
        post = MediaPost.objects.get()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_forest)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_forest)

        edit_response = self.post_edit(
            self.edit_payload(
                post,
                latitude=11.0,
                longitude=11.0,
                iucn_habitat_lvl1_code=200,
                iucn_habitat_lvl2_code=201,
            )
        )
        self.assertEqual(edit_response.status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_grassland)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_grassland)
        self.assertEqual(post.true_location_spatial, Point(11.0, 11.0, srid=4326))

        location_response = self.post_location_update(
            post,
            {
                "latitude": 12.0,
                "longitude": 12.0,
                "privacy_setting": "public",
                "iucn_habitat_lvl1_code": 100,
                "iucn_habitat_lvl2_code": 101,
            },
        )
        self.assertEqual(location_response.status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_forest)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_forest)
        self.assertEqual(post.true_location_spatial, Point(12.0, 12.0, srid=4326))

    def test_omitting_manual_codes_preserves_automatic_lookup(self):
        with patch(
            "siteapps.socialmedia.iucn_habitat_utils.get_iucn_habitat_codes",
            return_value=self.lookup_result(100, 101),
        ) as mock_lookup:
            response = self.post_create(self.create_payload())

        self.assertEqual(response.status_code, 201)
        self.assertEqual(mock_lookup.call_count, 1)
        post = MediaPost.objects.get()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_forest)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_forest)

        with patch(
            "siteapps.socialmedia.iucn_habitat_utils.get_iucn_habitat_codes",
            return_value=self.lookup_result(200, 201),
        ) as mock_lookup:
            edit_response = self.post_edit(self.edit_payload(post))

        self.assertEqual(edit_response.status_code, 200)
        self.assertEqual(mock_lookup.call_count, 1)
        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_grassland)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_grassland)

        with patch(
            "siteapps.socialmedia.iucn_habitat_utils.get_iucn_habitat_codes",
            return_value=self.lookup_result(100, 101),
        ) as mock_lookup:
            location_response = self.post_location_update(
                post,
                {
                    "latitude": 47.0,
                    "longitude": -102.0,
                    "privacy_setting": "public",
                },
            )

        self.assertEqual(location_response.status_code, 200)
        self.assertEqual(mock_lookup.call_count, 1)
        post.refresh_from_db()
        self.assertEqual(post.iucn_habitat_lvl1, self.lvl1_forest)
        self.assertEqual(post.iucn_habitat_lvl2, self.lvl2_forest)

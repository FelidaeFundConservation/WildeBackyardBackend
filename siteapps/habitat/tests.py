# SPDX-License-Identifier: MIT
# See LICENSE file in the repository root for full license text.
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from siteapps.habitat.views import (
    SUPPORTED_HABITAT_BBOX,
    HabitatOutOfCoverageError,
    is_within_habitat_coverage,
)


class HabitatCoverageTestCase(SimpleTestCase):
    def test_supported_bbox_matches_us_and_canada_coverage(self):
        self.assertEqual(
            SUPPORTED_HABITAT_BBOX,
            {
                "min_latitude": 18.0,
                "max_latitude": 84.0,
                "min_longitude": -180.0,
                "max_longitude": -52.0,
            },
        )

    def test_is_within_habitat_coverage_is_inclusive_on_bbox_edges(self):
        edge_points = [
            (18.0, -100.0),
            (84.0, -100.0),
            (45.0, -180.0),
            (45.0, -52.0),
            (18.0, -180.0),
            (84.0, -52.0),
        ]

        for latitude, longitude in edge_points:
            with self.subTest(latitude=latitude, longitude=longitude):
                self.assertTrue(is_within_habitat_coverage(latitude, longitude))

    def test_is_within_habitat_coverage_rejects_points_outside_bbox(self):
        outside_points = [
            (17.9, -100.0),
            (84.1, -100.0),
            (45.0, -180.1),
            (45.0, -51.9),
        ]

        for latitude, longitude in outside_points:
            with self.subTest(latitude=latitude, longitude=longitude):
                self.assertFalse(is_within_habitat_coverage(latitude, longitude))

    def test_out_of_coverage_error_is_available(self):
        self.assertTrue(issubclass(HabitatOutOfCoverageError, Exception))


class HabitatQueryCoverageTestCase(SimpleTestCase):
    query_path = "/v1/habitat/api/query/"

    def setUp(self):
        self.client = APIClient()

    @patch("siteapps.habitat.views.connection.cursor")
    def test_out_of_coverage_returns_422_with_coordinates_and_logs_error(self, mock_cursor):
        latitude = 12.34
        longitude = 56.78

        with self.assertLogs("siteapps.habitat.views", level="ERROR") as logs:
            response = self.client.get(self.query_path, {"lat": latitude, "lon": longitude})

        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.json(),
            {
                "error": "Sighting location is outside the supported habitat lookup area (US and Canada).",
                "code": "habitat_out_of_coverage",
                "latitude": latitude,
                "longitude": longitude,
            },
        )
        self.assertIn(str(latitude), "\n".join(logs.output))
        self.assertIn(str(longitude), "\n".join(logs.output))
        mock_cursor.assert_not_called()

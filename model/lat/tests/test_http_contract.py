import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException


MODEL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(MODEL_ROOT))


class LatHttpContractTests(unittest.TestCase):
    def test_lat_http_app_exposes_only_production_measurement_routes(self):
        from lat.interfaces.http.app import app

        routes = {
            route.path
            for route in app.routes
            if getattr(route, "include_in_schema", True)
        }

        self.assertIn("/health", routes)
        self.assertIn("/api/measurement", routes)
        self.assertNotIn("/api/detect", routes)
        self.assertNotIn("/api/detect_object", routes)
        self.assertNotIn("/api/keypoints", routes)
        self.assertNotIn("/api/detect_and_keypoints", routes)
        self.assertNotIn("/api/detect_and_keypoints_object", routes)
        self.assertNotIn("/api/calculate_metrics", routes)

    def test_health_does_not_initialize_unloaded_models(self):
        from lat.infrastructure import yolo_inference
        from lat.interfaces.http.app import health_check

        with patch.object(yolo_inference, "_inference_service", None):
            with self.assertRaises(HTTPException) as error:
                asyncio.run(health_check())
            self.assertEqual(error.exception.status_code, 503)
        with patch.object(yolo_inference, "_inference_service", object()):
            self.assertEqual(asyncio.run(health_check())["status"], "healthy")


if __name__ == "__main__":
    unittest.main()

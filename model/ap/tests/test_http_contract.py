import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException


MODEL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(MODEL_ROOT))


class ApHttpContractTests(unittest.TestCase):
    def test_ap_http_app_exposes_only_production_measurement_routes(self):
        from ap.interfaces.http.app import app

        routes = {
            route.path
            for route in app.routes
            if getattr(route, "include_in_schema", True)
        }

        self.assertIn("/health", routes)
        self.assertIn("/api/measurement", routes)
        self.assertNotIn("/predict", routes)
        self.assertNotIn("/detect_keypoints", routes)
        self.assertNotIn("/detect_keypoints_object", routes)

    def test_health_requires_both_models(self):
        from ap.infrastructure import yolo_inference
        from ap.interfaces.http.app import health_check

        with patch.object(yolo_inference, "pose_model", object()):
            with patch.object(yolo_inference, "pose_corner_model", None):
                with self.assertRaises(HTTPException) as error:
                    asyncio.run(health_check())
                self.assertEqual(error.exception.status_code, 503)
            with patch.object(yolo_inference, "pose_corner_model", object()):
                self.assertEqual(asyncio.run(health_check())["status"], "ok")

    def test_missing_weights_prevent_startup(self):
        from ap.application.measurement_service import load_measurement_models

        with patch("ap.infrastructure.yolo_inference.POSE_MODEL_PATH", Path("missing/pose.pt")):
            with self.assertRaises(FileNotFoundError):
                load_measurement_models()


if __name__ == "__main__":
    unittest.main()

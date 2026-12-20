"""Optional real HTTP upload -> ONNX inference -> auto tags -> relevance search."""

from io import BytesIO
import os
from pathlib import Path
import time
import unittest

from PIL import Image, ImageEnhance

import test_api
from imagedetector.model_assets import ASSETS, verify_asset


@unittest.skipUnless(os.environ.get("IMAGEDETECTOR_TEST_MODEL_DIR") and os.environ.get("IMAGEDETECTOR_TEST_FIXTURES"),
                     "Optional real-inference fixtures/models have not been configured")
class RuntimeWorkflowTests(unittest.TestCase):
    setUp = test_api.HTTPTests.setUp
    tearDown = test_api.HTTPTests.tearDown
    request = test_api.HTTPTests.request
    login = test_api.HTTPTests.login
    create_model = test_api.HTTPTests.create_model

    def test_real_faces_enter_model_queue_and_bulk_enroll_only_after_review(self):
        model_dir = Path(os.environ["IMAGEDETECTOR_TEST_MODEL_DIR"])
        fixture = Path(os.environ["IMAGEDETECTOR_TEST_FIXTURES"]) / "face.jpg"
        for asset in ASSETS.values():
            path = model_dir / asset["file"]
            valid, reason = verify_asset(path, asset)
            self.assertTrue(valid, reason)
            self.store.set_setting(asset["setting"], str(path))
        self.login()
        model = self.create_model(name="Face fixture", consent=True)
        uploaded_ids = []
        for brightness in (1., .91, .82):
            with Image.open(fixture) as image:
                output = BytesIO()
                ImageEnhance.Brightness(image.convert("RGB")).enhance(brightness).save(output, format="PNG")
            status, uploaded, _ = self.request("POST", f"/api/import?model_id={model['id']}",
                                               raw=output.getvalue(), headers={"Content-Type": "image/png"})
            self.assertEqual(status, 201, uploaded)
            image_id = uploaded["image_id"]
            uploaded_ids.append(image_id)
            deadline = time.monotonic() + 30
            while self.app.analysis_pending and time.monotonic() < deadline:
                time.sleep(.025)
            self.assertFalse(self.app.analysis_pending, "Real inference did not finish")
            record = self.request("GET", f"/api/images/{image_id}")[1]["image"]
            self.assertEqual(len(record["faces"]), 1)
            if brightness == 1.:
                status, enrolled, _ = self.request("POST", f"/api/images/{image_id}/enroll", {"model_id": model['id'], "face_index": 0})
                self.assertEqual(status, 200, enrolled)
        status, queue, _ = self.request("GET", f"/api/enrollment?model_id={model['id']}")
        self.assertEqual(status, 200, queue)
        self.assertEqual(queue["total"], 2)
        self.assertEqual({row["image_id"] for row in queue["candidates"]}, set(uploaded_ids[1:]))
        self.assertTrue(all(row["reference_image_id"] == uploaded_ids[0] and row["score"] >= .5 for row in queue["candidates"]))
        self.assertEqual(self.request("GET", f"/api/models/{model['id']}")[1]["model"]["reference_count"], 1)
        status, reviewed, _ = self.request("POST", "/api/enrollment/review", {
            "ids": [row['id'] for row in queue['candidates']], "action": "confirm", "model_id": model['id']})
        self.assertEqual(status, 200, reviewed)
        self.assertEqual((reviewed["confirmed"], reviewed["skipped"]), (2, 0))
        details = self.request("GET", f"/api/models/{model['id']}")[1]["model"]
        self.assertEqual((details["reference_count"], details["pending_enrollment_count"]), (3, 0))
        for image_id in uploaded_ids[1:]:
            record = self.request("GET", f"/api/images/{image_id}")[1]["image"]
            self.assertIn("model:face-fixture", record["auto_tags"])
            self.assertIsNone(record["model_id"])

    def test_real_http_inference_generates_searchable_image_and_model_tags(self):
        model_dir = Path(os.environ["IMAGEDETECTOR_TEST_MODEL_DIR"])
        fixture = Path(os.environ["IMAGEDETECTOR_TEST_FIXTURES"]) / "objects.png"
        for asset in ASSETS.values():
            path = model_dir / asset["file"]
            valid, reason = verify_asset(path, asset)
            self.assertTrue(valid, reason)
            self.store.set_setting(asset["setting"], str(path))
        self.login()
        model = self.create_model(name="Object fixture", consent=False, tags=["curated"])
        image_ids = []
        for brightness in (1.0, 0.94):
            with Image.open(fixture) as image:
                output = BytesIO()
                ImageEnhance.Brightness(image.convert("RGB")).enhance(brightness).save(output, format="PNG")
            status, uploaded, _ = self.request("POST", "/api/import", raw=output.getvalue(),
                                               headers={"Content-Type": "image/png", "X-Filename": "Object-fixture.png"})
            self.assertEqual(status, 201, uploaded)
            image_id = uploaded["image_id"]
            image_ids.append(image_id)
            deadline = time.monotonic() + 30
            while self.app.analysis_pending and time.monotonic() < deadline:
                time.sleep(.025)
            self.assertFalse(self.app.analysis_pending, "Real inference did not finish")
            status, result, _ = self.request("GET", f"/api/images/{image_id}")
            self.assertEqual(status, 200, result)
            record = result["image"]
            self.assertEqual(record["analysis_status"], "done", record["analysis_error"])
            self.assertTrue({"dog", "bicycle"} <= {item["label"] for item in record["objects"]})
            self.assertTrue({"object:dog", "category:animal", "category:vehicle"} <= set(record["auto_tags"]))
            status, assigned, _ = self.request("PATCH", f"/api/images/{image_id}",
                                               {"model_id": model["id"], "tags": ["manually-reviewed"]})
            self.assertEqual(status, 200, assigned)
            self.assertIn("model:object-fixture", assigned["image"]["auto_tags"])
            self.assertIn("profile:curated", assigned["image"]["auto_tags"])
            self.assertEqual(assigned["image"]["tags"], ["manually-reviewed"])
        status, found, _ = self.request("GET", "/api/images?q=animal")
        self.assertEqual(status, 200, found)
        self.assertEqual({image["id"] for image in found["images"]}, set(image_ids))
        self.assertTrue(any("Automatic tags" in reason for reason in found["images"][0]["relevance_reasons"]))
        status, result, _ = self.request("GET", f"/api/models/{model['id']}")
        self.assertEqual(status, 200, result)
        self.assertIn("collection:object:dog", result["model"]["auto_tags"])
        evidence = result["model"]["auto_tag_evidence"]["collection:object:dog"][0]
        self.assertEqual((evidence["image_count"], evidence["total_images"]), (2, 2))


if __name__ == "__main__":
    unittest.main()

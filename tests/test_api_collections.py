"""Model collections and reviewed enrollment through the real HTTP API."""

import json
import threading
import time
import unittest

import test_api
from test_recognition import DeterministicAnalyzer


class ModelCollectionAPITests(unittest.TestCase):
    setUp = test_api.HTTPTests.setUp
    tearDown = test_api.HTTPTests.tearDown
    request = test_api.HTTPTests.request
    login = test_api.HTTPTests.login
    create_model = test_api.HTTPTests.create_model
    import_image = test_api.HTTPTests.import_image

    def wait_analysis(self):
        deadline = time.monotonic() + 4
        while self.app.analysis_pending and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertFalse(self.app.analysis_pending)

    def upload_to_model(self, model_id, color):
        status, data, _ = self.request("POST", f"/api/import?model_id={model_id}",
                                      raw=test_api.image_bytes(color),
                                      headers={"Content-Type": "image/png"})
        self.assertIn(status, (200, 201), data)
        self.wait_analysis()
        return data

    def test_model_name_defaults_collection_and_search_but_preserves_overrides(self):
        self.login()
        model = self.create_model(name="Example Model")
        status, data, _ = self.request("POST", "/api/jobs", {"model_id": model["id"]})
        self.assertEqual(status, 201, data)
        job = data["job"]
        self.assertEqual((job["name"], job["query"], job["model_id"]),
                         ("Example Model", "Example Model", model["id"]))
        self.assertEqual(job["model_name"], "Example Model")
        status, data, _ = self.request("POST", "/api/jobs", {
            "model_id": model["id"], "name": "Custom collection run", "query": "Example Model portrait"})
        self.assertEqual(status, 201, data)
        self.assertEqual((data["job"]["name"], data["job"]["query"]),
                         ("Custom collection run", "Example Model portrait"))
        status, cloned, _ = self.request("POST", f"/api/jobs/{job['id']}/clone", {})
        self.assertEqual(status, 201, cloned)
        self.assertEqual(cloned["job"]["model_id"], model["id"])
        self.request("PATCH", f"/api/models/{model['id']}", {"name": "Renamed Model"})
        status, data, _ = self.request("POST", "/api/jobs", {
            "model_id": model["id"], "name": "  ", "query": "  "})
        self.assertEqual(status, 201, data)
        self.assertEqual((data["job"]["name"], data["job"]["query"]),
                         ("Renamed Model", "Renamed Model"))
        status, current, _ = self.request("GET", f"/api/models/{model['id']}")
        self.assertEqual(current["model"]["collection_name"], "Renamed Model")
        self.assertEqual(current["model"]["default_query"], "Renamed Model")

    def test_invalid_model_and_retargeting_are_rejected_before_job_creation(self):
        self.login()
        for model_id in (999999, True, -1, "not-an-id"):
            status, _, _ = self.request("POST", "/api/jobs", {"model_id": model_id, "query": "portrait"})
            self.assertIn(status, (400, 404))
        self.assertEqual(self.request("GET", "/api/jobs")[1]["jobs"], [])
        model = self.create_model()
        status, created, _ = self.request("POST", "/api/jobs", {"model_id": model["id"]})
        self.assertEqual(status, 201, created)
        for changes in ({"model_id": None}, {"query": "different search"}):
            status, _, _ = self.request("PATCH", f"/api/jobs/{created['job']['id']}", changes)
            self.assertEqual(status, 409)

    def test_upload_and_exact_duplicate_join_collections_without_asserting_identity(self):
        self.login()
        first = self.create_model(name="Same name")
        second = self.create_model(name="Same name")
        image = self.upload_to_model(first["id"], "purple")
        duplicate = self.upload_to_model(second["id"], "purple")
        self.assertEqual(duplicate["status"], "duplicate")
        self.assertEqual(duplicate["image_id"], image["image_id"])
        for model in (first, second):
            status, data, _ = self.request("GET", f"/api/images?model_id={model['id']}")
            self.assertEqual(status, 200, data)
            self.assertEqual([row["id"] for row in data["images"]], [image["image_id"]])
            details = self.request("GET", f"/api/models/{model['id']}")[1]["model"]
            self.assertEqual(details["collection_count"], 1)
            self.assertEqual(details["confirmed_image_count"], 0)
        record = self.request("GET", f"/api/images/{image['image_id']}")[1]["image"]
        self.assertIsNone(record["model_id"])
        self.assertEqual({row["id"] for row in record["collections"]}, {first["id"], second["id"]})
        self.assertFalse(any(tag.startswith("model:") for tag in record["auto_tags"]))
        status, _, _ = self.request("POST", "/api/import?model_id=999999",
                                   raw=test_api.image_bytes("orange"))
        self.assertEqual(status, 404)
        self.assertEqual(self.request("GET", "/api/images")[1]["total"], 1)

    def test_matching_faces_queue_then_bulk_confirmation_enrolls_and_tags(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model(name="Example Model")
        reference_id = self.import_image("red")
        status, _, _ = self.request("POST", f"/api/images/{reference_id}/enroll", {"model_id": model["id"]})
        self.assertEqual(status, 200)
        candidate_id = self.upload_to_model(model["id"], "blue")["image_id"]
        status, queue, _ = self.request("GET", f"/api/enrollment?model_id={model['id']}")
        self.assertEqual(status, 200, queue)
        self.assertEqual(queue["total"], 1)
        candidate = queue["candidates"][0]
        self.assertEqual((candidate["image_id"], candidate["model_id"], candidate["face_index"]),
                         (candidate_id, model["id"], 0))
        self.assertEqual(candidate["reference_image_id"], reference_id)
        self.assertNotIn("embedding", json.dumps(queue))
        model_data = self.request("GET", f"/api/models/{model['id']}")[1]["model"]
        self.assertEqual((model_data["reference_count"], model_data["pending_enrollment_count"]), (1, 1))
        before = self.request("GET", f"/api/images/{candidate_id}")[1]["image"]
        self.assertNotIn("model:example-model", before["auto_tags"])
        status, result, _ = self.request("POST", "/api/enrollment/review", {
            "ids": [candidate["id"]], "action": "confirm", "model_id": model["id"]})
        self.assertEqual(status, 200, result)
        self.assertEqual(result["confirmed"], 1)
        after = self.request("GET", f"/api/images/{candidate_id}")[1]["image"]
        self.assertIn("model:example-model", after["auto_tags"])
        self.assertTrue(any(match["model_id"] == model["id"] and match["status"] == "confirmed" for match in after["matches"]))
        self.assertIsNone(after["model_id"], "Per-face approval must not overwrite the whole photo identity")
        self.assertEqual(self.request("GET", f"/api/models/{model['id']}")[1]["model"]["reference_count"], 2)
        status, repeated, _ = self.request("POST", "/api/enrollment/review", {"ids": [candidate["id"]], "action": "confirm"})
        self.assertEqual(status, 200, repeated)
        self.assertEqual(repeated["confirmed"], 0)
        self.assertEqual(self.request("GET", "/api/enrollment")[1]["pending_count"], 0)
        self.assertNotIn("embedding", json.dumps(self.request("GET", "/api/export/catalog")[1]))

    def test_first_manual_reference_scans_existing_collection(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model()
        candidate_id = self.upload_to_model(model["id"], "blue")["image_id"]
        self.assertEqual(self.request("GET", "/api/enrollment")[1]["pending_count"], 0)
        reference_id = self.import_image("red")
        status, result, _ = self.request("POST", f"/api/images/{reference_id}/enroll", {"model_id": model["id"]})
        self.assertEqual(status, 200, result)
        self.wait_analysis()
        queue = self.request("GET", "/api/enrollment")[1]
        self.assertEqual([row["image_id"] for row in queue["candidates"]], [candidate_id])

    def test_bulk_scope_and_csrf_guards_retain_queue_decisions(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model, other = self.create_model(), self.create_model(name="Other")
        ref = self.import_image("red")
        self.request("POST", f"/api/images/{ref}/enroll", {"model_id": model["id"]})
        self.upload_to_model(model["id"], "blue")
        candidate = self.request("GET", "/api/enrollment")[1]["candidates"][0]
        payload = {"ids": [candidate["id"]], "action": "confirm"}
        self.assertEqual(self.request("POST", "/api/enrollment/review", payload, csrf=False)[0], 403)
        self.assertEqual(self.request("POST", "/api/enrollment/review", {**payload, "model_id": other["id"]})[0], 400)
        for invalid in ({"ids": [], "action": "confirm"}, {"ids": [True], "action": "confirm"},
                        {"ids": list(range(1, 102)), "action": "confirm"}, {"ids": [1], "action": "train"}):
            self.assertEqual(self.request("POST", "/api/enrollment/review", invalid)[0], 400)
        status, result, _ = self.request("POST", "/api/enrollment/review", {**payload, "action": "reject"})
        self.assertEqual(status, 200, result)
        self.assertEqual(result["rejected"], 1)
        status, scan, _ = self.request("POST", f"/api/models/{model['id']}/scan", {})
        self.assertEqual(status, 202, scan)
        self.wait_analysis()
        self.assertEqual(self.request("GET", "/api/enrollment")[1]["pending_count"], 0)
        self.assertEqual(self.request("GET", "/api/enrollment?status=rejected")[1]["total"], 1)

    def test_first_reference_during_finishing_analysis_coalesces_a_rescan(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model()
        reference = self.import_image("red")
        finishing, release = threading.Event(), threading.Event()
        original = self.app.tagger.retag_image

        def hold_after_tagging(image_id, *args, **kwargs):
            result = original(image_id, *args, **kwargs)
            if image_id != reference and not finishing.is_set():
                finishing.set()
                release.wait(4)
            return result

        self.app.tagger.retag_image = hold_after_tagging
        try:
            status, uploaded, _ = self.request("POST", f"/api/import?model_id={model['id']}",
                                               raw=test_api.image_bytes("blue"))
            self.assertEqual(status, 201, uploaded)
            self.assertTrue(finishing.wait(2))
            status, result, _ = self.request("POST", f"/api/images/{reference}/enroll", {"model_id": model["id"]})
            self.assertEqual(status, 200, result)
            self.assertEqual(result["collection_scan_queued"], 1)
            self.assertFalse(self.app.queue_analysis(uploaded["image_id"])["queued"], "A second rescan request must coalesce")
        finally:
            release.set()
        self.wait_analysis()
        queue = self.request("GET", "/api/enrollment")[1]
        self.assertEqual([row["image_id"] for row in queue["candidates"]], [uploaded["image_id"]])

    def test_duplicate_new_membership_during_finishing_analysis_is_rescanned(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model()
        reference = self.import_image("red")
        self.request("POST", f"/api/images/{reference}/enroll", {"model_id": model["id"]})
        finishing, release = threading.Event(), threading.Event()
        original = self.app.tagger.retag_image

        def hold_after_tagging(image_id, *args, **kwargs):
            result = original(image_id, *args, **kwargs)
            if image_id != reference and not finishing.is_set():
                finishing.set()
                release.wait(4)
            return result

        self.app.tagger.retag_image = hold_after_tagging
        try:
            status, uploaded, _ = self.request("POST", "/api/import", raw=test_api.image_bytes("blue"))
            self.assertEqual(status, 201, uploaded)
            self.assertTrue(finishing.wait(2))
            status, duplicate, _ = self.request("POST", f"/api/import?model_id={model['id']}",
                                                raw=test_api.image_bytes("blue"))
            self.assertEqual(status, 200, duplicate)
            self.assertTrue(duplicate["collection_added"])
        finally:
            release.set()
        self.wait_analysis()
        queue = self.request("GET", "/api/enrollment")[1]
        self.assertEqual([row["image_id"] for row in queue["candidates"]], [uploaded["image_id"]])

    def test_engine_setting_change_refreshes_pending_badges_and_consent_clears_vectors(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model()
        reference = self.import_image("red")
        self.request("POST", f"/api/images/{reference}/enroll", {"model_id": model["id"]})
        self.upload_to_model(model["id"], "blue")
        self.assertEqual(self.request("GET", f"/api/models/{model['id']}")[1]["model"]["pending_enrollment_count"], 1)
        status, result, _ = self.request("PATCH", "/api/settings", {"sface_path": "/changed/engine.onnx"})
        self.assertEqual(status, 200, result)
        self.assertEqual(self.request("GET", f"/api/models/{model['id']}")[1]["model"]["pending_enrollment_count"], 0)
        self.assertEqual(self.request("GET", "/api/overview")[1]["counts"]["pending_enrollment"], 0)
        self.assertEqual(self.request("GET", "/api/enrollment?status=stale")[1]["total"], 1)
        self.request("PATCH", f"/api/models/{model['id']}", {"consent": False})
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_enrollment_queue").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_refs").fetchone()[0], 0)

    def test_threshold_change_invalidates_pending_badges_without_opening_queue(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model()
        reference = self.import_image("red")
        self.request("POST", f"/api/images/{reference}/enroll", {"model_id": model["id"]})
        self.app.analyzer._embedding = lambda pixels, face: [1., 0., 0.] if pixels == reference else [.8, .6, 0.]
        self.upload_to_model(model["id"], "blue")
        self.assertEqual(self.request("GET", f"/api/models/{model['id']}")[1]["model"]["pending_enrollment_count"], 1)
        status, data, _ = self.request("PATCH", "/api/settings", {"face_threshold": .9})
        self.assertEqual(status, 200, data)
        self.assertEqual(self.request("GET", f"/api/models/{model['id']}")[1]["model"]["pending_enrollment_count"], 0)
        self.assertEqual(self.request("GET", "/api/overview")[1]["counts"]["pending_enrollment"], 0)

    def test_rejecting_previously_approved_face_removes_its_reference(self):
        self.login()
        self.app.analyzer = DeterministicAnalyzer(self.store)
        model = self.create_model()
        reference = self.import_image("red")
        self.request("POST", f"/api/images/{reference}/enroll", {"model_id": model["id"]})
        image_id = self.upload_to_model(model["id"], "blue")["image_id"]
        candidate = self.request("GET", "/api/enrollment")[1]["candidates"][0]
        status, approved, _ = self.request("POST", "/api/enrollment/review", {"ids": [candidate['id']], "action": "confirm"})
        self.assertEqual(status, 200, approved)
        record = self.request("GET", f"/api/images/{image_id}")[1]["image"]
        match = next(row for row in record["matches"] if row["model_id"] == model["id"])
        status, rejected, _ = self.request("POST", f"/api/matches/{match['id']}/reject", {})
        self.assertEqual(status, 200, rejected)
        details = self.request("GET", f"/api/models/{model['id']}")[1]["model"]
        self.assertEqual(details["reference_count"], 1)
        record = self.request("GET", f"/api/images/{image_id}")[1]["image"]
        self.assertFalse(any(tag.startswith("model:") for tag in record["auto_tags"]))
        self.request("POST", f"/api/models/{model['id']}/scan", {})
        self.wait_analysis()
        self.assertEqual(self.request("GET", "/api/enrollment")[1]["pending_count"], 0)
        self.assertEqual(self.request("GET", "/api/enrollment?status=rejected")[1]["total"], 1)


if __name__ == "__main__":
    unittest.main()

"""Real HTTP regressions for automatic tags and manual-tag preservation.

Detector outputs below are deterministic stored fixtures, not a claim of model
accuracy. The rules, persistence, updates and HTTP boundaries execute for real.
"""
import json
import time
import unittest
from unittest.mock import patch

import test_api
from imagedetector.media import ingest_bytes


class AutoTaggingHTTPTests(unittest.TestCase):
    setUp = test_api.HTTPTests.setUp
    tearDown = test_api.HTTPTests.tearDown
    request = test_api.HTTPTests.request
    login = test_api.HTTPTests.login
    import_image = test_api.HTTPTests.import_image
    create_model = test_api.HTTPTests.create_model

    def detection_fixture(self, image_id, labels, faces=0):
        objects = [{"label": label, "confidence": confidence, "bbox": [2, 3, 20, 20]} for label, confidence in labels]
        face_boxes = [{"confidence": .97, "bbox": [1 + index * 12, 2, 10, 10]} for index in range(faces)]
        with self.store.connection() as db:
            db.execute("UPDATE images SET objects=?,faces=?,analysis_status='done' WHERE id=?", (json.dumps(objects), json.dumps(face_boxes), image_id))

    def image(self, image_id):
        status, result, _ = self.request("GET", f"/api/images/{image_id}")
        self.assertEqual(status, 200, result)
        return result["image"]

    def retag(self, image_id):
        status, result, _ = self.request("POST", f"/api/images/{image_id}/retag", {})
        self.assertEqual(status, 200, result)
        return result["image"]

    def wait_image_tags(self, image_id, required=(), absent=(), timeout=5):
        deadline = time.monotonic() + timeout
        image = None
        while time.monotonic() < deadline:
            image = self.image(image_id)
            tags = set(image["auto_tags"])
            if set(required) <= tags and not (set(absent) & tags):
                return image
            time.sleep(.02)
        self.fail("Generated tags did not refresh: " + repr(image))

    def rebuild(self):
        status, state, _ = self.request("POST", "/api/tagging/rebuild", {})
        self.assertIn(status, (200, 202), state)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status, result, _ = self.request("GET", "/api/tagging/status")
            self.assertEqual(status, 200, result)
            state = result["status"]
            if not state["running"]:
                self.assertEqual(state["failed"], 0, state)
                self.assertEqual(state["processed"], state["total"], state)
                return state
            time.sleep(.02)
        self.fail("Auto-tag rebuild did not finish: " + repr(state))

    def test_config_endpoints_require_auth_and_reject_invalid_rules(self):
        for path in ("/api/tagging", "/api/tagging/status"):
            status, _, _ = self.request("GET", path, authenticated=False)
            self.assertEqual(status, 401)
        self.login()
        status, original, _ = self.request("GET", "/api/tagging")
        self.assertEqual(status, 200, original)
        self.assertTrue(original["settings"]["enabled"])
        self.assertIsInstance(original["rules"], list)
        self.assertIn("running", original["status"])
        status, _, _ = self.request("PATCH", "/api/tagging", {"settings": {"enabled": False}}, csrf=False)
        self.assertEqual(status, 403)
        status, _, _ = self.request("PATCH", "/api/tagging", {"settings": {"min_confidence": 2}})
        self.assertEqual(status, 400)
        invalid = {"id": "unconditional", "name": "No conditions", "enabled": True,
                   "all_objects": [], "any_objects": [], "min_faces": 0, "model_tags": [], "emit_tags": ["context:everything"]}
        status, _, _ = self.request("PATCH", "/api/tagging", {"rules": [invalid]})
        self.assertEqual(status, 400)
        status, after, _ = self.request("GET", "/api/tagging")
        self.assertEqual(status, 200)
        self.assertEqual(after["settings"], original["settings"])
        self.assertEqual(after["rules"], original["rules"])

    def test_import_hook_tags_committed_image_and_failure_preserves_success(self):
        self.login()
        image_id = self.import_image()
        image = self.image(image_id)
        self.assertGreater(image["auto_tagged_at"], 0)
        self.assertIsInstance(image["auto_tags"], list)
        self.assertIsInstance(image["auto_tag_evidence"], dict)
        with patch("imagedetector.tagging.Tagger.retag_image", side_effect=RuntimeError("fixture tag failure")):
            result = ingest_bytes(self.store, test_api.image_bytes("purple"), title="retained photo")
        self.assertEqual(result["status"], "saved")
        self.assertEqual(result["tagging_error"], "fixture tag failure")
        with self.store.connection() as db:
            saved = db.execute("SELECT * FROM images WHERE id=?", (result["image_id"],)).fetchone()
            warnings = db.execute("SELECT message FROM logs WHERE level='WARNING' AND message LIKE 'Auto-tagging failed%'").fetchall()
        self.assertTrue(self.store.image_path(saved).is_file())
        self.assertTrue(warnings)

    def test_object_face_rules_preserve_manual_tags_and_explain_generated_tags(self):
        self.login()
        image_id = self.import_image()
        self.detection_fixture(image_id, [("dog", .94), ("cat", .2)], faces=2)
        status, _, _ = self.request("PATCH", f"/api/images/{image_id}", {"tags": ["My manual label"]})
        self.assertEqual(status, 200)
        image = self.retag(image_id)
        self.assertEqual(image["tags"], ["My manual label"])
        expected = {"object:dog", "category:animal", "content:face", "content:multiple-faces"}
        self.assertTrue(expected <= set(image["auto_tags"]), image)
        self.assertNotIn("object:cat", image["auto_tags"])
        self.assertTrue(image["auto_tag_evidence"]["object:dog"])
        status, found, _ = self.request("GET", "/api/images?q=animal")
        self.assertEqual(status, 200)
        self.assertEqual([item["id"] for item in found["images"]], [image_id])
        self.detection_fixture(image_id, [("bicycle", .9)], faces=0)
        changed = self.retag(image_id)
        self.assertEqual(changed["tags"], ["My manual label"])
        self.assertIn("object:bicycle", changed["auto_tags"])
        self.assertNotIn("object:dog", changed["auto_tags"])
        self.assertNotIn("content:face", changed["auto_tags"])

    def test_preview_configuration_does_not_write_image_or_settings(self):
        self.login()
        image_id = self.import_image()
        self.detection_fixture(image_id, [("person", .94), ("bicycle", .93)])
        before = self.retag(image_id)
        _, config_before, _ = self.request("GET", "/api/tagging")
        custom = {"id": "bike-context", "name": "Person with bicycle", "enabled": True,
                  "all_objects": ["person", "bicycle"], "any_objects": [], "min_faces": 0,
                  "model_tags": [], "emit_tags": ["context:custom-bicycle-scene"]}
        status, preview, _ = self.request("POST", "/api/tagging/preview", {"image_id": image_id, "rules": [custom]})
        self.assertEqual(status, 200, preview)
        self.assertIn("context:custom-bicycle-scene", preview["auto_tags"])
        self.assertTrue(preview["evidence"]["context:custom-bicycle-scene"])
        after = self.image(image_id)
        self.assertEqual(after["auto_tags"], before["auto_tags"])
        self.assertEqual(after["auto_tag_evidence"], before["auto_tag_evidence"])
        self.assertEqual(after["auto_tagged_at"], before["auto_tagged_at"])
        _, config_after, _ = self.request("GET", "/api/tagging")
        self.assertEqual(config_after["rules"], config_before["rules"])
        self.assertEqual(config_after["settings"], config_before["settings"])
        status, stricter, _ = self.request("POST", "/api/tagging/preview", {"image_id": image_id, "settings": {"min_confidence": .99}})
        self.assertEqual(status, 200, stricter)
        self.assertNotIn("object:bicycle", stricter["auto_tags"])

    def test_model_edits_refresh_inherited_tags_and_delete_removes_them(self):
        self.login()
        image_id = self.import_image()
        self.detection_fixture(image_id, [("dog", .94)])
        model = self.create_model(name="Alice", tags=["Portrait"])
        status, result, _ = self.request("PATCH", f"/api/images/{image_id}", {"model_id": model["id"], "tags": ["keep this"]})
        self.assertEqual(status, 200, result)
        self.wait_image_tags(image_id, required=["model:alice", "profile:portrait", "object:dog"])
        status, _, _ = self.request("PATCH", f"/api/models/{model['id']}", {"name": "Beatrice", "tags": ["Studio"]})
        self.assertEqual(status, 200)
        self.wait_image_tags(image_id, required=["model:beatrice", "profile:studio"], absent=["model:alice", "profile:portrait"])
        status, _, _ = self.request("DELETE", f"/api/models/{model['id']}")
        self.assertEqual(status, 200)
        after = self.wait_image_tags(image_id, required=["object:dog"], absent=["model:beatrice", "profile:studio"])
        self.assertEqual(after["tags"], ["keep this"])

    def test_only_confirmed_face_matches_generate_model_tags(self):
        self.login()
        image_id = self.import_image()
        model = self.create_model(name="Alice", tags=["Portrait"])
        with self.store.connection() as db:
            match_id = db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,0,?,.95,'suggested')", (image_id, model["id"])).lastrowid
        suggested = self.retag(image_id)
        self.assertNotIn("model:alice", suggested["auto_tags"])
        status, _, _ = self.request("POST", f"/api/matches/{match_id}/confirm", {})
        self.assertEqual(status, 200)
        self.wait_image_tags(image_id, required=["model:alice", "profile:portrait"])
        status, _, _ = self.request("POST", f"/api/matches/{match_id}/reject", {})
        self.assertEqual(status, 200)
        self.wait_image_tags(image_id, absent=["model:alice", "profile:portrait"])

    def test_removed_model_link_recomputes_previous_collection_tags(self):
        self.login()
        ids = [self.import_image("red"), self.import_image("blue")]
        model = self.create_model(name="Alice", tags=[])
        for image_id in ids:
            self.detection_fixture(image_id, [("dog", .95)])
            status, result, _ = self.request("PATCH", f"/api/images/{image_id}", {"model_id": model["id"]})
            self.assertEqual(status, 200, result)
        _, before, _ = self.request("GET", f"/api/models/{model['id']}")
        self.assertIn("collection:object:dog", before["model"]["auto_tags"])
        status, result, _ = self.request("PATCH", f"/api/images/{ids[1]}", {"model_id": None})
        self.assertEqual(status, 200, result)
        _, after, _ = self.request("GET", f"/api/models/{model['id']}")
        self.assertNotIn("collection:object:dog", after["model"]["auto_tags"],
                         "Removed association must immediately refresh the old model's summary")
        self.assertEqual(after["model"]["image_count"], 1)

    def test_model_collection_tags_count_distinct_images_and_disabled_rebuild_clears_generated_only(self):
        self.login()
        ids = [self.import_image("red"), self.import_image("blue")]
        model = self.create_model(name="Alice", tags=["Manual profile"])
        for index, image_id in enumerate(ids):
            self.detection_fixture(image_id, [("dog", .95)])
            status, _, _ = self.request("PATCH", f"/api/images/{image_id}", {"model_id": model["id"], "tags": ["Manual image"]})
            self.assertEqual(status, 200)
            if index == 0:
                with self.store.connection() as db:
                    db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,0,?,.98,'confirmed')", (image_id, model["id"]))
                self.retag(image_id)
                _, one_image_record, _ = self.request("GET", f"/api/models/{model['id']}")
                self.assertNotIn("collection:object:dog", one_image_record["model"]["auto_tags"],
                                 "A manual link and confirmed face in one image must count as one image")
        state = self.rebuild()
        self.assertEqual(state["total"], 2)
        status, record, _ = self.request("GET", f"/api/models/{model['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(record["model"]["tags"], ["Manual profile"])
        self.assertIn("collection:object:dog", record["model"]["auto_tags"])
        self.assertIn("collection:category:animal", record["model"]["auto_tags"])
        self.assertTrue(record["model"]["auto_tag_evidence"]["collection:object:dog"])
        status, _, _ = self.request("PATCH", "/api/tagging", {"settings": {"enabled": False}})
        self.assertEqual(status, 200)
        self.rebuild()
        for image_id in ids:
            image = self.image(image_id)
            self.assertEqual(image["tags"], ["Manual image"])
            self.assertEqual(image["auto_tags"], [])
            self.assertEqual(image["auto_tag_evidence"], {})
        _, record, _ = self.request("GET", f"/api/models/{model['id']}")
        self.assertEqual(record["model"]["tags"], ["Manual profile"])
        self.assertEqual(record["model"]["auto_tags"], [])


if __name__ == "__main__":
    unittest.main()

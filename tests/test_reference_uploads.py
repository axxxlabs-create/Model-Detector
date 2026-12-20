"""Trusted upload enrollment uses real transactions and deterministic inference."""

import copy
import json
import tempfile
import time
import unittest

from imagedetector.db import Store
from imagedetector.enrollment import face_key
from imagedetector.reference_uploads import ReferenceUploads, UPLOAD_SCHEMA
import test_enrollment as fixtures


class UploadAnalyzer(fixtures.FixtureAnalyzer):
    def __init__(self, store):
        super().__init__(store)
        self.capability_overrides = {}
        self.before_embedding = None
        self.face_error = None

    def capabilities(self):
        result = super().capabilities()
        result.update(self.capability_overrides)
        return result

    def _detect_faces(self, pixels, engine):
        if self.face_error:
            raise RuntimeError(self.face_error)
        return copy.deepcopy(super()._detect_faces(pixels, engine))

    def _embedding(self, pixels, face):
        hook, self.before_embedding = self.before_embedding, None
        if hook:
            hook()
        return super()._embedding(pixels, face)


class ReferenceUploadTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(self.directory.name)
        with self.store.connection() as db:
            db.executescript(UPLOAD_SCHEMA)
        self.uploads = ReferenceUploads(self.store)
        self.analyzer = UploadAnalyzer(self.store)
        self.model_id = self.model()

    def tearDown(self):
        self.directory.cleanup()

    def model(self, name="Example model", consent=True):
        with self.store.connection() as db:
            return db.execute("INSERT INTO models(name,consent,created_at,updated_at) VALUES(?,?,?,?)",
                              (name, int(consent), time.time(), time.time())).lastrowid

    def image(self):
        with self.store.connection() as db:
            number = db.execute("SELECT COUNT(*) FROM images").fetchone()[0] + 1
            return db.execute(
                "INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,title,mime,width,height,bytes,created_at) "
                "VALUES(?,?,?,?,?,?,'image/png',320,320,100,?)",
                (f"sha{number}", f"pixels{number}", "0", f"media/{number}.png",
                 f"thumbs/{number}.png", f"Portrait {number}", time.time())).lastrowid

    def current(self, model_id=None):
        return self.uploads.list(model_id or self.model_id)["uploads"][0]

    def count_refs(self, model_id=None):
        with self.store.connection() as db:
            return db.execute("SELECT COUNT(*) FROM face_refs WHERE model_id=?",
                              (model_id or self.model_id,)).fetchone()[0]

    def run_upload(self, image_id, model_id=None):
        self.uploads.request(model_id or self.model_id, image_id)
        result = self.analyzer.analyze(image_id)
        return self.uploads.process(image_id, self.analyzer, result)

    def test_request_requires_valid_consented_model_and_existing_image(self):
        image_id = self.image()
        for model_id in (999999, True, 0, "1", self.model(consent=False)):
            with self.subTest(model_id=model_id), self.assertRaises(ValueError):
                self.uploads.request(model_id, image_id)
        for missing_image in (999999, True, 0, "1"):
            with self.subTest(image_id=missing_image), self.assertRaises(ValueError):
                self.uploads.request(self.model_id, missing_image)
        self.assertEqual(self.uploads.list(self.model_id), {"uploads": [], "pending_count": 0})

    def test_one_face_enrolls_first_reference_and_confirms_only_that_face(self):
        image_id = self.image()
        unrelated = self.model(name="Existing whole-photo assignment")
        with self.store.connection() as db:
            db.execute("UPDATE images SET model_id=? WHERE id=?", (unrelated, image_id))
        result = self.run_upload(image_id)
        self.assertEqual(result["enrolled_model_ids"], [self.model_id])
        row = self.current()
        self.assertEqual((row["status"], row["face_index"], row["model_name"]), ("enrolled", 0, "Example model"))
        self.assertEqual(row["faces"][0]["label"], "Example model")
        self.assertEqual(row["faces"][0]["face_key"], face_key(fixtures.FACE))
        self.assertEqual((row["image_width"], row["image_height"]), (320, 320))
        self.assertEqual(row["image_url"], f"/media/{image_id}")
        self.assertEqual(self.uploads.list(self.model_id)["pending_count"], 0)
        with self.store.connection() as db:
            reference = db.execute("SELECT * FROM face_refs WHERE id=?", (row["reference_id"],)).fetchone()
            self.assertEqual(json.loads(reference["embedding"]), [1., 0., 0.])
            self.assertEqual(db.execute("SELECT status FROM face_matches WHERE image_id=? AND model_id=?",
                                        (image_id, self.model_id)).fetchone()[0], "confirmed")
            self.assertEqual(db.execute("SELECT model_id FROM images WHERE id=?", (image_id,)).fetchone()[0], unrelated)

    def test_group_photo_waits_for_exact_selected_face(self):
        image_id = self.image()
        self.analyzer.face_sets[image_id] = [fixtures.FACE, fixtures.OTHER_FACE]
        self.run_upload(image_id)
        row = self.current()
        self.assertEqual(row["status"], "needs_selection")
        self.assertEqual(self.count_refs(), 0)
        selected = row["faces"][1]
        pending = self.uploads.select(row["id"], self.model_id, selected["face_index"], face_key=selected["face_key"])
        self.assertEqual((pending["status"], pending["face_index"]), ("pending", 1))
        self.uploads.process(image_id, self.analyzer, self.analyzer.analyze(image_id))
        row = self.current()
        self.assertEqual((row["status"], row["face_index"]), ("enrolled", 1))
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT face_index FROM face_refs").fetchone()[0], 1)
            self.assertIsNone(db.execute("SELECT 1 FROM face_matches WHERE image_id=? AND face_index=0 AND status='confirmed'",
                                         (image_id,)).fetchone())

    def test_selection_rejects_wrong_key_wrong_scope_and_stale_snapshot(self):
        image_id = self.image()
        self.analyzer.face_sets[image_id] = [fixtures.FACE, fixtures.OTHER_FACE]
        self.run_upload(image_id)
        row = self.current()
        with self.assertRaisesRegex(ValueError, "changed"):
            self.uploads.select(row["id"], self.model_id, 0, "0" * 64)
        with self.assertRaisesRegex(ValueError, "not found"):
            self.uploads.select(row["id"], self.model(), 0, row["faces"][0]["face_key"])
        with self.store.connection() as db:
            db.execute("UPDATE images SET faces=? WHERE id=?", (json.dumps([fixtures.OTHER_FACE]), image_id))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.uploads.select(row["id"], self.model_id, 0, row["faces"][0]["face_key"])
        self.assertEqual(self.current()["status"], "needs_selection")
        self.assertEqual(self.count_refs(), 0)

    def test_fresh_redetection_inside_enroll_rejects_a_changed_crop_or_extra_face(self):
        for changed in ([fixtures.OTHER_FACE], [fixtures.FACE, fixtures.OTHER_FACE]):
            with self.subTest(faces=len(changed)):
                image_id = self.image()
                self.uploads.request(self.model_id, image_id)
                earlier = self.analyzer.analyze(image_id)
                self.analyzer.face_sets[image_id] = changed
                self.uploads.process(image_id, self.analyzer, earlier)
                self.assertEqual(self.current()["status"], "error")
                self.assertEqual(self.count_refs(), 0)

    def test_new_analysis_after_selection_requires_selection_again_if_geometry_changed(self):
        image_id = self.image()
        self.analyzer.face_sets[image_id] = [fixtures.FACE, fixtures.OTHER_FACE]
        self.run_upload(image_id)
        row = self.current()
        self.uploads.select(row["id"], self.model_id, 1, row["faces"][1]["face_key"])
        self.analyzer.face_sets[image_id] = [fixtures.OTHER_FACE, fixtures.FACE]
        self.uploads.process(image_id, self.analyzer, self.analyzer.analyze(image_id))
        changed = self.current()
        self.assertEqual(changed["status"], "needs_selection")
        self.assertIsNone(changed["face_index"])
        self.assertEqual(changed["faces"][1]["face_key"], face_key(fixtures.FACE))
        self.assertEqual(self.count_refs(), 0)

    def test_no_face_keeps_photo_and_can_be_retried(self):
        image_id = self.image()
        self.analyzer.face_sets[image_id] = []
        self.run_upload(image_id)
        row = self.current()
        self.assertEqual(row["status"], "no_face")
        self.assertEqual(row["faces"], [])
        self.assertEqual(self.count_refs(), 0)
        with self.store.connection() as db:
            self.assertIsNotNone(db.execute("SELECT id FROM images WHERE id=?", (image_id,)).fetchone())
        self.uploads.retry(row["id"], self.model_id)
        self.analyzer.face_sets[image_id] = [fixtures.FACE]
        self.uploads.process(image_id, self.analyzer, self.analyzer.analyze(image_id))
        self.assertEqual(self.current()["status"], "enrolled")

    def test_stored_faces_never_enroll_when_current_face_detection_failed_or_unavailable(self):
        for unavailable in (True, False):
            with self.subTest(unavailable=unavailable):
                image_id = self.image()
                self.analyzer.capability_overrides = {}
                self.analyzer.face_error = None
                self.analyzer.analyze(image_id)
                self.uploads.request(self.model_id, image_id)
                if unavailable:
                    self.analyzer.capability_overrides["faces"] = {"available": False, "error": "YuNet missing"}
                else:
                    self.analyzer.face_error = "Detector failed"
                result = self.analyzer.analyze(image_id)
                self.assertEqual(result["faces"], [fixtures.FACE])
                self.uploads.process(image_id, self.analyzer, result)
                self.assertEqual(self.current()["status"], "unavailable" if unavailable else "error")
                self.assertEqual(self.count_refs(), 0)

    def test_failed_analysis_result_is_persisted_as_error(self):
        image_id = self.image()
        self.uploads.request(self.model_id, image_id)
        self.uploads.process(image_id, self.analyzer, {"status": "error", "error": "Decoder failed", "engines": {"faces": "error"}})
        self.assertEqual((self.current()["status"], self.current()["error"]), ("error", "Decoder failed"))
        self.assertEqual(self.count_refs(), 0)

    def test_missing_embedding_engine_is_retryable_but_object_failure_does_not_block(self):
        image_id = self.image()
        self.analyzer.capability_overrides["face_matching"] = {"available": False, "error": "SFace missing"}
        self.run_upload(image_id)
        row = self.current()
        self.assertEqual(row["status"], "unavailable")
        self.assertIn("SFace", row["error"])
        self.assertEqual(self.count_refs(), 0)
        self.uploads.retry(row["id"], self.model_id)
        self.analyzer.capability_overrides = {"objects": {"available": False, "error": "Object model missing"}}
        result = self.analyzer.analyze(image_id)
        self.assertEqual(result["status"], "partial")
        self.uploads.process(image_id, self.analyzer, result)
        self.assertEqual(self.current()["status"], "enrolled")

    def test_duplicate_requests_and_processing_never_duplicate_reference(self):
        image_id = self.image()
        first = self.uploads.request(self.model_id, image_id)
        duplicate = self.uploads.request(self.model_id, image_id)
        self.assertEqual(first["id"], duplicate["id"])
        result = self.analyzer.analyze(image_id)
        self.uploads.process(image_id, self.analyzer, result)
        finished = self.current()
        self.assertEqual(self.uploads.request(self.model_id, image_id)["reference_id"], finished["reference_id"])
        self.assertEqual(self.uploads.retry(first["id"], self.model_id)["status"], "enrolled")
        self.assertEqual(self.uploads.process(image_id, self.analyzer, result)["processed"], 0)
        self.assertEqual(self.count_refs(), 1)
        with self.store.connection() as db:
            db.execute("UPDATE models SET name='Renamed model' WHERE id=?", (self.model_id,))
        self.assertEqual(self.current()["faces"][0]["label"], "Renamed model")

    def test_preexisting_reference_is_reported_without_reenrollment(self):
        image_id = self.image()
        reference = self.analyzer.enroll(self.model_id, image_id)
        upload = self.uploads.request(self.model_id, image_id)
        self.assertEqual((upload["status"], upload["reference_id"]), ("enrolled", reference["id"]))
        self.assertEqual(self.uploads.recover(), [])
        self.assertEqual(self.count_refs(), 1)

    def test_competing_approved_identity_is_checked_inside_write_transaction(self):
        for approval in ("reference", "confirmed_match"):
            for during_inference in (False, True):
                with self.subTest(approval=approval, during_inference=during_inference):
                    image_id = self.image()
                    other = self.model(name="Different model")
                    self.uploads.request(self.model_id, image_id)
                    result = self.analyzer.analyze(image_id)
                    def approve():
                        with self.store.connection() as db:
                            if approval == "reference":
                                db.execute("INSERT INTO face_refs(model_id,image_id,face_index,embedding,created_at) VALUES(?,?,0,'[1,0,0]',?)",
                                           (other, image_id, time.time()))
                            else:
                                db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,0,?,1,'confirmed')",
                                           (image_id, other))
                    if during_inference:
                        self.analyzer.before_embedding = approve
                    else:
                        approve()
                    self.uploads.process(image_id, self.analyzer, result)
                    self.assertEqual(self.current()["status"], "error")
                    self.assertIn("different model", self.current()["error"])
                    self.assertEqual(self.count_refs(), 0)

    def test_consent_revocation_during_inference_blocks_reference_write(self):
        image_id = self.image()
        self.uploads.request(self.model_id, image_id)
        result = self.analyzer.analyze(image_id)
        def revoke():
            with self.store.connection() as db:
                db.execute("UPDATE models SET consent=0 WHERE id=?", (self.model_id,))
        self.analyzer.before_embedding = revoke
        self.uploads.process(image_id, self.analyzer, result)
        self.assertEqual(self.count_refs(), 0)
        self.assertEqual(self.current()["status"], "error")
        self.assertIn("Consent", self.current()["error"])

    def test_deleted_intent_cannot_enroll_after_consent_regrant_and_new_request(self):
        image_id = self.image()
        old = self.uploads.request(self.model_id, image_id)
        result = self.analyzer.analyze(image_id)
        def revoke_and_regrant():
            with self.store.connection() as db:
                db.execute("UPDATE models SET consent=0 WHERE id=?", (self.model_id,))
                db.execute("DELETE FROM reference_uploads WHERE model_id=?", (self.model_id,))
            with self.store.connection() as db:
                db.execute("UPDATE models SET consent=1 WHERE id=?", (self.model_id,))
            replacement = self.uploads.request(self.model_id, image_id)
            # Even integer-ID reuse cannot make an old in-flight attempt valid.
            with self.store.connection() as db:
                db.execute("UPDATE reference_uploads SET id=?,status='processing' WHERE id=?", (old["id"], replacement["id"]))
        self.analyzer.before_embedding = revoke_and_regrant
        self.uploads.process(image_id, self.analyzer, result)
        self.assertEqual(self.count_refs(), 0)
        self.assertEqual(self.current()["status"], "processing")
        self.assertEqual(self.current()["error"], "")
        self.uploads.recover()
        self.uploads.process(image_id, self.analyzer, self.analyzer.analyze(image_id))
        self.assertEqual(self.count_refs(), 1)

    def test_restart_recovers_pending_images_once_and_invalidates_interrupted_attempt(self):
        first, second = self.image(), self.image()
        pending = self.uploads.request(self.model_id, first)
        self.uploads.request(self.model_id, second)
        self.uploads.request(self.model(name="Another model"), first)
        with self.store.connection() as db:
            db.execute("UPDATE reference_uploads SET status='processing' WHERE id=?", (pending["id"],))
            old_token = db.execute("SELECT request_token FROM reference_uploads WHERE id=?", (pending["id"],)).fetchone()[0]
        restarted = ReferenceUploads(Store(self.directory.name))
        self.assertEqual(restarted.recover(), [first, second])
        with self.store.connection() as db:
            changed = db.execute("SELECT status,request_token FROM reference_uploads WHERE id=?", (pending["id"],)).fetchone()
        self.assertEqual(changed["status"], "pending")
        self.assertNotEqual(changed["request_token"], old_token)
        self.assertEqual(restarted.list(self.model_id)["pending_count"], 2)

    def test_public_uploads_never_expose_embeddings_or_internal_tokens(self):
        image_id = self.image()
        private_face = {**fixtures.FACE, "embedding": [123456789.], "private_debug": "secret"}
        self.analyzer.face_sets[image_id] = [private_face]
        self.run_upload(image_id)
        response = json.dumps(self.uploads.list(self.model_id))
        for private in ("embedding", "request_token", "123456789", "private_debug", "secret"):
            self.assertNotIn(private, response)


if __name__ == "__main__":
    unittest.main()

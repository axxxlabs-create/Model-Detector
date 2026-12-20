"""Enrollment review exercises real SQLite state with an inference boundary fake."""

import json
from pathlib import Path
import tempfile
import time
import unittest

from imagedetector.db import Store
from imagedetector.enrollment import EnrollmentQueue, QUEUE_SCHEMA
from imagedetector.recognition import Analyzer


FACE = {"bbox": [10, 20, 50, 70], "confidence": .95,
        "landmarks": [[12, 25], [40, 25], [25, 35], [15, 55], [35, 55]]}
OTHER_FACE = {"bbox": [140, 20, 50, 70], "confidence": .94,
              "landmarks": [[142, 25], [170, 25], [155, 35], [145, 55], [165, 55]]}


class FixtureAnalyzer(Analyzer):
    def __init__(self, store):
        super().__init__(store)
        self.face_sets = {}
        self.vectors = {}

    def capabilities(self):
        return {"faces": {"available": True}, "objects": {"available": True},
                "face_matching": {"available": True},
                "model_paths": {"yunet_path": "fixture", "sface_path": "fixture",
                                "object_model_path": "fixture"}}

    def _pixels(self, image):
        return image["id"]

    def _load(self, name, path):
        return name

    def _detect_faces(self, pixels, engine):
        return self.face_sets.get(pixels, [FACE])

    def _embedding(self, pixels, face):
        return self.vectors.get((pixels, face["bbox"][0]), [1., 0., 0.])

    def _detect_objects(self, pixels, engine):
        return []


class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(self.directory.name)
        # Schema is supplied by the migration owner; this also permits a narrow
        # test before integration of the migration into Store.
        with self.store.connection() as db:
            db.executescript(QUEUE_SCHEMA)
            db.execute("CREATE TABLE IF NOT EXISTS model_images(model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE, image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE, created_at REAL NOT NULL, source TEXT NOT NULL DEFAULT '', PRIMARY KEY(model_id,image_id))")
        self.analyzer = FixtureAnalyzer(self.store)
        self.queue = EnrollmentQueue(self.store)

    def tearDown(self):
        self.directory.cleanup()

    def model(self, consent=True, name="Example model"):
        with self.store.connection() as db:
            return db.execute("INSERT INTO models(name,consent,created_at,updated_at) VALUES(?,?,?,?)", (name, int(consent), time.time(), time.time())).lastrowid

    def image(self, model_id=None):
        with self.store.connection() as db:
            count = db.execute("SELECT COUNT(*) FROM images").fetchone()[0] + 1
            image_id = db.execute("INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,mime,width,height,bytes,created_at) VALUES(?,?,?,?,?,'image/png',320,320,100,?)", (f"sha{count}", f"pixel{count}", "0", f"media/{count}.png", f"thumbs/{count}.jpg", time.time())).lastrowid
            if model_id is not None:
                db.execute("INSERT INTO model_images(model_id,image_id,created_at,source) VALUES(?,?,?,'test')", (model_id, image_id, time.time()))
            return image_id

    def enrolled(self, model_id=None):
        model_id = model_id or self.model()
        reference = self.image(model_id)
        self.analyzer.enroll(model_id, reference)
        return model_id, reference

    def candidate(self, model_id):
        image_id = self.image(model_id)
        self.analyzer.analyze(image_id)
        return image_id, next(item for item in self.queue.list(model_id)["candidates"] if item["image_id"] == image_id)

    def test_missing_collection_or_reference_does_not_queue(self):
        model_id, reference = self.enrolled()
        outside = self.image()
        self.analyzer.analyze(outside)
        no_refs = self.model()
        self.analyzer.analyze(self.image(no_refs))
        self.assertEqual(self.queue.list()["total"], 0)

    def test_queues_only_matching_collection_model_without_assigning_identity(self):
        model_id, reference = self.enrolled()
        other, unused = self.enrolled(self.model(name="Example model"))
        image_id, row = self.candidate(model_id)
        self.assertEqual(row["model_id"], model_id)
        self.assertEqual(row["reference_image_id"], reference)
        self.assertEqual(row["face"], FACE)
        self.assertNotIn("embedding", json.dumps(row))
        self.assertEqual(self.queue.list(other)["total"], 0)
        with self.store.connection() as db:
            self.assertIsNone(db.execute("SELECT model_id FROM images WHERE id=?", (image_id,)).fetchone()[0])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_refs").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_matches WHERE status='confirmed'").fetchone()[0], 0)

    def test_only_the_matching_face_in_group_is_enrolled(self):
        model_id, reference = self.enrolled()
        image_id = self.image(model_id)
        self.analyzer.face_sets[image_id] = [FACE, OTHER_FACE]
        self.analyzer.vectors[(image_id, 10)] = [0., 1., 0.]
        self.analyzer.analyze(image_id)
        row = self.queue.list()["candidates"][0]
        self.assertEqual(row["face_index"], 1)
        result = self.queue.review([row["id"]], "confirm")
        self.assertEqual(result["confirmed"], 1)
        with self.store.connection() as db:
            refs = db.execute("SELECT face_index FROM face_refs WHERE image_id=?", (image_id,)).fetchall()
            self.assertEqual([r[0] for r in refs], [1])

    def test_threshold_and_consent_are_required(self):
        model_id, reference = self.enrolled()
        image_id = self.image(model_id)
        self.store.set_setting("face_threshold", .9)
        self.analyzer.vectors[(image_id, 10)] = [.8, .6, 0.]
        self.analyzer.analyze(image_id)
        self.assertEqual(self.queue.list()["total"], 0)
        with self.store.connection() as db:
            db.execute("UPDATE models SET consent=0 WHERE id=?", (model_id,))
        self.analyzer.vectors[(image_id, 10)] = [1., 0., 0.]
        self.analyzer.analyze(image_id)
        self.assertEqual(self.queue.list()["total"], 0)

    def test_reanalysis_dedupes_and_rejection_survives_restart(self):
        model_id, reference = self.enrolled()
        image_id, row = self.candidate(model_id)
        self.analyzer.analyze(image_id)
        self.assertEqual(self.queue.list()["total"], 1)
        self.assertEqual(self.queue.list()["candidates"][0]["id"], row["id"])
        self.assertEqual(self.queue.review([row["id"]], "reject")["rejected"], 1)
        self.analyzer.analyze(image_id)
        restarted = EnrollmentQueue(Store(self.directory.name))
        self.assertEqual(restarted.list()["total"], 0)
        self.assertEqual(restarted.list(status="rejected")["total"], 1)

    def test_bulk_confirmation_is_idempotent_and_creates_reference_per_selected_face(self):
        model_id, reference = self.enrolled()
        first, a = self.candidate(model_id)
        second, b = self.candidate(model_id)
        result = self.queue.review([a["id"], b["id"], a["id"]], "confirm")
        self.assertEqual(result["confirmed"], 2)
        self.assertEqual(set(result["image_ids"]), {first, second})
        self.assertEqual(self.queue.review([a["id"], b["id"]], "confirm")["confirmed"], 0)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_refs WHERE model_id=?", (model_id,)).fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_matches WHERE status='confirmed'").fetchone()[0], 2)
        self.assertEqual(self.queue.list()["pending_count"], 0)

    def test_pending_embedding_is_not_a_matching_reference(self):
        model_id, reference = self.enrolled()
        self.store.set_setting("face_threshold", .7)
        first = self.image(model_id)
        self.analyzer.vectors[(first, 10)] = [.8, .6, 0.]
        self.analyzer.analyze(first)
        second = self.image(model_id)
        self.analyzer.vectors[(second, 10)] = [.28, .96, 0.]
        self.analyzer.analyze(second)
        self.assertEqual([r["image_id"] for r in self.queue.list()["candidates"]], [first])

    def test_changed_face_geometry_is_not_silently_confirmed(self):
        model_id, reference = self.enrolled()
        image_id, row = self.candidate(model_id)
        with self.store.connection() as db:
            db.execute("UPDATE images SET faces=? WHERE id=?", (json.dumps([OTHER_FACE]), image_id))
        result = self.queue.review([row["id"]], "confirm")
        self.assertEqual(result["confirmed"], 0)
        self.assertEqual(result["results"][0]["status"], "stale")

    def test_removed_reference_blocks_confirmation(self):
        model_id, reference = self.enrolled()
        image_id, row = self.candidate(model_id)
        with self.store.connection() as db:
            db.execute("DELETE FROM face_refs WHERE id=?", (row["reference_id"],))
        self.assertEqual(self.queue.review([row["id"]], "confirm")["confirmed"], 0)
        self.assertEqual(self.queue.list(status="stale")["total"], 1)

    def test_revoked_consent_and_removed_membership_block_confirmation(self):
        for mode in ("consent", "membership"):
            with self.subTest(mode=mode):
                model_id, reference = self.enrolled()
                image_id, row = self.candidate(model_id)
                with self.store.connection() as db:
                    if mode == "consent":
                        db.execute("UPDATE models SET consent=0 WHERE id=?", (model_id,))
                    else:
                        db.execute("DELETE FROM model_images WHERE model_id=? AND image_id=?", (model_id, image_id))
                self.assertEqual(self.queue.review([row["id"]], "confirm")["confirmed"], 0)

    def test_changed_engine_or_higher_threshold_requires_fresh_review(self):
        model_id, reference = self.enrolled()
        image_id, row = self.candidate(model_id)
        self.store.set_setting("sface_path", str(Path(self.directory.name) / "different.onnx"))
        self.assertEqual(self.queue.review([row["id"]], "confirm")["confirmed"], 0)
        self.store.set_setting("sface_path", "")
        self.store.set_setting("face_threshold", .7)
        other = self.image(model_id)
        self.analyzer.vectors[(other, 10)] = [.8, .6, 0.]
        self.analyzer.analyze(other)
        candidate = next(r for r in self.queue.list()["candidates"] if r["image_id"] == other)
        self.store.set_setting("face_threshold", .9)
        self.assertEqual(self.queue.review([candidate["id"]], "confirm")["confirmed"], 0)

    def test_manual_enrollment_satisfies_pending_candidate(self):
        model_id, reference = self.enrolled()
        image_id, row = self.candidate(model_id)
        self.analyzer.enroll(model_id, image_id)
        self.assertEqual(self.queue.list()["total"], 0)
        self.assertEqual(self.queue.list(status="confirmed")["total"], 1)

    def test_confirm_validation_failure_does_not_block_other_selected_candidates(self):
        model_id, reference = self.enrolled()
        first, a = self.candidate(model_id)
        second, b = self.candidate(model_id)
        with self.store.connection() as db:
            db.execute("UPDATE images SET faces='[]' WHERE id=?", (first,))
        result = self.queue.review([a["id"], b["id"]], "confirm")
        self.assertEqual(result["confirmed"], 1)
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["image_ids"], [second])

    def test_pagination_and_input_limits(self):
        model_id, reference = self.enrolled()
        self.candidate(model_id)
        self.candidate(model_id)
        result = self.queue.list(limit=1)
        self.assertEqual(result["total"], 2)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(len(self.queue.list(limit=1, offset=1)["candidates"]), 1)
        with self.assertRaises(ValueError):
            self.queue.review(list(range(1, 102)), "confirm")
        with self.assertRaises(ValueError):
            self.queue.review([True], "confirm")

    def test_face_already_enrolled_for_another_model_is_not_queued(self):
        first_model, reference = self.enrolled()
        second_model, second_reference = self.enrolled()
        with self.store.connection() as db:
            db.execute("INSERT INTO model_images(model_id,image_id,created_at,source) VALUES(?,?,?,'test')",
                       (second_model, reference, time.time()))
        self.analyzer.analyze(reference)
        self.assertEqual(self.queue.list(second_model)["total"], 0)

    def test_competing_reference_added_after_queueing_blocks_confirmation(self):
        model_id, reference = self.enrolled()
        image_id, row = self.candidate(model_id)
        other_model = self.model(name="Another model")
        self.analyzer.enroll(other_model, image_id)
        result = self.queue.review([row["id"]], "confirm")
        self.assertEqual(result["confirmed"], 0)
        self.assertEqual(result["results"][0]["status"], "stale")
        self.assertIn("different model", result["results"][0]["error"])
        with self.store.connection() as db:
            refs = db.execute("SELECT model_id FROM face_refs WHERE image_id=?", (image_id,)).fetchall()
            self.assertEqual([r[0] for r in refs], [other_model])

    def test_refresh_resolves_pending_without_listing_and_honors_model_scope(self):
        model_id, reference = self.enrolled()
        image_id, row = self.candidate(model_id)
        other, other_reference = self.enrolled()
        other_image, other_row = self.candidate(other)
        self.store.set_setting("sface_path", str(Path(self.directory.name) / "changed.onnx"))
        self.assertEqual(self.queue.refresh(model_id=model_id), 1)
        with self.store.connection() as db:
            rows = dict(db.execute("SELECT id,status FROM face_enrollment_queue"))
        self.assertEqual(rows[row["id"]], "stale")
        self.assertEqual(rows[other_row["id"]], "pending")
        self.assertEqual(self.queue.refresh(image_id=other_image), 1)


if __name__ == "__main__":
    unittest.main()

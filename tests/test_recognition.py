import hashlib
import io
import json
import math
import os
from pathlib import Path
import tempfile
import time
import unittest

from imagedetector.db import Store
from imagedetector.model_assets import download_asset, verify_asset
from imagedetector.recognition import Analyzer, cosine_similarity, decode_yolox


def add_image(store, suffix="1", faces=None):
    with store.connection() as db:
        result = db.execute(
            "INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,mime,width,height,bytes,created_at,faces) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("sha" + suffix, "pixels" + suffix, "0", f"media/{suffix}.png", f"thumbs/{suffix}.png",
             "image/png", 320, 320, 100, time.time(), json.dumps(faces or [])),
        )
        return result.lastrowid


def add_model(store, consent=True):
    with store.connection() as db:
        return db.execute("INSERT INTO models(name,consent,created_at,updated_at) VALUES(?,?,?,?)",
                          ("Test subject", int(consent), time.time(), time.time())).lastrowid


class DeterministicAnalyzer(Analyzer):
    """A fake inference boundary; storage, enrollment and matching remain real."""
    def capabilities(self):
        return {"faces": {"available": True}, "objects": {"available": True},
                "face_matching": {"available": True},
                "model_paths": {"yunet_path": "fixture", "sface_path": "fixture", "object_model_path": "fixture"}}

    def _pixels(self, image):
        return image["id"]

    def _load(self, name, path):
        return name

    def _detect_faces(self, pixels, engine):
        return [{"bbox": [10, 20, 50, 70], "confidence": 0.9,
                 "landmarks": [[12, 25], [40, 25], [25, 35], [15, 55], [35, 55]]}]

    def _embedding(self, pixels, face):
        return [1.0, 0.0, 0.0]

    def _detect_objects(self, pixels, engine):
        return [{"label": "person", "confidence": 0.9, "bbox": [0, 0, 100, 200]}]


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.directory.name))

    def tearDown(self):
        self.directory.cleanup()

    def test_missing_engines_are_unavailable_and_keep_existing_results(self):
        old_faces = [{"bbox": [1, 2, 3, 4], "confidence": 0.9, "landmarks": []}]
        image_id = add_image(self.store, faces=old_faces)
        analyzer = Analyzer(self.store)
        analyzer._runtime_checked = True
        analyzer._runtime_error = "OpenCV missing in deterministic fixture"
        result = analyzer.analyze(image_id)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["faces"], old_faces)
        self.assertEqual(result["engines"]["faces"], "unavailable")
        with self.store.connection() as db:
            row = db.execute("SELECT analysis_status,analysis_error FROM images WHERE id=?", (image_id,)).fetchone()
        self.assertEqual(row["analysis_status"], "unavailable")
        self.assertIn("OpenCV missing", row["analysis_error"])

    def test_consent_required_before_enrollment(self):
        image_id, model_id = add_image(self.store), add_model(self.store, consent=False)
        with self.assertRaisesRegex(ValueError, "consent"):
            DeterministicAnalyzer(self.store).enroll(model_id, image_id)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_refs").fetchone()[0], 0)

    def test_enrollment_is_idempotent_and_embedding_not_in_response(self):
        image_id, model_id = add_image(self.store), add_model(self.store)
        analyzer = DeterministicAnalyzer(self.store)
        first = analyzer.enroll(model_id, image_id)
        second = analyzer.enroll(model_id, image_id)
        self.assertEqual(first["id"], second["id"])
        self.assertNotIn("embedding", first)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_refs").fetchone()[0], 1)
        with self.assertRaisesRegex(ValueError, "does not exist"):
            analyzer.enroll(model_id, image_id, 1)

    def test_matches_are_suggestions_and_never_assign_model(self):
        reference_id, query_id = add_image(self.store, "ref"), add_image(self.store, "query")
        model_id = add_model(self.store)
        analyzer = DeterministicAnalyzer(self.store)
        analyzer.enroll(model_id, reference_id)
        matches = analyzer.match(query_id)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["status"], "suggested")
        self.assertAlmostEqual(matches[0]["score"], 1.0)
        with self.store.connection() as db:
            self.assertIsNone(db.execute("SELECT model_id FROM images WHERE id=?", (query_id,)).fetchone()[0])

    def test_rejected_match_is_not_resurrected_by_reanalysis(self):
        image_id, model_id = add_image(self.store), add_model(self.store)
        analyzer = DeterministicAnalyzer(self.store)
        analyzer.enroll(model_id, image_id)
        match = analyzer.match(image_id)[0]
        with self.store.connection() as db:
            db.execute("UPDATE face_matches SET status='rejected' WHERE id=?", (match["id"],))
        matches = analyzer.match(image_id)
        self.assertEqual(matches[0]["status"], "rejected")
        self.assertEqual(matches[0]["id"], match["id"])

    def test_revoked_consent_prevents_matching(self):
        image_id, model_id = add_image(self.store), add_model(self.store)
        analyzer = DeterministicAnalyzer(self.store)
        analyzer.enroll(model_id, image_id)
        analyzer.match(image_id)
        with self.store.connection() as db:
            db.execute("UPDATE models SET consent=0 WHERE id=?", (model_id,))
        self.assertEqual(analyzer.match(image_id), [])

    def test_manual_tags_survive_analysis(self):
        image_id = add_image(self.store)
        with self.store.connection() as db:
            db.execute("UPDATE images SET tags=? WHERE id=?", ('["manual tag"]', image_id))
        result = DeterministicAnalyzer(self.store).analyze(image_id)
        self.assertEqual(result["status"], "done")
        with self.store.connection() as db:
            row = db.execute("SELECT tags,objects FROM images WHERE id=?", (image_id,)).fetchone()
        self.assertEqual(json.loads(row["tags"]), ["manual tag"])
        self.assertEqual(json.loads(row["objects"])[0]["label"], "person")

    def test_one_missing_detector_is_reported_as_partial(self):
        class FaceOnlyAnalyzer(DeterministicAnalyzer):
            def capabilities(inner):
                result = super(FaceOnlyAnalyzer, inner).capabilities()
                result["objects"] = {"available": False, "error": "Object model missing"}
                return result
        result = FaceOnlyAnalyzer(self.store).analyze(add_image(self.store))
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["engines"]["faces"], "done")
        self.assertEqual(result["engines"]["objects"], "unavailable")

    def test_enrolled_references_and_missing_matching_engine_are_partial(self):
        image_id, model_id = add_image(self.store), add_model(self.store)
        DeterministicAnalyzer(self.store).enroll(model_id, image_id)
        class NoMatchingAnalyzer(DeterministicAnalyzer):
            def capabilities(inner):
                result = super(NoMatchingAnalyzer, inner).capabilities()
                result["face_matching"] = {"available": False, "error": "SFace missing"}
                return result
        result = NoMatchingAnalyzer(self.store).analyze(image_id)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["engines"]["face_matching"], "unavailable")
        self.assertIn("SFace missing", result["error"])

    def test_similarity_handles_invalid_and_orthogonal_embeddings(self):
        self.assertAlmostEqual(cosine_similarity([1, 2], [2, 4]), 1.0)
        self.assertAlmostEqual(cosine_similarity([1, 0], [0, 1]), 0.0)
        for a, b in (([], []), ([0, 0], [1, 1]), ([1], [1, 2]), ([float("nan")], [1])):
            with self.assertRaises(ValueError):
                cosine_similarity(a, b)

    def test_yolox_coordinates_classes_scores_and_classwise_nms(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy optional dependency is not installed")
        output = np.zeros((1, 8400, 85), dtype=np.float32)
        for index, xoffset, class_id, confidence in ((0, 2, 16, .9), (1, 1, 16, .7), (2, 0, 15, .8)):
            output[0, index, :5] = [xoffset, 2, math.log(4), math.log(4), confidence]
            output[0, index, 5 + class_id] = .9
        result = decode_yolox(output, .5, 100, 100, threshold=.4)
        self.assertEqual(len(result), 2)
        self.assertEqual({box["label"] for box in result}, {"dog", "cat"})
        self.assertEqual(result[0]["bbox"], [0.0, 0.0, 64.0, 64.0])
        self.assertAlmostEqual(result[0]["confidence"], .81, places=5)
        with self.assertRaisesRegex(ValueError, "shape"):
            decode_yolox(np.zeros((1, 10, 6)), 1, 100, 100)


class ModelAssetTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.target = Path(self.directory.name) / "model.onnx"
        self.payload = b"a verified fixture, not an ONNX model"
        self.asset = {"file": "fixture.onnx", "directory": "fixture", "size": len(self.payload),
                      "sha256": hashlib.sha256(self.payload).hexdigest()}

    def tearDown(self):
        self.directory.cleanup()

    def test_download_checks_digest_and_size(self):
        calls = []
        def opener(request, timeout):
            calls.append(request.full_url)
            return io.BytesIO(self.payload)
        download_asset(self.target, self.asset, opener=opener)
        self.assertEqual(verify_asset(self.target, self.asset), (True, "size and SHA-256 verified"))
        download_asset(self.target, self.asset, opener=opener)
        self.assertEqual(len(calls), 1, "valid cached models must not be downloaded again")

    def test_bad_download_preserves_old_model_and_cleans_partial_files(self):
        self.target.write_bytes(b"old file")
        with self.assertRaisesRegex(RuntimeError, "failed"):
            download_asset(self.target, self.asset, opener=lambda request, timeout: io.BytesIO(b"x" * len(self.payload)))
        self.assertEqual(self.target.read_bytes(), b"old file")
        self.assertEqual(list(self.target.parent.glob("*.part")), [])


@unittest.skipUnless(os.environ.get("IMAGEDETECTOR_TEST_MODEL_DIR") and
                     os.environ.get("IMAGEDETECTOR_TEST_FIXTURES"),
                     "Optional real-inference fixtures/models have not been configured")
class RuntimeRecognitionTests(unittest.TestCase):
    def test_real_face_similarity_and_known_object_fixture(self):
        """Exercise actual OpenCV inference; fixtures are never downloaded by tests."""
        from PIL import Image, ImageEnhance
        from imagedetector.model_assets import ASSETS
        from imagedetector.recognition import DEFAULT_FILES
        model_dir = Path(os.environ["IMAGEDETECTOR_TEST_MODEL_DIR"])
        fixture_dir = Path(os.environ["IMAGEDETECTOR_TEST_FIXTURES"])
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            for key, filename in DEFAULT_FILES.items():
                store.set_setting(key, str(model_dir / filename))
            for asset in ASSETS.values():
                self.assertTrue(verify_asset(model_dir / asset["file"], asset)[0])
            ids = {}
            for index, name in enumerate(("face.jpg", "objects.png", "face-query.png")):
                target = store.root / "media" / f"{index}.png"
                source = fixture_dir / ("face.jpg" if name == "face-query.png" else name)
                with Image.open(source) as opened:
                    pixels = opened.convert("RGB")
                    if name == "face-query.png":
                        pixels = ImageEnhance.Brightness(pixels).enhance(1.12)
                        pixels = ImageEnhance.Contrast(pixels).enhance(.90)
                    pixels.save(target)
                ids[name] = add_image(store, str(index))
            analyzer = Analyzer(store)
            caps = analyzer.capabilities()
            self.assertTrue(caps["faces"]["available"], caps["faces"].get("error"))
            self.assertTrue(caps["face_matching"]["available"], caps["face_matching"].get("error"))
            self.assertTrue(caps["objects"]["available"], caps["objects"].get("error"))
            face_result = analyzer.analyze(ids["face.jpg"])
            self.assertEqual(face_result["status"], "done", face_result["error"])
            self.assertGreaterEqual(len(face_result["faces"]), 1)
            object_result = analyzer.analyze(ids["objects.png"])
            self.assertEqual(object_result["status"], "done", object_result["error"])
            labels = {obj["label"] for obj in object_result["objects"]}
            self.assertTrue({"dog", "bicycle"}.issubset(labels), labels)
            model_id = add_model(store)
            analyzer.enroll(model_id, ids["face.jpg"])
            matches = analyzer.match(ids["face-query.png"])
            self.assertTrue(matches)
            self.assertEqual(matches[0]["model_id"], model_id)
            self.assertEqual(matches[0]["status"], "suggested")
            self.assertGreater(matches[0]["score"], .5)
            self.assertEqual(analyzer.match(ids["objects.png"]), [])


if __name__ == "__main__":
    unittest.main()

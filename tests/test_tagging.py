import concurrent.futures
import copy
import json
from pathlib import Path
import tempfile
import time
import unittest

from imagedetector.db import Store
from imagedetector.tagging import Tagger, DEFAULT_RULES, OBJECT_CATEGORIES
from imagedetector.recognition import COCO_LABELS


def detection(label="dog", confidence=.9, bbox=None):
    return {"label": label, "confidence": confidence, "bbox": [2, 3, 40, 50] if bbox is None else bbox}


def face(confidence=.9):
    return {"confidence": confidence, "bbox": [10, 10, 40, 40], "landmarks": []}


class TaggingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="image-detector-tags-")
        self.store = Store(Path(self.directory.name))
        self.tagger = Tagger(self.store)
        self.counter = 0

    def tearDown(self):
        self.directory.cleanup()

    def image(self, objects=(), faces=(), tags=(), model_id=None):
        self.counter += 1
        with self.store.connection() as db:
            return db.execute(
                "INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,mime,width,height,bytes,created_at,objects,faces,tags,model_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f"sha-{self.counter}", f"pixel-{self.counter}", "0", "media/test.png", "thumbs/test.png",
                 "image/png", 200, 200, 100, time.time(), json.dumps(objects), json.dumps(faces), json.dumps(tags), model_id),
            ).lastrowid

    def model(self, name="Alice", tags=()):
        with self.store.connection() as db:
            return db.execute("INSERT INTO models(name,tags,created_at,updated_at) VALUES(?,?,?,?)",
                              (name, json.dumps(tags), time.time(), time.time())).lastrowid

    def match(self, image_id, model_id, status="confirmed", face_index=0):
        with self.store.connection() as db:
            db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,?,?,?,?)",
                       (image_id, face_index, model_id, .99, status))

    def row(self, table, record_id):
        with self.store.connection() as db:
            return dict(db.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,)).fetchone())

    def test_confident_objects_faces_and_ontology_have_explanations(self):
        image_id = self.image(objects=[detection("dog"), detection("dog", .8), detection("car", .3)],
                              faces=[face(), face(.85), face(.1)], tags=["Manual label"])
        result = self.tagger.retag_image(image_id)
        self.assertEqual(set(result["auto_tags"]), {"object:dog", "category:animal", "content:face", "content:multiple-faces"})
        self.assertEqual(result["manual_tags"], ["Manual label"])
        self.assertEqual(result["evidence"]["object:dog"][0]["count"], 2)
        self.assertEqual(result["evidence"]["content:face"][0]["count"], 2)
        self.assertTrue(all(item["reason"] for items in result["evidence"].values() for item in items))
        row = self.row("images", image_id)
        self.assertEqual(json.loads(row["tags"]), ["Manual label"])
        self.assertGreater(row["auto_tagged_at"], 0)

    def test_all_shipped_classes_have_neutral_category_mapping(self):
        self.assertEqual(set(OBJECT_CATEGORIES), set(COCO_LABELS))

    def test_unknown_malformed_and_nonfinite_detections_are_ignored(self):
        malformed = [detection("unknown creature"), detection("dog", float("nan")),
                     detection("dog", float("inf")), detection("dog", 1.1), detection("dog", True),
                     detection("dog", "0.9"), detection("dog", .9, [0, 0, 0, 50]),
                     detection("dog", .9, [0, 0, 4]), {"label": "cat", "confidence": .9}, "dog", None]
        result = self.tagger.preview(self.image(objects=malformed, faces=[face(.2), {"confidence": .9}]))
        self.assertEqual(result["auto_tags"], [])
        self.assertEqual(result["evidence"], {})

    def test_stale_generated_tags_removed_without_touching_manual_tags(self):
        image_id = self.image(objects=[detection()], faces=[face()], tags=["object:dog", "Keep me"])
        self.tagger.retag_image(image_id)
        with self.store.connection() as db:
            db.execute("UPDATE images SET objects='[]',faces='[]' WHERE id=?", (image_id,))
        result = self.tagger.retag_image(image_id)
        self.assertEqual(result["auto_tags"], [])
        self.assertEqual(result["evidence"], {})
        self.assertEqual(json.loads(self.row("images", image_id)["tags"]), ["object:dog", "Keep me"])

    def test_only_confirmed_and_manually_assigned_models_contribute(self):
        assigned = self.model("Alice", ["Portrait", "Travel"])
        confirmed = self.model("Bob", ["Studio"])
        suggested = self.model("Charlie", ["Do not inherit"])
        rejected = self.model("Dana", ["Also not inherited"])
        image_id = self.image(model_id=assigned)
        self.match(image_id, assigned)
        self.match(image_id, confirmed)
        self.match(image_id, suggested, "suggested")
        self.match(image_id, rejected, "rejected")
        result = self.tagger.retag_image(image_id)
        self.assertEqual(set(result["auto_tags"]), {"model:alice", "model:bob", "profile:portrait", "profile:travel", "profile:studio"})
        self.assertEqual(len(result["evidence"]["model:alice"]), 1)
        self.assertEqual(result["evidence"]["model:alice"][0]["association"], "assigned+confirmed")

    def test_model_tag_changes_and_rename_replace_old_generated_tags(self):
        model_id = self.model("Alice", ["Old tag"])
        image_id = self.image(model_id=model_id)
        self.tagger.retag_image(image_id)
        with self.store.connection() as db:
            db.execute("UPDATE models SET name='New Name',tags=? WHERE id=?", ('["New tag"]', model_id))
        result = self.tagger.retag_image(image_id)
        self.assertEqual(set(result["auto_tags"]), {"model:new-name", "profile:new-tag"})
        self.assertNotIn("model:alice", result["evidence"])

    def test_rule_conditions_are_and_groups_with_or_inside_any_objects_and_model_tags(self):
        model_id = self.model(tags=["Portrait"])
        image_id = self.image(objects=[detection("dog"), detection("person"), detection("bicycle")],
                              faces=[face(), face()], model_id=model_id)
        rule = {"id": "custom", "name": "Review context", "enabled": True,
                "all_objects": ["dog", "person"], "any_objects": ["bicycle", "car"],
                "min_faces": 2, "model_tags": ["portrait", "studio"],
                "emit_tags": ["Context:Needs Review"]}
        config = {"rules": [rule]}
        positive = self.tagger.preview(image_id, config)
        self.assertIn("context:needs-review", positive["auto_tags"])
        self.assertEqual(positive["evidence"]["context:needs-review"][0]["rule_id"], "custom")
        for key, value in (("all_objects", ["cat"]), ("any_objects", ["car"]),
                           ("min_faces", 3), ("model_tags", ["unknown manual tag"])):
            changed = dict(rule, **{key: value})
            self.assertNotIn("context:needs-review", self.tagger.preview(image_id, {"rules": [changed]})["auto_tags"])
        disabled = dict(rule, enabled=False)
        self.assertNotIn("context:needs-review", self.tagger.preview(image_id, {"rules": [disabled]})["auto_tags"])

    def test_builtin_rules_describe_cooccurrence_without_activity_claims(self):
        image_id = self.image(objects=[detection("person"), detection("bicycle"), detection("dining table"), detection("pizza")])
        result = self.tagger.preview(image_id)
        self.assertIn("context:person-with-bicycle", result["auto_tags"])
        self.assertIn("context:table-with-food", result["auto_tags"])
        self.assertNotIn("cycling", " ".join(result["auto_tags"]))
        self.assertNotIn("eating", " ".join(result["auto_tags"]))
        self.assertIn("object:dining-table", result["auto_tags"])

    def test_preview_override_does_not_write_config_tags_or_timestamps(self):
        image_id = self.image(objects=[detection("dog", .7)], tags=["Manual"])
        self.tagger.retag_image(image_id)
        before_row = self.row("images", image_id)
        before_config = self.tagger.configuration()
        with self.store.connection() as db:
            before_settings = list(db.execute("SELECT key,value FROM settings ORDER BY key"))
        preview = self.tagger.preview(image_id, {"settings": {"min_confidence": .95}, "rules": []})
        self.assertEqual(preview["auto_tags"], [])
        self.assertEqual(self.row("images", image_id), before_row)
        self.assertEqual(self.tagger.configuration(), before_config)
        with self.store.connection() as db:
            self.assertEqual(list(db.execute("SELECT key,value FROM settings ORDER BY key")), before_settings)

    def test_model_summaries_use_distinct_images_and_both_thresholds(self):
        model_id = self.model(tags=["Manual model tag"])
        first = self.image(objects=[detection(), detection()], model_id=model_id)
        second = self.image(objects=[detection()])
        self.image(objects=[], model_id=model_id)
        self.match(first, model_id, face_index=0)
        self.match(first, model_id, face_index=1)
        self.match(second, model_id)
        ignored = self.image(objects=[detection()])
        self.match(ignored, model_id, "suggested")
        report = self.tagger.retag_models([model_id])["models"][0]
        self.assertEqual(report["total_images"], 3)
        reason = report["evidence"]["collection:object:dog"][0]
        self.assertEqual(reason["image_count"], 2)
        self.assertEqual(reason["total_images"], 3)
        self.assertAlmostEqual(reason["fraction"], 2 / 3, places=6)
        self.assertEqual(reason["image_ids"], [first, second])
        self.assertEqual(json.loads(self.row("models", model_id)["tags"]), ["Manual model tag"])
        self.tagger.configure({"settings": {"model_min_fraction": .67}})
        self.assertEqual(self.tagger.retag_models([model_id])["models"][0]["auto_tags"], [])
        self.tagger.configure({"settings": {"model_min_fraction": .3, "model_min_images": 3}})
        self.assertEqual(self.tagger.retag_models([model_id])["models"][0]["auto_tags"], [])

    def test_removing_association_refreshes_previously_linked_model_summary(self):
        self.tagger.configure({"settings": {"model_min_images": 1}})
        model_id = self.model()
        image_id = self.image(objects=[detection()], model_id=model_id)
        self.tagger.retag_image(image_id)
        self.assertIn("collection:object:dog", json.loads(self.row("models", model_id)["auto_tags"]))
        with self.store.connection() as db:
            db.execute("UPDATE images SET model_id=NULL WHERE id=?", (image_id,))
        self.tagger.retag_image(image_id)
        self.assertEqual(json.loads(self.row("models", model_id)["auto_tags"]), [])
        self.assertEqual(json.loads(self.row("models", model_id)["auto_tag_evidence"]), {})

    def test_auto_tag_feedback_loop_is_impossible_and_inheritance_can_be_disabled(self):
        model_id = self.model(tags=["Manual profile"])
        image_id = self.image(model_id=model_id)
        with self.store.connection() as db:
            db.execute("UPDATE models SET auto_tags=? WHERE id=?", ('["collection:object:dog"]', model_id))
            db.execute("UPDATE images SET auto_tags=? WHERE id=?", ('["object:dog"]', image_id))
        preview = self.tagger.preview(image_id)
        self.assertNotIn("object:dog", preview["auto_tags"])
        self.assertNotIn("profile:collection-object-dog", preview["auto_tags"])
        self.assertIn("profile:manual-profile", preview["auto_tags"])
        report = self.tagger.retag_models()["models"][0]
        self.assertEqual(report["auto_tags"], [])
        preview = self.tagger.preview(image_id, {"settings": {"inherit_model_tags": False}})
        self.assertEqual(preview["auto_tags"], ["model:alice"])

    def test_disabled_tagging_clears_generated_data_only(self):
        self.tagger.configure({"settings": {"model_min_images": 1}})
        model_id = self.model(tags=["Manual profile"])
        image_id = self.image(objects=[detection()], tags=["Manual image"], model_id=model_id)
        self.tagger.retag_image(image_id)
        self.tagger.configure({"settings": {"enabled": False}})
        result = self.tagger.retag_image(image_id)
        self.assertEqual(result["auto_tags"], [])
        self.assertEqual(result["evidence"], {})
        self.assertEqual(json.loads(self.row("images", image_id)["tags"]), ["Manual image"])
        self.assertEqual(json.loads(self.row("models", model_id)["tags"]), ["Manual profile"])
        self.assertEqual(json.loads(self.row("models", model_id)["auto_tags"]), [])

    def test_invalid_configuration_is_rejected_atomically(self):
        valid_rule = {"id": "test", "name": "Test", "all_objects": ["dog"], "emit_tags": ["custom:dog"]}
        invalid = [
            {"settings": {"unknown": 1}}, {"settings": {"enabled": "false"}},
            {"settings": {"min_confidence": float("nan")}}, {"settings": {"model_min_images": True}},
            {"settings": {"model_min_fraction": 1.1}}, {"settings": []}, {"rules": {}},
            {"rules": [dict(valid_rule, id="../bad")]}, {"rules": [dict(valid_rule, all_objects=["unicorn"])]},
            {"rules": [dict(valid_rule, all_objects=[], min_faces=0)]}, {"rules": [dict(valid_rule, emit_tags=[])]},
            {"rules": [dict(valid_rule, emit_tags=["a" * 81])]}, {"rules": [dict(valid_rule, emit_tags=["bad\nvalue"])]},
            {"rules": [dict(valid_rule, min_faces=1.5)]}, {"rules": [dict(valid_rule, enabled=1)]},
            {"rules": [valid_rule, valid_rule]}, {"rules": [dict(valid_rule, id=f"r-{i}") for i in range(51)]},
            {"rules": [dict(valid_rule, model_tags=[""])]}, {"unexpected": "value"},
        ]
        baseline = self.tagger.configuration()
        for config in invalid:
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    self.tagger.configure(config)
                self.assertEqual(self.tagger.configuration(), baseline)

    def test_tag_limit_determinism_and_shared_catalog_lock(self):
        rules = []
        for number in range(10):
            rules.append({"id": f"r-{number}", "all_objects": ["dog"],
                          "emit_tags": [f"custom:{number}-{index}" for index in range(20)]})
        self.tagger.configure({"rules": rules})
        image_id = self.image(objects=[detection()])
        second_tagger = Tagger(Store(self.store.root))
        self.assertIs(self.tagger._lock, second_tagger._lock)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: Tagger(self.store).retag_image(image_id), range(8)))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(len(results[0]["auto_tags"]), 100)
        self.assertEqual(results[0]["auto_tags"], sorted(results[0]["auto_tags"]))
        self.assertEqual(set(results[0]["auto_tags"]), set(results[0]["evidence"]))


if __name__ == "__main__":
    unittest.main()

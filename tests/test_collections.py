"""Model collections preserve shared media without asserting face identity."""
from concurrent.futures import ThreadPoolExecutor
import json
import time
import unittest

from imagedetector.media import MediaError, ingest_bytes
from test_crawler import CatalogCase, FakeFetcher, picture


class ModelCollectionsTests(CatalogCase):
    def model(self, name="Fixture model"):
        now = time.time()
        with self.store.connection() as db:
            return db.execute(
                "INSERT INTO models(name,created_at,updated_at) VALUES(?,?,?)",
                (name, now, now),
            ).lastrowid

    def model_job(self, model_id, **config):
        job_id, config = self.job(**config)
        with self.store.connection() as db:
            db.execute("UPDATE jobs SET model_id=? WHERE id=?", (model_id, job_id))
        return job_id, config

    def test_collection_union_is_distinct_and_excludes_unconfirmed_matches(self):
        from imagedetector.collections import (add_to_collection, collect_model_ids,
                                              image_in_collection, model_collection_ids)
        model_id = self.model()
        images = [ingest_bytes(self.store, picture(color=color))["image_id"]
                  for color in ("red", "blue", "green", "yellow", "purple", "orange")]
        with self.store.connection() as db:
            self.assertTrue(add_to_collection(db, model_id, images[0]))
            self.assertFalse(add_to_collection(db, model_id, images[0]))
            db.execute("UPDATE images SET model_id=? WHERE id=?", (model_id, images[1]))
            for image_id, status in zip(images[2:5], ("confirmed", "suggested", "rejected")):
                db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,0,?,.9,?)",
                           (image_id, model_id, status))
            db.execute("INSERT INTO face_refs(model_id,image_id,embedding,created_at) VALUES(?,?,?,?)",
                       (model_id, images[5], "[1,0,0]", time.time()))
            add_to_collection(db, model_id, images[1])
            self.assertEqual(model_collection_ids(db, model_id), [images[0], images[1], images[2], images[5]])
            self.assertTrue(image_in_collection(db, model_id, images[2]))
            self.assertFalse(image_in_collection(db, model_id, images[3]))
            self.assertEqual(collect_model_ids(db, images[1]), [model_id])

    def test_duplicate_shared_by_named_model_collections_without_identity_assignment(self):
        first_model, second_model = self.model("Same name"), self.model("Same name")
        first_job, config = self.model_job(first_model)
        second_job, other_config = self.model_job(second_model)
        first = ingest_bytes(self.store, picture(), job_id=first_job, config=config)
        second = ingest_bytes(self.store, picture(comment="new metadata"), job_id=second_job, config=other_config)
        again = ingest_bytes(self.store, picture(), job_id=second_job, config=other_config)
        self.assertEqual((first["status"], second["status"]), ("saved", "duplicate"))
        self.assertEqual(first["image_id"], second["image_id"])
        self.assertTrue(first["collection_added"])
        self.assertTrue(second["collection_added"])
        self.assertFalse(again["collection_added"])
        self.assertEqual(second["collection_model_id"], second_model)
        with self.store.connection() as db:
            rows = [tuple(row) for row in db.execute("SELECT model_id,image_id FROM model_images ORDER BY model_id")]
            self.assertEqual(rows, [(first_model, first["image_id"]), (second_model, first["image_id"])])
            image = db.execute("SELECT model_id,tags,auto_tags FROM images WHERE id=?", (first["image_id"],)).fetchone()
            self.assertIsNone(image["model_id"])
            self.assertEqual(json.loads(image["tags"]), [])
            self.assertFalse(any(tag.startswith(("model:", "profile:")) for tag in json.loads(image["auto_tags"])))
            db.execute("DELETE FROM jobs WHERE id IN (?,?)", (first_job, second_job))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM model_images").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 1)

    def test_manual_upload_adds_collection_once(self):
        model_id = self.model()
        first = ingest_bytes(self.store, picture(), model_id=model_id)
        second = ingest_bytes(self.store, picture(), model_id=model_id)
        self.assertTrue(first["collection_added"])
        self.assertFalse(second["collection_added"])
        self.assertEqual(second["collection_model_id"], model_id)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM model_images").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT source FROM model_images").fetchone()[0], "upload")

    def test_untargeted_ingestion_has_no_collection(self):
        first = ingest_bytes(self.store, picture())
        second = ingest_bytes(self.store, picture())
        for result in (first, second):
            self.assertFalse(result["collection_added"])
            self.assertIsNone(result["collection_model_id"])
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM model_images").fetchone()[0], 0)

    def test_invalid_model_and_conflicting_job_target_do_not_save_media(self):
        model_id = self.model()
        other_model = self.model()
        job_id, config = self.model_job(model_id)
        for invalid in (999999, True, 0, -1, "1", 2**63):
            with self.subTest(invalid=invalid), self.assertRaises(MediaError):
                ingest_bytes(self.store, picture(), model_id=invalid)
        with self.assertRaisesRegex(MediaError, "different model"):
            ingest_bytes(self.store, picture(), job_id=job_id, config=config, model_id=other_model)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM model_images").fetchone()[0], 0)
        self.assertEqual(list((self.store.root / "media").rglob("*.jpg")), [])

    def test_concurrent_duplicates_attach_each_collection_once(self):
        first_model, second_model = self.model(), self.model()
        targets = [first_model, second_model] * 3
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda model_id: ingest_bytes(self.store, picture(), model_id=model_id), targets))
        self.assertEqual(sum(result["status"] == "saved" for result in results), 1)
        self.assertEqual(sum(result["collection_added"] for result in results), 2)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM model_images").fetchone()[0], 2)

    def test_new_collection_duplicate_requeues_completed_analysis_task(self):
        image_id = ingest_bytes(self.store, picture())["image_id"]
        url = "https://photos.test/new-collection.png"
        model_id = self.model()
        job_id, config = self.model_job(model_id, analyze=True, seed_urls=[url])
        with self.store.connection() as db:
            now = time.time()
            db.execute("UPDATE images SET analysis_status='done' WHERE id=?", (image_id,))
            db.execute("INSERT INTO tasks(job_id,kind,url,payload,status,attempts,error,created_at,updated_at) "
                       "VALUES(?,'analyze',?,?,'done',3,'old error',?,?)",
                       (job_id, "image:" + str(image_id), json.dumps({"image_id": image_id}), now, now))
        analyzed = []
        crawler = self.crawler(fetcher=FakeFetcher({url: picture()}), analyzer=analyzed.append)
        crawler.seed_job(job_id)
        crawler.start()
        completed = self.wait_done(job_id)
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(analyzed, [image_id])
        with self.store.connection() as db:
            tasks = list(db.execute("SELECT status,attempts,error FROM tasks WHERE job_id=? AND kind='analyze'", (job_id,)))
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tuple(tasks[0]), ("done", 1, ""))

    def test_new_collection_duplicate_creates_analysis_task(self):
        image_id = ingest_bytes(self.store, picture())["image_id"]
        model_id = self.model()
        url = "https://photos.test/first-collection.png"
        job_id, _ = self.model_job(model_id, analyze=True, seed_urls=[url])
        analyzed = []
        crawler = self.crawler(fetcher=FakeFetcher({url: picture()}), analyzer=analyzed.append)
        crawler.seed_job(job_id)
        crawler.start()
        self.assertEqual(self.wait_done(job_id)["status"], "completed")
        self.assertEqual(analyzed, [image_id])
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_refs").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT model_id FROM model_images WHERE image_id=?", (image_id,)).fetchone()[0], model_id)

    def test_duplicate_already_collected_does_not_repeat_analysis(self):
        model_id = self.model()
        image_id = ingest_bytes(self.store, picture(), model_id=model_id)["image_id"]
        url = "https://photos.test/already-collected.png"
        job_id, _ = self.model_job(model_id, analyze=True, seed_urls=[url])
        analyzed = []
        crawler = self.crawler(fetcher=FakeFetcher({url: picture()}), analyzer=analyzed.append)
        crawler.seed_job(job_id)
        crawler.start()
        self.assertEqual(self.wait_done(job_id)["status"], "completed")
        self.assertEqual(analyzed, [])
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='analyze'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT image_id FROM model_images").fetchone()[0], image_id)

    def test_duplicate_collection_analysis_disabled_preserves_previous_analysis(self):
        image_id = ingest_bytes(self.store, picture())["image_id"]
        with self.store.connection() as db:
            db.execute("UPDATE images SET analysis_status='done' WHERE id=?", (image_id,))
        url = "https://photos.test/no-analysis.png"
        job_id, _ = self.model_job(self.model(), analyze=False, seed_urls=[url])
        crawler = self.crawler(fetcher=FakeFetcher({url: picture()}))
        crawler.seed_job(job_id)
        crawler.start()
        self.assertEqual(self.wait_done(job_id)["status"], "completed")
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT analysis_status FROM images WHERE id=?", (image_id,)).fetchone()[0], "done")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE kind='analyze'").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()

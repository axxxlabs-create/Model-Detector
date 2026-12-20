"""Upgrade actual historical catalog shapes and preserve user-owned content."""

import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

from imagedetector.db import Store


class MigrationTests(unittest.TestCase):
    @staticmethod
    def remove_v5_additions(db):
        for table in ("monitor_sources", "monitor_tasks", "monitor_findings", "monitor_runs", "monitor_profiles"):
            db.execute(f"DROP TABLE {table}")

    @staticmethod
    def remove_v4_additions(db):
        MigrationTests.remove_v5_additions(db)
        db.execute("DROP TABLE reference_uploads")
        db.execute("DROP TABLE model_create_requests")
        for column in ("phone_numbers", "email_addresses", "aliases", "social_accounts"):
            db.execute(f"ALTER TABLE models DROP COLUMN {column}")

    def test_v1_catalog_is_backed_up_and_upgraded_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            with store.connection() as db:
                model_id = db.execute("INSERT INTO models(name,notes,tags,consent,created_at,updated_at) VALUES('Sample subject','Keep this note','[\"manual\"]',1,?,?)", (time.time(), time.time())).lastrowid
                db.execute("INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,mime,width,height,bytes,created_at,model_id,tags) VALUES('originalhash','pixelhash','0000000000000000','media/keep.jpg','thumbs/keep.jpg','image/jpeg',640,480,123,?,?,'[\"curated\"]')", (time.time(), model_id))
                db.execute("INSERT INTO settings(key,value) VALUES('owner-note','\"keep me\"')")
                self.remove_v4_additions(db)
                # v1 lacked automatic-tag columns; create that real on-disk shape.
                for table in ("images", "models"):
                    for column in ("auto_tags", "auto_tag_evidence", "auto_tagged_at"):
                        db.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
                db.execute("DROP TABLE face_enrollment_queue")
                db.execute("DROP TABLE model_images")
                db.execute("DROP INDEX idx_jobs_model")
                db.execute("ALTER TABLE jobs DROP COLUMN model_id")
                db.execute("PRAGMA user_version=1")
            upgraded = Store(directory)
            with upgraded.connection() as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)
                image = db.execute("SELECT * FROM images").fetchone()
                self.assertEqual(json.loads(image["tags"]), ["curated"])
                self.assertEqual(json.loads(image["auto_tags"]), [])
                self.assertEqual(json.loads(image["auto_tag_evidence"]), {})
                self.assertEqual(image["model_id"], model_id)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("SELECT notes FROM models").fetchone()[0], "Keep this note")
            self.assertEqual(upgraded.setting("owner-note"), "keep me")
            backups = list((Path(directory) / "backups").glob("before-schema-5-*.sqlite3"))
            self.assertEqual(len(backups), 1)
            with sqlite3.connect(backups[0]) as old:
                self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertNotIn("auto_tags", [r[1] for r in old.execute("PRAGMA table_info(images)")])
                self.assertEqual(old.execute("SELECT tags FROM images").fetchone()[0], '["curated"]')
            Store(directory)
            self.assertEqual(len(list((Path(directory) / "backups").glob("before-schema-5-*.sqlite3"))), 1)

    def test_v2_upgrade_preserves_references_decisions_jobs_and_tags(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            now = time.time()
            with store.connection() as db:
                model_id = db.execute("INSERT INTO models(name,tags,auto_tags,consent,created_at,updated_at) VALUES('Existing model','[\"curated\"]','[\"collection:object:dog\"]',1,?,?)", (now, now)).lastrowid
                image_id = db.execute("INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,mime,width,height,bytes,created_at,model_id,tags,auto_tags) VALUES('sha','pixels','0000000000000000','media/keep.jpg','thumbs/keep.jpg','image/jpeg',640,480,123,?,?,'[\"manual\"]','[\"object:dog\"]')", (now, model_id)).lastrowid
                ref_id = db.execute("INSERT INTO face_refs(model_id,image_id,embedding,created_at) VALUES(?,?,?,?)", (model_id, image_id, '[1,0,0]', now)).lastrowid
                db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,0,?,1,'confirmed')", (image_id, model_id))
                job_id = db.execute("INSERT INTO jobs(name,query,status,created_at,updated_at) VALUES('Existing job','Existing query','paused',?,?)", (now, now)).lastrowid
                db.execute("INSERT INTO job_images VALUES(?,?)", (job_id, image_id))
                self.remove_v4_additions(db)
                db.execute("DROP TABLE face_enrollment_queue")
                db.execute("DROP TABLE model_images")
                db.execute("DROP INDEX idx_jobs_model")
                db.execute("ALTER TABLE jobs DROP COLUMN model_id")
                db.execute("PRAGMA user_version=2")
            upgraded = Store(directory)
            from imagedetector.collections import model_collection_ids
            with upgraded.connection() as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)
                self.assertEqual(db.execute("SELECT embedding FROM face_refs WHERE id=?", (ref_id,)).fetchone()[0], '[1,0,0]')
                self.assertEqual(db.execute("SELECT status FROM face_matches").fetchone()[0], 'confirmed')
                image = db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()
                self.assertEqual(json.loads(image["tags"]), ["manual"])
                self.assertEqual(json.loads(image["auto_tags"]), ["object:dog"])
                self.assertEqual(model_collection_ids(db, model_id), [image_id])
                job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
                self.assertEqual((job['name'], job['query'], job['status'], job['model_id']),
                                 ('Existing job', 'Existing query', 'paused', None))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM job_images").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM face_enrollment_queue").fetchone()[0], 0)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], 'ok')
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            backups = list((Path(directory) / 'backups').glob('before-schema-5-*.sqlite3'))
            self.assertEqual(len(backups), 1)
            with sqlite3.connect(backups[0]) as old:
                self.assertEqual(old.execute('PRAGMA user_version').fetchone()[0], 2)
                self.assertNotIn('model_id', {row[1] for row in old.execute('PRAGMA table_info(jobs)')})
            Store(directory)
            self.assertEqual(len(list((Path(directory) / 'backups').glob('before-schema-5-*.sqlite3'))), 1)

    def test_v3_upgrade_preserves_model_references_decisions_collections_jobs_and_queue(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            now = time.time()
            face = {"bbox": [10, 20, 50, 70], "confidence": .95,
                    "landmarks": [[12, 25], [40, 25], [25, 35], [15, 55], [35, 55]]}
            from imagedetector.enrollment import face_key
            with store.connection() as db:
                model_id = db.execute(
                    "INSERT INTO models(name,notes,tags,auto_tags,auto_tag_evidence,auto_tagged_at,consent,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,1,?,?)",
                    ("Existing model", "Keep notes and decisions", '["curated"]', '["collection:object:dog"]',
                     '{"collection:object:dog":[{"count":2}]}', now - 10, now - 100, now)).lastrowid
                image_ids = []
                for number in (1, 2):
                    image_ids.append(db.execute(
                        "INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,mime,width,height,bytes,created_at,faces,tags,auto_tags) "
                        "VALUES(?,?,?,?,?,'image/jpeg',640,480,123,?,?,?,?)",
                        (f"sha{number}", f"pixel{number}", "0000000000000000", f"media/keep{number}.jpg",
                         f"thumbs/keep{number}.jpg", now, json.dumps([face]), '["manual"]', '["object:dog"]')).lastrowid)
                reference_image, candidate_image = image_ids
                ref_id = db.execute(
                    "INSERT INTO face_refs(model_id,image_id,face_index,embedding,created_at) VALUES(?,?,0,'[1,0,0]',?)",
                    (model_id, reference_image, now)).lastrowid
                db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,0,?,1,'confirmed')",
                           (reference_image, model_id))
                db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,0,?,.93,'suggested')",
                           (candidate_image, model_id))
                job_id = db.execute(
                    "INSERT INTO jobs(name,query,model_id,status,config,created_at,updated_at) VALUES(?,?,?,'paused',?,?,?)",
                    ("Saved collection job", "Existing model portrait", model_id, '{"workers":2}', now, now)).lastrowid
                for image_id in image_ids:
                    db.execute("INSERT INTO model_images(model_id,image_id,created_at,source) VALUES(?,?,?,'job')",
                               (model_id, image_id, now))
                    db.execute("INSERT INTO job_images(job_id,image_id) VALUES(?,?)", (job_id, image_id))
                db.execute(
                    "INSERT INTO face_enrollment_queue(model_id,image_id,face_index,face_key,face_json,image_pixel_hash,"
                    "embedding,recognizer_key,score,reference_id,reference_embedding_hash,status,reason,created_at,updated_at) "
                    "VALUES(?,?,0,?,?,?,?,?,.93,?,?,'pending','Awaiting owner review',?,?)",
                    (model_id, candidate_image, face_key(face), json.dumps(face), "pixel2", "[1,0,0]",
                     "saved-v3-recognizer", ref_id, "saved-v3-reference-fingerprint", now, now))
                self.remove_v4_additions(db)
                db.execute("PRAGMA user_version=3")
                preserved_tables = ("models", "images", "face_refs", "face_matches", "model_images", "jobs",
                                    "job_images", "face_enrollment_queue")
                original = {table: [dict(row) for row in db.execute(f"SELECT * FROM {table}")]
                            for table in preserved_tables}
            upgraded = Store(directory)
            with upgraded.connection() as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)
                for table, expected_rows in original.items():
                    columns = ",".join(expected_rows[0])
                    self.assertEqual([dict(row) for row in db.execute(f"SELECT {columns} FROM {table}")], expected_rows, table)
                model = db.execute("SELECT phone_numbers,email_addresses,aliases,social_accounts FROM models WHERE id=?", (model_id,)).fetchone()
                self.assertEqual({name: json.loads(model[name]) for name in model.keys()},
                                 {"phone_numbers": [], "email_addresses": [], "aliases": [], "social_accounts": []})
                self.assertEqual(db.execute("SELECT COUNT(*) FROM reference_uploads").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM model_create_requests").fetchone()[0], 0)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            backups = list((Path(directory) / "backups").glob("before-schema-5-*.sqlite3"))
            self.assertEqual(len(backups), 1)
            with sqlite3.connect(backups[0]) as old:
                old.row_factory = sqlite3.Row
                self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 3)
                self.assertNotIn("reference_uploads", {row[0] for row in old.execute("SELECT name FROM sqlite_master WHERE type='table'")})
                self.assertNotIn("model_create_requests", {row[0] for row in old.execute("SELECT name FROM sqlite_master WHERE type='table'")})
                self.assertFalse({"phone_numbers", "email_addresses", "aliases", "social_accounts"} &
                                 {row[1] for row in old.execute("PRAGMA table_info(models)")})
                for table, expected_rows in original.items():
                    self.assertEqual([dict(row) for row in old.execute(f"SELECT * FROM {table}")], expected_rows, table)
            Store(directory)
            self.assertEqual(len(list((Path(directory) / "backups").glob("before-schema-5-*.sqlite3"))), 1)

    def test_v4_upgrade_preserves_contacts_social_accounts_uploads_and_creation_tokens(self):
        from imagedetector.reference_uploads import ReferenceUploads
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            now = time.time()
            with store.connection() as db:
                model_id = db.execute(
                    "INSERT INTO models(name,consent,created_at,updated_at,phone_numbers,email_addresses,aliases,social_accounts) "
                    "VALUES('Existing profile',1,?,?,?, ?,?,?)",
                    (now, now, '["+1 555 010 1234"]', '["model@example.com"]', '["Alternate name"]',
                     '[{"platform":"Instagram","username":"first"},{"platform":"Instagram","username":"second"}]')).lastrowid
                image_id = db.execute(
                    "INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,mime,width,height,bytes,created_at) "
                    "VALUES('sha-v4','pixels-v4','0','media/photo.png','thumbs/photo.jpg','image/png',320,320,123,?)", (now,)).lastrowid
                db.execute("INSERT INTO face_refs(model_id,image_id,face_index,embedding,created_at) VALUES(?,?,0,'[1,0,0]',?)", (model_id,image_id,now))
                db.execute("INSERT INTO model_create_requests(token,model_id,created_at) VALUES('existing-creation-token-12345',?,?)", (model_id,now))
                db.execute("INSERT INTO model_images(model_id,image_id,created_at,source) VALUES(?,?,?,'upload')", (model_id,image_id,now))
            ReferenceUploads(store).request(model_id,image_id)
            with store.connection() as db:
                self.remove_v5_additions(db)
                db.execute('PRAGMA user_version=4')
                old_rows = {table: [dict(row) for row in db.execute(f'SELECT * FROM {table}')]
                            for table in ('models','images','face_refs','model_create_requests','reference_uploads','model_images')}
            upgraded = Store(directory)
            with upgraded.connection() as db:
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],5)
                for table, expected in old_rows.items():
                    self.assertEqual([dict(row) for row in db.execute(f'SELECT * FROM {table}')], expected, table)
                for table in ('monitor_profiles','monitor_runs','monitor_tasks','monitor_findings','monitor_sources'):
                    self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],0)
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            backups = list((Path(directory)/'backups').glob('before-schema-5-*.sqlite3'))
            self.assertEqual(len(backups),1)
            with sqlite3.connect(backups[0]) as old:
                self.assertEqual(old.execute('PRAGMA user_version').fetchone()[0],4)
                self.assertNotIn('monitor_runs',{row[0] for row in old.execute("SELECT name FROM sqlite_master WHERE type='table'")})
            Store(directory)
            self.assertEqual(len(list((Path(directory)/'backups').glob('before-schema-5-*.sqlite3'))),1)

    def test_future_schema_is_refused_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            store.set_setting("keep", "present")
            with store.connection() as db:
                db.execute("PRAGMA user_version=999")
            with self.assertRaisesRegex(RuntimeError, "newer"):
                Store(directory)
            with sqlite3.connect(store.db_path) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 999)
                self.assertEqual(json.loads(db.execute("SELECT value FROM settings WHERE key='keep'").fetchone()[0]), "present")


if __name__ == "__main__":
    unittest.main()

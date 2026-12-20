"""Public HTTP integration tests: real server, auth, SQLite and media files.

No request in this suite reaches an external site. Collection workers are
stopped and model inference reports its real missing-capability state.
"""
from io import BytesIO
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from urllib.parse import quote

from PIL import Image

from imagedetector.auth import password_hash
from imagedetector.db import Store
from imagedetector.server import Application, Server


PASSWORD = "correct-horse-private-gallery"


def image_bytes(color):
    image = Image.new("RGB", (80, 60), color)
    for x in range(10, 45):
        image.putpixel((x, (x * 7) % 60), ((x * 3) % 255, (x * 11) % 255, 80))
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "data")
        self.store.set_setting("auth_password", password_hash(PASSWORD))
        self.app = Application(self.store, start_workers=False)
        self.server = Server(("127.0.0.1", 0), self.app)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.cookie = ""
        self.csrf = ""

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(3)
        self.app.close()
        for handler in self.store._logger.handlers[:]:
            handler.close()
            self.store._logger.removeHandler(handler)
        self.temp.cleanup()

    def request(self, method, path, data=None, *, raw=None, headers=None, authenticated=True, csrf=True):
        given = dict(headers or {})
        if authenticated and self.cookie:
            given.setdefault("Cookie", self.cookie)
        if method in ("POST", "PATCH", "DELETE"):
            given.setdefault("Origin", f"http://127.0.0.1:{self.port}")
            if authenticated and csrf and self.csrf:
                given.setdefault("X-CSRF-Token", self.csrf)
        if raw is not None:
            body = raw
        elif data is not None:
            body = json.dumps(data).encode()
            given.setdefault("Content-Type", "application/json")
        else:
            body = None
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            conn.request(method, path, body=body, headers=given)
            response = conn.getresponse()
            status, result_headers = response.status, {k.lower(): v for k, v in response.getheaders()}
            payload = response.read()
        finally:
            conn.close()
        if "set-cookie" in result_headers:
            self.cookie = result_headers["set-cookie"].split(";", 1)[0]
        result = json.loads(payload) if payload and result_headers.get("content-type", "").startswith("application/json") else payload
        return status, result, result_headers

    def login(self):
        status, result, headers = self.request("POST", "/api/login", {"password": PASSWORD}, authenticated=False)
        self.assertEqual(status, 200, result)
        self.csrf = result["csrf_token"]
        self.assertTrue(self.cookie)
        return headers

    def import_image(self, color="red", title="red bird"):
        status, result, _ = self.request("POST", "/api/import", raw=image_bytes(color),
                                         headers={"Content-Type": "image/png", "X-Filename": quote(title)})
        self.assertEqual(status, 201, result)
        end = time.monotonic() + 3
        while self.app.analysis_pending and time.monotonic() < end:
            time.sleep(0.01)
        self.assertFalse(self.app.analysis_pending)
        return result["image_id"]

    def create_job(self, **options):
        data = {"query": "red birds", "analyze": False, "min_width": 0, "min_height": 0}
        data.update(options)
        status, result, _ = self.request("POST", "/api/jobs", data)
        self.assertEqual(status, 201, result)
        return result["job"]

    def create_model(self, **options):
        data = {"name": "Subject One", "consent": True, "tags": ["portrait"]}
        data.update(options)
        status, result, _ = self.request("POST", "/api/models", data)
        self.assertEqual(status, 201, result)
        return result["model"]

    def test_auth_cookie_csrf_origin_host_and_logout(self):
        status, session, _ = self.request("GET", "/api/session", authenticated=False)
        self.assertEqual(status, 200)
        self.assertFalse(session["authenticated"])
        for path in ("/api/images", "/api/settings", "/media/1", "/thumb/1", "/api/export/catalog"):
            status, _, _ = self.request("GET", path, authenticated=False)
            self.assertEqual(status, 401, path)
        cookie_headers = self.login()
        self.assertIn("HttpOnly", cookie_headers["set-cookie"])
        self.assertIn("SameSite=Strict", cookie_headers["set-cookie"])
        status, _, _ = self.request("POST", "/api/models", {"name": "No token"}, csrf=False)
        self.assertEqual(status, 403)
        status, _, _ = self.request("POST", "/api/models", {"name": "Bad origin"}, headers={"Origin": "https://attacker.example"})
        self.assertEqual(status, 403)
        status, _, _ = self.request("POST", "/api/models", {"name": "Cross site"}, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(status, 403)
        status, _, _ = self.request("GET", "/api/health", headers={"Host": "attacker.example"})
        self.assertEqual(status, 403)
        status, result, _ = self.request("GET", "/api/models")
        self.assertEqual(status, 200)
        self.assertEqual(result["models"], [])
        status, _, _ = self.request("POST", "/api/logout", {})
        self.assertEqual(status, 200)
        status, _, _ = self.request("GET", "/api/images")
        self.assertEqual(status, 401)

    def test_login_rate_limit_and_setup_needed_are_explicit(self):
        for _ in range(8):
            status, _, _ = self.request("POST", "/api/login", {"password": "wrong"}, authenticated=False)
            self.assertEqual(status, 401)
        status, result, _ = self.request("POST", "/api/login", {"password": PASSWORD}, authenticated=False)
        self.assertEqual(status, 429)
        self.assertIn("10 minutes", result["error"])
        self.store.set_setting("auth_password", None)
        status, result, _ = self.request("POST", "/api/login", {"password": PASSWORD}, authenticated=False)
        self.assertEqual(status, 503)
        self.assertIn("setup", result["error"])

    def test_upload_actual_mime_metadata_json_and_duplicate(self):
        self.login()
        title = '<img src=x onerror="alert(1)">.jpg'
        image_id = self.import_image(title=title)
        status, result, headers = self.request("GET", f"/api/images/{image_id}")
        self.assertEqual(status, 200)
        self.assertEqual(result["image"]["title"], title)
        self.assertTrue(headers["content-type"].startswith("application/json"))
        self.assertEqual(headers["x-content-type-options"], "nosniff")
        self.assertIn("script-src 'self'", headers["content-security-policy"])
        self.assertNotIn("path", result["image"])
        self.assertNotIn("thumb_path", result["image"])
        status, raw, headers = self.request("GET", f"/media/{image_id}")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "image/jpeg")
        self.assertEqual(Image.open(BytesIO(raw)).format, "JPEG")
        status, _, _ = self.request("GET", f"/thumb/{image_id}")
        self.assertEqual(status, 200)
        status, duplicate, _ = self.request("POST", "/api/import", raw=image_bytes("red"), headers={"Content-Type": "image/jpeg"})
        self.assertEqual(status, 200)
        self.assertEqual(duplicate["status"], "duplicate")
        self.assertEqual(duplicate["image_id"], image_id)
        status, result, _ = self.request("POST", "/api/import", raw=b"<html>login wall</html>", headers={"Content-Type": "image/jpeg"})
        self.assertEqual(status, 400)
        self.assertIn("HTML", result["error"])
        status, _, _ = self.request("GET", "/media/../../catalog.sqlite3")
        self.assertEqual(status, 404)

    def test_job_create_edit_pause_resume_clone_cancel_delete_retains_media(self):
        self.login()
        job = self.create_job(workers=2)
        job_id = job["id"]
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["task_counts"], {"pending": 1})
        status, edited, _ = self.request("PATCH", f"/api/jobs/{job_id}", {"name": "Edited job", "config": {"workers": 1}})
        self.assertEqual(status, 200)
        self.assertEqual(edited["job"]["config"]["workers"], 1)
        self.assertEqual(edited["job"]["query"], "red birds")
        status, paused, _ = self.request("POST", f"/api/jobs/{job_id}/pause", {})
        self.assertEqual(status, 200)
        self.assertEqual(paused["job"]["status"], "paused")
        status, resumed, _ = self.request("POST", f"/api/jobs/{job_id}/resume", {})
        self.assertEqual(status, 200)
        self.assertEqual(resumed["job"]["status"], "queued")
        status, cloned, _ = self.request("POST", f"/api/jobs/{job_id}/clone", {})
        self.assertEqual(status, 201)
        self.assertNotEqual(cloned["job"]["id"], job_id)
        self.assertEqual(cloned["job"]["task_counts"], {"pending": 1})
        image_id = self.import_image()
        with self.store.connection() as db:
            db.execute("UPDATE images SET job_id=? WHERE id=?", (job_id, image_id))
        status, _, _ = self.request("DELETE", f"/api/jobs/{job_id}")
        self.assertEqual(status, 409)
        status, cancelled, _ = self.request("POST", f"/api/jobs/{job_id}/cancel", {})
        self.assertEqual(status, 200)
        self.assertEqual(cancelled["job"]["status"], "cancelled")
        status, _, _ = self.request("DELETE", f"/api/jobs/{job_id}")
        self.assertEqual(status, 200)
        status, image, _ = self.request("GET", f"/api/images/{image_id}")
        self.assertEqual(status, 200)
        self.assertIsNone(image["image"]["job_id"])
        status, _, _ = self.request("GET", f"/media/{image_id}")
        self.assertEqual(status, 200)

    def test_cross_job_duplicate_same_url_remains_visible_in_each_job(self):
        from imagedetector.media import ingest_bytes
        self.login()
        first_job = self.create_job()
        second_job = self.create_job()
        first = ingest_bytes(self.store, image_bytes("red"), title="Shared bird", source_url="https://images.test/shared.png", job_id=first_job["id"], config=first_job["config"])
        second = ingest_bytes(self.store, image_bytes("red"), title="Shared bird", source_url="https://images.test/shared.png", job_id=second_job["id"], config=second_job["config"])
        self.assertEqual(second["status"], "duplicate")
        for job in (first_job, second_job):
            status, result, _ = self.request("GET", f"/api/images?job_id={job['id']}")
            self.assertEqual(status, 200)
            self.assertEqual([x["id"] for x in result["images"]], [first["image_id"]])

    def test_job_retry_only_failed_tasks_and_edit_active_guard(self):
        self.login()
        job = self.create_job()
        job_id = job["id"]
        with self.store.connection() as db:
            db.execute("UPDATE tasks SET status='active' WHERE job_id=?", (job_id,))
        status, _, _ = self.request("PATCH", f"/api/jobs/{job_id}", {"name": "race"})
        self.assertEqual(status, 409)
        self.request("POST", f"/api/jobs/{job_id}/pause", {})
        status, _, _ = self.request("POST", f"/api/jobs/{job_id}/retry", {})
        self.assertEqual(status, 409)
        with self.store.connection() as db:
            db.execute("UPDATE tasks SET status='failed',attempts=3,error='HTTP 429' WHERE job_id=?", (job_id,))
            db.execute("INSERT INTO tasks(job_id,kind,url,status,created_at,updated_at) VALUES(?,'page','https://example.test/done','done',?,?)", (job_id, time.time(), time.time()))
            db.execute("UPDATE jobs SET failed=1 WHERE id=?", (job_id,))
        status, retried, _ = self.request("POST", f"/api/jobs/{job_id}/retry", {})
        self.assertEqual(status, 200)
        self.assertEqual(retried["job"]["failed"], 0)
        self.assertEqual(retried["job"]["task_counts"], {"done": 1, "pending": 1})
        status, tasks, _ = self.request("GET", f"/api/jobs/{job_id}/tasks?status=pending")
        self.assertEqual(status, 200)
        self.assertEqual(tasks["tasks"][0]["attempts"], 0)

    def test_model_consent_references_and_delete_cascade(self):
        self.login()
        image_id = self.import_image()
        model = self.create_model(consent=False)
        model_id = model["id"]
        status, result, _ = self.request("POST", f"/api/images/{image_id}/enroll", {"model_id": model_id})
        self.assertEqual(status, 400)
        self.assertIn("consent", result["error"].lower())
        status, _, _ = self.request("PATCH", f"/api/models/{model_id}", {"consent": True, "notes": "Enrolled references"})
        self.assertEqual(status, 200)
        # Fixture only for storage/API behavior; real embedding inference has its own suite.
        with self.store.connection() as db:
            db.execute("INSERT INTO face_refs(model_id,image_id,embedding,created_at) VALUES(?,?,?,?)", (model_id, image_id, "[1,0]", time.time()))
            db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score) VALUES(?,0,?,0.95)", (image_id, model_id))
        status, refs, _ = self.request("GET", f"/api/models/{model_id}/references")
        self.assertEqual(status, 200)
        self.assertEqual(len(refs["references"]), 1)
        self.assertNotIn("embedding", refs["references"][0])
        status, revoked, _ = self.request("PATCH", f"/api/models/{model_id}", {"consent": False})
        self.assertEqual(status, 200)
        self.assertEqual(revoked["model"]["reference_count"], 0)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM face_matches").fetchone()[0], 0)
        self.request("PATCH", f"/api/images/{image_id}", {"model_id": model_id})
        status, _, _ = self.request("DELETE", f"/api/models/{model_id}")
        self.assertEqual(status, 200)
        status, image, _ = self.request("GET", f"/api/images/{image_id}")
        self.assertEqual(status, 200)
        self.assertIsNone(image["image"]["model_id"])

    def test_relevance_feedback_filters_and_pagination(self):
        self.login()
        first = self.import_image("red", "red bird")
        second = self.import_image("blue", "blue bird")
        third = self.import_image("green", "wildlife")
        self.request("PATCH", f"/api/images/{first}", {"tags": ["bird", "park"]})
        self.request("POST", f"/api/images/{first}/feedback", {"value": 1})
        with self.store.connection() as db:
            db.execute("UPDATE images SET duplicate_of=NULL")
            db.execute("UPDATE images SET objects=?,faces=? WHERE id=?", (json.dumps([{"label": "bird", "confidence": .9, "bbox": [0, 0, 20, 20]}]), json.dumps([{"bbox": [0, 0, 10, 10]}]), third))
        status, found, _ = self.request("GET", "/api/images?q=bird&limit=2")
        self.assertEqual(status, 200)
        self.assertEqual(found["total"], 3)
        self.assertEqual(found["pages"], 2)
        self.assertEqual(found["images"][0]["id"], first)
        self.assertIn("Marked relevant", found["images"][0]["relevance_reasons"])
        status, page_two, _ = self.request("GET", "/api/images?q=bird&limit=2&page=2")
        self.assertEqual(status, 200)
        self.assertEqual(len(page_two["images"]), 1)
        status, filtered, _ = self.request("GET", "/api/images?object=bird&has_face=1")
        self.assertEqual(status, 200)
        self.assertEqual([x["id"] for x in filtered["images"]], [third])
        with self.store.connection() as db:
            db.execute("UPDATE images SET duplicate_of=? WHERE id=?", (first, second))
        status, duplicates, _ = self.request("GET", "/api/images?duplicates=only")
        self.assertEqual(status, 200)
        self.assertEqual([x["id"] for x in duplicates["images"]], [second])
        status, none, _ = self.request("GET", "/api/images?q=no-matching-phrase")
        self.assertEqual(status, 200)
        self.assertEqual(none["total"], 0)

    def test_logs_resources_backup_and_export_are_real(self):
        self.login()
        image_id = self.import_image()
        self.store.log("ERROR", "fixture error", details={"step": "download"})
        self.app.resources.sample()
        status, logs, _ = self.request("GET", "/api/logs?level=ERROR")
        self.assertEqual(status, 200)
        self.assertEqual(logs["logs"][-1]["message"], "fixture error")
        status, next_logs, _ = self.request("GET", f"/api/logs?after={logs['last_id']}&level=ERROR")
        self.assertEqual(status, 200)
        self.assertEqual(next_logs["logs"], [])
        status, resources, _ = self.request("GET", "/api/resources")
        self.assertEqual(status, 200)
        self.assertGreater(resources["current"]["disk"], 0)
        self.assertEqual(len(resources["history"]), 1)
        status, overview, _ = self.request("GET", "/api/overview")
        self.assertEqual(status, 200)
        self.assertEqual(overview["counts"]["images"], 1)
        self.assertGreaterEqual(overview["counts"]["errors"], 1)
        status, backup, _ = self.request("POST", "/api/backup", {})
        self.assertEqual(status, 200)
        status, data, _ = self.request("GET", backup["download_url"])
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"SQLite format 3\0"))
        restored = Path(self.temp.name) / "verify.sqlite3"
        restored.write_bytes(data)
        with sqlite3.connect(restored) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 1)
        status, exported, headers = self.request("GET", "/api/export/catalog")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["content-disposition"])
        self.assertEqual(exported["images"][0]["id"], image_id)
        self.assertNotIn("auth_password", json.dumps(exported))
        self.assertNotIn("embedding", json.dumps(exported))

    def test_invalid_settings_queries_and_job_inputs_are_rejected(self):
        self.login()
        for payload in ({"query": "birds", "workers": 0}, {"query": "birds", "workers": True},
                        {"query": "birds", "per_host_delay": float("nan")}, {"query": "birds", "evil": "value"},
                        {"query": "birds", "seed_urls": ["file:///etc/passwd"]}, {"query": "birds", "config": []}, {}):
            status, _, _ = self.request("POST", "/api/jobs", payload)
            self.assertEqual(status, 400, payload)
        status, jobs, _ = self.request("GET", "/api/jobs")
        self.assertEqual(status, 200)
        self.assertEqual(jobs["jobs"], [])
        for path in ("/api/images?min_width=-1", "/api/images?limit=0", "/api/images?sort=invalid", "/api/images?job_id=1%20OR%201=1"):
            status, _, _ = self.request("GET", path)
            self.assertEqual(status, 400, path)
        status, _, _ = self.request("PATCH", "/api/settings", {"auth_password": "change"})
        self.assertEqual(status, 400)
        status, _, _ = self.request("PATCH", "/api/settings", {"face_threshold": 1.5})
        self.assertEqual(status, 400)
        status, settings, _ = self.request("PATCH", "/api/settings", {"face_threshold": .6})
        self.assertEqual(status, 200)
        self.assertEqual(settings["settings"]["face_threshold"], .6)
        self.assertNotIn("auth_password", settings["settings"])


if __name__ == "__main__":
    unittest.main()

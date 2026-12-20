"""Private web application and API. No web framework, CDN or shell job execution."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import mimetypes
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
import traceback
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .auth import Auth
from .config import boolean, integer, job_config, model_contacts, number, string_list, text
from .db import ResourceSampler, Store
from .collections import COLLECTION_IDS_SQL, collect_model_ids, model_collection_ids
from .enrollment import EnrollmentQueue
from .face_labels import named_faces
from .ranking import decode, relevance
from .reference_uploads import ReferenceUploads


class APIError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Application:
    def __init__(self, store, start_workers=True, crawler=None, analyzer=None):
        from .crawler import Crawler
        from .recognition import Analyzer
        from .tagging import Tagger
        from .monitoring import Monitoring
        self.store = store
        self.auth = Auth(store)
        self.analyzer = analyzer or Analyzer(store)
        self.enrollment = EnrollmentQueue(store)
        self.reference_uploads = ReferenceUploads(store)
        self.monitoring = Monitoring(store)
        self.tagger = Tagger(store)
        self.tagging_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="auto-tagging")
        self.tagging_lock = threading.RLock()
        self.tagging_repeat = False
        self.tagging_status = store.setting("tagging_rebuild_status", {})
        self.tagging_status = {"running": False, "processed": 0, "total": 0, "failed": 0,
                               "last_error": "", **self.tagging_status}
        if self.tagging_status["running"]:
            self.tagging_status.update(running=False, last_error="Retagging was interrupted; start a rebuild to finish.")
            store.set_setting("tagging_rebuild_status", self.tagging_status)
        self.analysis_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis")
        self.analysis_pending = set()
        self.analysis_repeat = set()
        self.analysis_lock = threading.Lock()
        self.closing = False
        self.crawler = crawler or Crawler(store, analyzer=self.queue_analysis)
        self.resources = ResourceSampler(store)
        # The CLI starts workers after constructing this object. Persist recovery
        # in image status so both startup paths see interrupted upload intents.
        recovered = self.reference_uploads.recover()
        if recovered:
            with store.connection() as db:
                db.executemany("UPDATE images SET analysis_status='queued' WHERE id=?", [(image_id,) for image_id in recovered])
        if start_workers:
            self.crawler.start()
            self.resources.start()
            self.monitoring.start()
            # Interrupted analysis is safe to repeat; unavailable engines wait for manual retry.
            with store.connection() as db:
                ids = [r[0] for r in db.execute("SELECT id FROM images WHERE analysis_status IN ('pending','queued','analyzing')")]
            for image_id in ids:
                self.queue_analysis(image_id)

    def close(self):
        with self.analysis_lock:
            self.closing = True
        self.crawler.stop()
        self.resources.stop()
        self.monitoring.stop()
        self.analysis_pool.shutdown(wait=True, cancel_futures=True)
        self.tagging_pool.shutdown(wait=True, cancel_futures=True)

    def queue_analysis(self, image_id):
        with self.analysis_lock:
            if self.closing:
                return {"queued": False}
            if image_id in self.analysis_pending:
                # Membership/references may change after matching finished but
                # before tagging finishes. Coalesce requests into one rerun.
                queued = image_id not in self.analysis_repeat
                self.analysis_repeat.add(image_id)
                return {"queued": queued, "repeat": True}
            self.analysis_pending.add(image_id)
            try:
                self._submit_analysis_locked(image_id)
            except Exception:
                self.analysis_pending.discard(image_id)
                raise
        return {"queued": True}

    def _submit_analysis_locked(self, image_id):
        with self.store.connection() as db:
            db.execute("UPDATE images SET analysis_status='queued' WHERE id=?", (image_id,))
        self.analysis_pool.submit(self._analyze, image_id)

    def _analyze(self, image_id):
        try:
            try:
                result = self.analyzer.analyze(image_id)
            except Exception as exc:
                self.store.log("ERROR", f"Analysis failed for image {image_id}", details=traceback.format_exc())
                with self.store.connection() as db:
                    db.execute("UPDATE images SET analysis_status='error',analysis_error=? WHERE id=?", (str(exc)[:2000], image_id))
                result = {"status": "error", "error": str(exc), "engines": {"faces": "error"}}
            try:
                processed = self.reference_uploads.process(image_id, self.analyzer, result)
                for model_id in processed["enrolled_model_ids"]:
                    self._scan_after_reference_upload(model_id, image_id)
            except Exception:
                self.store.log("ERROR", f"Reference upload processing failed for image {image_id}", details=traceback.format_exc())
            try:
                self.tagger.retag_image(image_id)
            except Exception:
                self.store.log("ERROR", f"Automatic tagging failed after analysis of image {image_id}", details=traceback.format_exc())
        finally:
            with self.analysis_lock:
                repeat = image_id in self.analysis_repeat and not self.closing
                self.analysis_repeat.discard(image_id)
                if repeat:
                    try:
                        self._submit_analysis_locked(image_id)
                    except Exception:
                        self.analysis_pending.discard(image_id)
                        raise
                else:
                    self.analysis_pending.discard(image_id)

    def _scan_after_reference_upload(self, model_id, source_image_id):
        with self.store.connection() as db:
            # Uploaded references are already being handled by their own intents;
            # scan ordinary collection images for reviewable matching candidates.
            excluded = {r[0] for r in db.execute(
                "SELECT image_id FROM reference_uploads WHERE model_id=? UNION SELECT image_id FROM face_refs WHERE model_id=?",
                (model_id, model_id))}
            ids = model_collection_ids(db, model_id)
        for image_id in ids:
            if image_id != source_image_id and image_id not in excluded:
                self.queue_analysis(image_id)

    def tag_status(self):
        with self.tagging_lock:
            return dict(self.tagging_status)

    def start_retagging(self):
        with self.tagging_lock:
            if self.closing:
                raise APIError("The server is shutting down", 503)
            if self.tagging_status["running"]:
                return self.tag_status()
            with self.store.connection() as db:
                ids = [r[0] for r in db.execute("SELECT id FROM images ORDER BY id")]
            self.tagging_status = {"running": True, "processed": 0, "total": len(ids),
                                   "failed": 0, "last_error": "", "started_at": time.time(), "finished_at": None}
            self.store.set_setting("tagging_rebuild_status", self.tagging_status)
            self.tagging_pool.submit(self._retag_all, ids)
            return self.tag_status()

    def _retag_all(self, ids):
        self.store.log("INFO", f"Automatic tag rebuild started for {len(ids)} images")
        try:
            for image_id in ids:
                if self.closing:
                    with self.tagging_lock:
                        self.tagging_status["last_error"] = "Retagging was interrupted; start a rebuild to finish."
                    break
                try:
                    self.tagger.retag_image(image_id, refresh_models=False)
                except Exception as exc:
                    self.store.log("ERROR", f"Automatic tagging failed for image {image_id}", details=str(exc))
                    with self.tagging_lock:
                        self.tagging_status["failed"] += 1
                        self.tagging_status["last_error"] = str(exc)[:2000]
                with self.tagging_lock:
                    self.tagging_status["processed"] += 1
                    if self.tagging_status["processed"] % 10 == 0:
                        self.store.set_setting("tagging_rebuild_status", self.tagging_status)
            self.tagger.retag_models()
        except Exception as exc:
            self.store.log("ERROR", "Automatic tag rebuild failed", details=traceback.format_exc())
            with self.tagging_lock:
                self.tagging_status["failed"] += 1
                self.tagging_status["last_error"] = str(exc)[:2000]
        finally:
            with self.tagging_lock:
                self.tagging_status.update(running=False, finished_at=time.time())
                self.store.set_setting("tagging_rebuild_status", self.tagging_status)
                completed = dict(self.tagging_status)
                if self.tagging_repeat and not self.closing:
                    self.tagging_repeat = False
                    self.start_retagging()
            self.store.log("INFO", "Automatic tag rebuild finished", details=completed)

    def refresh_tags(self, image_ids):
        ids = sorted(set(image_ids))
        if len(ids) > 25:
            # Changes to a large subject stay responsive; the tagging page exposes progress.
            with self.tagging_lock:
                if self.tagging_status["running"]:
                    self.tagging_repeat = True
                else:
                    self.start_retagging()
            return
        for image_id in ids:
            self.tagger.retag_image(image_id)

    def model_image_ids(self, model_id):
        with self.store.connection() as db:
            return [r[0] for r in db.execute("SELECT id FROM images WHERE model_id=? OR id IN (SELECT image_id FROM face_matches WHERE model_id=? AND status='confirmed')", (model_id, model_id))]

    def scan_collection(self, model_id, exclude_image_id=None):
        self.model(model_id)
        with self.store.connection() as db:
            ids = model_collection_ids(db, model_id)
        queued = sum(bool(self.queue_analysis(image_id)["queued"])
                     for image_id in ids if image_id != exclude_image_id)
        self.store.log("INFO", f"Queued analysis of {queued} images in model collection {model_id}")
        return {"queued": queued, "model_id": model_id}

    def job(self, job_id):
        with self.store.connection() as db:
            row = db.execute("SELECT j.*,m.name AS model_name FROM jobs j LEFT JOIN models m ON m.id=j.model_id WHERE j.id=?", (job_id,)).fetchone()
            if row is None:
                raise APIError("Job not found", 404)
            result = dict(row)
            result["config"] = json.loads(result["config"])
            result["task_counts"] = {r[0]: r[1] for r in db.execute("SELECT status,COUNT(*) FROM tasks WHERE job_id=? GROUP BY status", (job_id,))}
        return result

    def image(self, image_id):
        with self.store.connection() as db:
            row = db.execute("SELECT images.*,models.name AS model_name FROM images LEFT JOIN models ON models.id=images.model_id WHERE images.id=?", (image_id,)).fetchone()
        if row is None:
            raise APIError("Image not found", 404)
        return self.decorate_image(row)

    def decorate_image(self, row, query="", db=None):
        image = decode(row)
        image["score"], image["relevance_reasons"], _ = relevance(image, query)
        image["thumb_url"] = f"/thumb/{image['id']}"
        image["image_url"] = f"/media/{image['id']}"
        if db is None:
            with self.store.connection() as conn:
                image["matches"] = [dict(r) for r in conn.execute("SELECT f.id,f.model_id,m.name AS model_name,f.score,f.status,f.face_index FROM face_matches f JOIN models m ON m.id=f.model_id WHERE f.image_id=? ORDER BY f.score DESC", (image["id"],))]
                image["collections"] = self.image_collections(conn, image["id"])
                image["faces"] = named_faces(conn, image, image["matches"])
        else:
            image["matches"] = [dict(r) for r in db.execute("SELECT f.id,f.model_id,m.name AS model_name,f.score,f.status,f.face_index FROM face_matches f JOIN models m ON m.id=f.model_id WHERE f.image_id=? ORDER BY f.score DESC", (image["id"],))]
            image["collections"] = self.image_collections(db, image["id"])
            image["faces"] = named_faces(db, image, image["matches"])
        # Managed paths and biometric embeddings are never part of the browser contract.
        image.pop("path", None)
        image.pop("thumb_path", None)
        return image

    @staticmethod
    def image_collections(db, image_id):
        ids = collect_model_ids(db, image_id)
        if not ids:
            return []
        return [dict(row) for row in db.execute(
            "SELECT id,name FROM models WHERE id IN (" + ",".join("?" for _ in ids) + ") ORDER BY name,id", ids)]

    def model(self, model_id):
        with self.store.connection() as db:
            row = db.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
            if row is None:
                raise APIError("Model not found", 404)
            result = dict(row)
            result["tags"] = json.loads(result["tags"])
            for field in ("phone_numbers", "email_addresses", "aliases", "social_accounts"):
                result[field] = json.loads(result[field])
            result["auto_tags"] = json.loads(result["auto_tags"])
            result["auto_tag_evidence"] = json.loads(result["auto_tag_evidence"])
            result["consent"] = bool(result["consent"])
            result["reference_count"] = db.execute("SELECT COUNT(*) FROM face_refs WHERE model_id=?", (model_id,)).fetchone()[0]
            result["confirmed_image_count"] = db.execute("SELECT COUNT(*) FROM images WHERE model_id=? OR id IN (SELECT image_id FROM face_matches WHERE model_id=? AND status='confirmed')", (model_id, model_id)).fetchone()[0]
            result["collection_count"] = len(model_collection_ids(db, model_id))
            result["image_count"] = result["collection_count"]
            result["collection_name"] = result["default_query"] = result["name"]
            result["pending_enrollment_count"] = db.execute("SELECT COUNT(*) FROM face_enrollment_queue WHERE model_id=? AND status='pending'", (model_id,)).fetchone()[0]
            result["pending_reference_upload_count"] = db.execute("SELECT COUNT(*) FROM reference_uploads WHERE model_id=? AND status IN ('pending','processing','needs_selection')", (model_id,)).fetchone()[0]
        return result

    def settings(self):
        keys = ("yunet_path", "sface_path", "object_model_path", "face_threshold", "object_threshold")
        settings = {key: self.store.setting(key, .5 if key == "face_threshold" else .4 if key == "object_threshold" else "") for key in keys}
        return {"settings": settings, "capabilities": self.analyzer.capabilities(), "data_dir": str(self.store.root)}

    def monitoring_providers(self):
        keys = self.store.setting("monitor_provider_keys", {})
        return {"serpapi_configured": bool(keys.get("serpapi_key")),
                "brave_configured": bool(keys.get("brave_key")),
                "engines": self.monitoring.registry.catalog()}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, address, app, allowed_hosts=()):
        self.app = app
        self.bound_host = address[0]
        self.allowed_hosts = {"localhost", "127.0.0.1", "::1", address[0], *allowed_hosts}
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "ImageDetector"
    sys_version = ""
    protocol_version = "HTTP/1.0"

    @property
    def app(self):
        return self.server.app

    @property
    def store(self):
        return self.app.store

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.handle_api()

    def do_POST(self):
        self.handle_api()

    def do_PATCH(self):
        self.handle_api()

    def do_DELETE(self):
        self.handle_api()

    def do_HEAD(self):
        self.handle_api()

    def handle_api(self):
        try:
            self._request()
        except APIError as exc:
            self.respond({"error": str(exc)}, exc.status)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            self.respond({"error": str(exc)}, 400)
        except sqlite3.IntegrityError:
            self.respond({"error": "The request refers to a missing or conflicting catalog record"}, 409)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception:
            self.store.log("ERROR", "Web request failed", details=traceback.format_exc())
            self.respond({"error": "Request failed; see Live Logs for details"}, 500)

    def _request(self):
        self.validate_host()
        parsed = urlsplit(self.path)
        self.path_only = unquote(parsed.path)
        self.query = {key: values[-1] for key, values in parse_qs(parsed.query, keep_blank_values=True).items()}
        self.token = self.cookie_token()
        self.session = self.app.auth.session(self.token)
        method = "GET" if self.command == "HEAD" else self.command
        path = self.path_only
        if path == "/api/health" and method == "GET":
            return self.respond({"status": "ok", "version": __version__})
        if path == "/api/session" and method == "GET":
            return self.respond({"authenticated": bool(self.session), "csrf_token": self.session["csrf_token"] if self.session else None, "version": __version__})
        if path == "/api/login" and method == "POST":
            self.validate_origin()
            if not self.store.setting("auth_password"):
                raise APIError("Run image-detector.sh setup in your terminal first", 503)
            try:
                token, csrf = self.app.auth.login(self.json_body().get("password"), self.client_address[0])
            except PermissionError as exc:
                raise APIError(str(exc), 429) from exc
            except ValueError as exc:
                raise APIError(str(exc), 401) from exc
            self.store.log("INFO", "Owner signed in")
            return self.respond({"authenticated": True, "csrf_token": csrf, "version": __version__}, headers={"Set-Cookie": f"image_detector={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200"})
        if path.startswith("/api/") or path.startswith("/media/") or path.startswith("/thumb/"):
            if not self.session:
                raise APIError("Sign in to continue", 401)
        if method in ("POST", "PATCH", "DELETE"):
            self.validate_origin()
            csrf = self.headers.get("X-CSRF-Token", "")
            if not self.session or not secrets.compare_digest(csrf, self.session["csrf_token"]):
                raise APIError("Session security token is missing or expired; refresh the page", 403)
        if path == "/api/logout" and method == "POST":
            self.app.auth.logout(self.token)
            return self.respond({"ok": True}, headers={"Set-Cookie": "image_detector=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
        if method == "GET":
            return self.get(path)
        if path == "/api/import" and method == "POST":
            return self.upload()
        if method == "POST" and (match := re.fullmatch(r"/api/models/(\d+)/photos", path)):
            return self.upload_model_photos(int(match[1]))
        data = self.json_body() if method != "DELETE" else {}
        return self.mutate(method, path, data)

    def validate_host(self):
        raw = self.headers.get("Host", "")
        try:
            parsed = urlsplit("http://" + raw)
            host = parsed.hostname
            if not host or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                raise ValueError
            _ = parsed.port
        except ValueError:
            raise APIError("Invalid Host header", 400) from None
        if host in self.server.allowed_hosts:
            return
        if self.server.bound_host in ("0.0.0.0", "::"):
            try:
                address = ipaddress.ip_address(host)
                if address.is_private and not address.is_unspecified:
                    return
            except ValueError:
                pass
        raise APIError("Host is not allowed; configure --allowed-host for this hostname", 403)

    def validate_origin(self):
        origin = self.headers.get("Origin")
        if origin:
            parsed = urlsplit(origin)
            if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != self.headers.get("Host", "").lower():
                raise APIError("Cross-origin requests are not allowed", 403)
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise APIError("Cross-site requests are not allowed", 403)

    def cookie_token(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
            return cookies["image_detector"].value if "image_detector" in cookies else ""
        except Exception:
            return ""

    def body(self, maximum=1048576):
        if self.headers.get("Transfer-Encoding"):
            raise APIError("Use a Content-Length request body", 400)
        length = integer(self.headers.get("Content-Length", "0"), "Content-Length", 0, maximum)
        data = self.rfile.read(length)
        if len(data) != length:
            raise APIError("Incomplete request body", 400)
        return data

    def json_body(self):
        raw = self.body()
        if not raw:
            return {}
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict):
            raise APIError("Expected a JSON object")
        return value

    def respond(self, data, status=200, headers=None, content_type="application/json; charset=utf-8"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def get(self, path):
        if path == "/api/monitoring":
            return self.respond({"profiles": self.app.monitoring.profiles(),
                                 "engines": self.app.monitoring.registry.catalog(),
                                 "counts": self.app.monitoring.summary()})
        if path == "/api/monitoring/providers":
            return self.respond(self.app.monitoring_providers())
        if match := re.fullmatch(r"/api/models/(\d+)/monitoring", path):
            model_id = int(match[1])
            self.app.model(model_id)
            return self.respond({"profile": self.app.monitoring.profile(model_id),
                                 "query_preview": self.app.monitoring.query_preview(model_id)})
        if path == "/api/monitoring/runs":
            model_id = self.query.get("model_id")
            if model_id:
                model_id = integer(model_id, "model_id", 1, 2**63-1)
                self.app.model(model_id)
            limit = integer(self.query.get("limit", "50"), "limit", 1, 100)
            return self.respond({"runs": self.app.monitoring.runs(model_id=model_id or None, limit=limit)})
        if match := re.fullmatch(r"/api/monitoring/runs/(\d+)", path):
            return self.respond({"run": self.app.monitoring.run(int(match[1]))})
        if path == "/api/monitoring/findings":
            model_id = self.query.get("model_id")
            if model_id:
                model_id = integer(model_id, "model_id", 1, 2**63-1)
                self.app.model(model_id)
            status = self.query.get("status", "all")
            page = integer(self.query.get("page", "1"), "page", 1, 1000000)
            limit = integer(self.query.get("limit", "48"), "limit", 1, 100)
            result = self.app.monitoring.findings(model_id=model_id or None, status=None if status == "all" else status,
                                                  limit=limit, offset=(page-1)*limit)
            return self.respond({**result, "page": page, "pages": max(1, (result["total"]+limit-1)//limit), "limit": limit})
        if match := re.fullmatch(r"/api/monitoring/findings/(\d+)(/draft)?", path):
            if match[2]:
                draft = self.app.monitoring.removal_draft(int(match[1]))
                draft["help_links"] = [
                    {"label": "Google personal-content removal", "url": "https://support.google.com/websearch/answer/3143948"},
                    {"label": "Bing reporting and removal help", "url": "https://support.microsoft.com/en-us/bing/how-to-report-a-concern-or-contact-bing"},
                    {"label": "Remove content at its source", "url": "https://support.google.com/websearch/answer/13652412"}]
                return self.respond(draft)
            return self.respond({"finding": self.app.monitoring.finding(int(match[1]))})
        if path == "/api/overview":
            with self.store.connection() as db:
                counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("images", "jobs", "models")}
                counts["running"] = db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('running','queued')").fetchone()[0]
                counts["pending_analysis"] = db.execute("SELECT COUNT(*) FROM images WHERE analysis_status IN ('pending','queued','analyzing','unavailable','error','partial')").fetchone()[0]
                counts["errors"] = db.execute("SELECT COUNT(*) FROM logs WHERE level IN ('ERROR','CRITICAL')").fetchone()[0]
                counts["duplicates"] = db.execute("SELECT COUNT(*) FROM images WHERE duplicate_of IS NOT NULL").fetchone()[0]
                counts["pending_enrollment"] = db.execute("SELECT COUNT(*) FROM face_enrollment_queue WHERE status='pending'").fetchone()[0]
                ids = [r[0] for r in db.execute("SELECT id FROM jobs ORDER BY created_at DESC LIMIT 5")]
            return self.respond({"counts": counts, "recent_jobs": [self.app.job(x) for x in ids], "capabilities": self.app.analyzer.capabilities(), "version": __version__})
        if path == "/api/jobs":
            with self.store.connection() as db:
                ids = [r[0] for r in db.execute("SELECT id FROM jobs ORDER BY created_at DESC")]
            return self.respond({"jobs": [self.app.job(x) for x in ids]})
        if match := re.fullmatch(r"/api/jobs/(\d+)/tasks", path):
            job_id = int(match[1])
            self.app.job(job_id)
            status = self.query.get("status", "")
            with self.store.connection() as db:
                rows = db.execute("SELECT * FROM tasks WHERE job_id=? AND (?='' OR status=?) ORDER BY id DESC LIMIT 500", (job_id, status, status)).fetchall()
            return self.respond({"tasks": [dict(r) for r in rows]})
        if match := re.fullmatch(r"/api/jobs/(\d+)", path):
            return self.respond({"job": self.app.job(int(match[1]))})
        if path == "/api/images":
            return self.search_images()
        if match := re.fullmatch(r"/api/images/(\d+)", path):
            return self.respond({"image": self.app.image(int(match[1]))})
        if match := re.fullmatch(r"/(media|thumb)/(\d+)", path):
            with self.store.connection() as db:
                row = db.execute("SELECT * FROM images WHERE id=?", (int(match[2]),)).fetchone()
            if row is None:
                raise APIError("Image not found", 404)
            field = "thumb_path" if match[1] == "thumb" else "path"
            file = (self.store.root / row[field]).resolve()
            parent = self.store.root / ("thumbs" if match[1] == "thumb" else "media")
            if not file.is_relative_to(parent) or not file.is_file():
                raise APIError("Stored image is missing", 404)
            return self.respond(file.read_bytes(), content_type=mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        if path == "/api/models":
            with self.store.connection() as db:
                ids = [r[0] for r in db.execute("SELECT id FROM models ORDER BY name COLLATE NOCASE")]
            return self.respond({"models": [self.app.model(x) for x in ids]})
        if match := re.fullmatch(r"/api/models/(\d+)/reference-uploads", path):
            self.app.model(int(match[1]))
            return self.respond(self.app.reference_uploads.list(int(match[1])))
        if match := re.fullmatch(r"/api/models/(\d+)/references", path):
            self.app.model(int(match[1]))
            with self.store.connection() as db:
                rows = [dict(r) for r in db.execute("SELECT r.id,r.image_id,r.face_index,r.model_id,m.name AS model_name FROM face_refs r JOIN models m ON m.id=r.model_id WHERE r.model_id=?", (int(match[1]),))]
            for row in rows:
                row["thumb_url"] = f"/thumb/{row['image_id']}"
                row["label"] = row["model_name"]
            return self.respond({"references": rows})
        if match := re.fullmatch(r"/api/models/(\d+)", path):
            return self.respond({"model": self.app.model(int(match[1]))})
        if path == "/api/enrollment":
            model_id = self.query.get("model_id")
            if model_id:
                model_id = integer(model_id, "model_id", 1, 2**63-1)
                self.app.model(model_id)
            else:
                model_id = None
            status = self.query.get("status", "pending")
            if status not in ("pending", "confirmed", "rejected", "stale", "all"):
                raise APIError("Choose pending, confirmed, rejected, stale or all enrollment candidates")
            page = integer(self.query.get("page", "1"), "page", 1, 1000000)
            limit = integer(self.query.get("limit", "48"), "limit", 1, 100)
            result = self.app.enrollment.list(model_id=model_id, status=status, limit=limit, offset=(page-1)*limit)
            return self.respond({**result, "page": page, "pages": max(1, (result["total"]+limit-1)//limit)})
        if path == "/api/settings":
            return self.respond(self.app.settings())
        if path == "/api/tagging":
            return self.respond({**self.app.tagger.configuration(), "status": self.app.tag_status()})
        if path == "/api/tagging/status":
            return self.respond({"status": self.app.tag_status()})
        if path == "/api/resources":
            with self.store.connection() as db:
                history = [dict(r) for r in db.execute("SELECT * FROM resources ORDER BY id DESC LIMIT 120")][::-1]
            return self.respond({"current": history[-1] if history else None, "history": history, "scope": "host", "interval_seconds": 3})
        if path == "/api/logs":
            after = integer(self.query.get("after", "0"), "after", 0, 2**63 - 1)
            level = self.query.get("level", "").upper()
            job_id = self.query.get("job_id", "")
            with self.store.connection() as db:
                rows = [dict(r) for r in db.execute("SELECT * FROM logs WHERE id>? AND (?='' OR level=?) AND (?='' OR job_id=?) ORDER BY id LIMIT 500", (after, level, level, job_id, job_id))]
                last_id = rows[-1]["id"] if rows else after
            return self.respond({"logs": rows, "last_id": last_id})
        if path == "/api/export/catalog":
            with self.store.connection() as db:
                images = [decode(r) for r in db.execute("SELECT * FROM images")]
                for image in images:
                    image["faces"] = named_faces(db, image)
                models = [decode(r) for r in db.execute("SELECT * FROM models")]
                sources = [dict(r) for r in db.execute("SELECT * FROM image_sources")]
            return self.respond({"version": __version__, "exported_at": time.time(), "images": images, "models": models, "sources": sources}, headers={"Content-Disposition": 'attachment; filename="image-detector-catalog.json"'})
        if match := re.fullmatch(r"/api/backup/file/(catalog-\d+\.sqlite3)", path):
            file = self.store.root / "backups" / match[1]
            if not file.is_file():
                raise APIError("Backup not found", 404)
            return self.respond(file.read_bytes(), content_type="application/vnd.sqlite3", headers={"Content-Disposition": f'attachment; filename="{file.name}"'})
        if path.startswith("/api/"):
            raise APIError("API endpoint not found", 404)
        static = Path(__file__).parent / "static"
        filename = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js", "/app.css": "app.css", "/icon.svg": "icon.svg", "/favicon.ico": "icon.svg"}.get(path)
        if filename is None:
            raise APIError("Page not found", 404)
        file = static / filename
        if not file.is_file():
            raise APIError("The web interface files are missing from this installation", 503)
        return self.respond(file.read_bytes(), content_type=mimetypes.guess_type(filename)[0] or "text/plain")

    def search_images(self):
        query = text(self.query.get("q", ""), "query", 500)
        page = integer(self.query.get("page", "1"), "page", 1, 1000000)
        limit = integer(self.query.get("limit", "48"), "limit", 1, 100)
        clauses, values = ["1=1"], []
        for field in ("min_width", "min_height"):
            if self.query.get(field):
                clauses.append(f"i.{field[4:]}>=?")
                values.append(integer(self.query[field], field, 0, 100000))
        if self.query.get("job_id"):
            job_id = integer(self.query["job_id"], "job_id", 1, 2**63 - 1)
            clauses.append("(i.job_id=? OR i.id IN (SELECT image_id FROM image_sources WHERE job_id=?) OR i.id IN (SELECT image_id FROM job_images WHERE job_id=?))")
            values.extend((job_id, job_id, job_id))
        if self.query.get("model_id"):
            model_id = integer(self.query["model_id"], "model_id", 1, 2**63 - 1)
            clauses.append("i.id IN (" + COLLECTION_IDS_SQL + ")")
            values.append(model_id)
        duplicates = self.query.get("duplicates", "all")
        if duplicates in ("hide", "only"):
            clauses.append("i.duplicate_of IS " + ("NULL" if duplicates == "hide" else "NOT NULL"))
        with self.store.connection() as db:
            rows = db.execute("SELECT i.*,m.name AS model_name FROM images i LEFT JOIN models m ON m.id=i.model_id WHERE " + " AND ".join(clauses), values).fetchall()
        scored = []
        object_filter = self.query.get("object", "").strip().casefold()
        for row in rows:
            image = decode(row)
            if self.query.get("has_face") in ("1", "true") and not image["faces"]:
                continue
            if object_filter and not any(object_filter == str(obj.get("label", "")).casefold() for obj in image["objects"]):
                continue
            score, reasons, matches = relevance(image, query)
            if matches:
                scored.append((score, image["width"] * image["height"], image["created_at"], row))
        sort = self.query.get("sort", "relevance")
        if sort not in ("relevance", "newest", "largest"):
            raise APIError("sort must be relevance, newest or largest")
        scored.sort(key=lambda x: (x[{"relevance": 0, "largest": 1, "newest": 2}[sort]], x[2]), reverse=True)
        total = len(scored)
        with self.store.connection() as db:
            images = [self.app.decorate_image(row, query, db) for *_, row in scored[(page-1)*limit:page*limit]]
        return self.respond({"images": images, "total": total, "page": page, "pages": max(1, (total+limit-1)//limit), "ranking": "text, object labels, assigned models, feedback and image size; points are not probabilities"})

    def upload(self):
        from .media import ingest_bytes
        model_id = self.query.get("model_id")
        if model_id:
            model_id = integer(model_id, "model_id", 1, 2**63-1)
            self.app.model(model_id)
        else:
            model_id = None
        data = self.body(52428800)
        filename = unquote(self.headers.get("X-Filename", "Uploaded image"))[:500]
        config = job_config({"min_width": 0, "min_height": 0, "formats": ["JPEG", "PNG", "WEBP", "GIF", "AVIF", "HEIF", "BMP", "TIFF"], "max_bytes": 52428800})
        result = ingest_bytes(self.store, data, title=filename, config=config, model_id=model_id)
        if result.get("status") == "saved" or result.get("collection_added"):
            self.app.queue_analysis(result["image_id"])
            self.store.log("INFO", f"Imported image {result['image_id']}: {filename}")
        return self.respond(result, 201 if result.get("status") == "saved" else 200)

    def upload_model_photos(self, model_id):
        from .media import ingest_bytes
        model = self.app.model(model_id)
        options = {}
        for key in ("assign", "enroll"):
            value = self.query.get(key, "1")
            if value not in ("0", "1"):
                raise APIError(f"{key} must be 0 or 1")
            options[key] = value == "1"
        if options["enroll"] and not model["consent"]:
            raise APIError("Record consent before enrolling uploaded face references")
        raw = self.body(52428800)
        filename = unquote(self.headers.get("X-Filename", "Uploaded model photo"))[:500]
        config = job_config({"min_width": 0, "min_height": 0, "formats": ["JPEG", "PNG", "WEBP", "GIF", "AVIF", "HEIF", "BMP", "TIFF"], "max_bytes": 52428800})
        result = ingest_bytes(self.store, raw, title=filename, config=config, model_id=model_id,
                              expected_model_created_at=model["created_at"])
        result.update(assignment="collection_only", assignment_message="Added to the model collection.", reference_upload=None)
        image_id = result.get("image_id")
        if image_id is not None:
            if options["assign"]:
                with self.store.connection() as db:
                    db.execute("BEGIN IMMEDIATE")
                    current_model = db.execute("SELECT created_at FROM models WHERE id=?", (model_id,)).fetchone()
                    if current_model is None or current_model["created_at"] != model["created_at"]:
                        raise APIError("The selected model was removed or replaced during upload; reopen the model form", 409)
                    image = db.execute("SELECT model_id FROM images WHERE id=?", (image_id,)).fetchone()
                    if image is None:
                        raise APIError("The uploaded photo was removed before assignment", 409)
                    if image["model_id"] not in (None, model_id):
                        result.update(assignment="kept_existing", assignment_message="Added to this collection; the photo's existing model assignment was kept.")
                    else:
                        db.execute("UPDATE images SET model_id=? WHERE id=?", (model_id, image_id))
                        result.update(assignment="assigned", assignment_message="Photo assigned to this model.")
                self.app.refresh_tags([image_id])
            if options["enroll"]:
                result["reference_upload"] = self.app.reference_uploads.request(model_id, image_id,
                                                                               expected_model_created_at=model["created_at"])
            intent = result["reference_upload"]
            if result.get("status") == "saved" or result.get("collection_added") or (intent and intent["status"] == "pending"):
                self.app.queue_analysis(image_id)
            self.store.log("INFO", f"Uploaded model photo {image_id} to collection {model_id}")
        return self.respond(result, 201 if result.get("status") == "saved" else 200)

    def mutate(self, method, path, data):
        now = time.time()
        if path == "/api/monitoring/providers" and method == "PATCH":
            allowed = {"serpapi_key", "brave_key", "clear_serpapi", "clear_brave"}
            if set(data) - allowed:
                raise APIError("Unknown monitoring provider setting")
            keys = dict(self.store.setting("monitor_provider_keys", {}))
            for provider in ("serpapi", "brave"):
                field, clear_field = provider + "_key", "clear_" + provider
                clear = boolean(data.get(clear_field, False), clear_field)
                if field in data:
                    value = text(data[field], field, 512)
                    if any(ord(c) < 32 or ord(c) > 126 for c in data[field]):
                        raise APIError("Provider keys must contain printable ASCII characters")
                    if value and clear:
                        raise APIError("Choose either a replacement key or clear for each provider")
                    if value:
                        keys[field] = value
                if clear:
                    keys.pop(field, None)
            self.store.set_setting("monitor_provider_keys", keys)
            self.store.log("INFO", "Monitoring provider configuration updated")
            return self.respond(self.app.monitoring_providers())
        if match := re.fullmatch(r"/api/models/(\d+)/monitoring(?:/(run|findings))?", path):
            model_id, action = int(match[1]), match[2]
            self.app.model(model_id)
            if action == "run" and method == "POST":
                run = self.app.monitoring.run_now(model_id)
                self.app.monitoring.wake()
                return self.respond({"run": run}, 202)
            if action == "findings" and method == "POST":
                finding = self.app.monitoring.add_finding(model_id, text(data.get("url", ""), "url", 8192, True),
                                                         title=text(data.get("title", ""), "title", 2000),
                                                         notes=text(data.get("notes", ""), "notes", 10000))
                return self.respond({"finding": finding}, 201)
            if action is None and method == "PATCH":
                self.app.monitoring.configure(model_id, data)
                self.app.monitoring.wake()
                return self.respond({"profile": self.app.monitoring.profile(model_id),
                                     "query_preview": self.app.monitoring.query_preview(model_id)})
            raise APIError("Method not allowed", 405)
        if path == "/api/monitoring/findings/review" and method == "POST":
            ids = data.get("ids")
            if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
                raise APIError("Select between 1 and 100 findings")
            ids = list(dict.fromkeys(integer(value, "finding id", 1, 2**63-1) for value in ids))
            if data.get("model_id") not in (None, ""):
                model_id = integer(data["model_id"], "model_id", 1, 2**63-1)
                self.app.model(model_id)
                for finding_id in ids:
                    if self.app.monitoring.finding(finding_id)["model_id"] != model_id:
                        raise APIError("The selection includes a finding from another model")
            changes = {field: data[field] for field in ("notes", "removal_reason", "request_reference") if field in data}
            result = self.app.monitoring.review(ids, data.get("status"), **changes)
            return self.respond(result)
        if path == "/api/jobs" and method == "POST":
            model_id = data.get("model_id")
            if model_id not in (None, ""):
                model_id = integer(model_id, "model_id", 1, 2**63-1)
                model = self.app.model(model_id)
            else:
                model_id, model = None, None
            query = text(data.get("query", ""), "query", 500) or (model["name"] if model else "")
            raw_config = data.get("config", {})
            if not isinstance(raw_config, dict):
                raise APIError("Job settings must be an object")
            cfg = job_config({**raw_config, **{k: v for k, v in data.items() if k not in ("config", "model_id")}})
            if not query and not cfg["seed_urls"]:
                raise APIError("Enter a search query or at least one source URL")
            name = text(data.get("name", ""), "name", 200) or (model["name"] if model else query or "Source collection")
            name = text(name, "name", 200, True)
            with self.store.connection() as db:
                job_id = db.execute("INSERT INTO jobs(name,query,model_id,status,config,created_at,updated_at) VALUES(?,?,?,'paused',?,?,?)", (name, query, model_id, json.dumps(cfg), now, now)).lastrowid
            self.app.crawler.seed_job(job_id)
            with self.store.connection() as db:
                db.execute("UPDATE jobs SET status='queued' WHERE id=?", (job_id,))
            self.app.crawler.wake()
            self.store.log("INFO", "Collection job created", job_id=job_id)
            return self.respond({"job": self.app.job(job_id)}, 201)
        if match := re.fullmatch(r"/api/jobs/(\d+)(?:/(pause|resume|cancel|retry|clone))?", path):
            return self.change_job(method, int(match[1]), match[2], data)
        if path == "/api/models" and method == "POST":
            name = text(data.get("name", ""), "name", 200, True)
            notes = text(data.get("notes", ""), "notes", 10000)
            tags = string_list(data.get("tags", []), "tags")
            consent = boolean(data.get("consent", False), "consent")
            contacts = model_contacts(data)
            creation_token = data.get("creation_token")
            if creation_token is not None and (not isinstance(creation_token, str) or
                                              not re.fullmatch(r"[A-Za-z0-9_-]{20,128}", creation_token)):
                raise APIError("creation_token must be 20–128 letters, digits, hyphens or underscores")
            with self.store.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                previous = db.execute("SELECT model_id FROM model_create_requests WHERE token=?", (creation_token,)).fetchone() if creation_token else None
                if previous is not None:
                    if previous["model_id"] is None:
                        raise APIError("The model created by this form was deleted. Close the form and start a new model.", 409)
                    model_id = previous["model_id"]
                else:
                    model_id = db.execute("INSERT INTO models(name,notes,tags,consent,phone_numbers,email_addresses,aliases,social_accounts,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)", (name, notes, json.dumps(tags), int(consent), json.dumps(contacts["phone_numbers"]), json.dumps(contacts["email_addresses"]), json.dumps(contacts["aliases"]), json.dumps(contacts["social_accounts"]), now, now)).lastrowid
                    if creation_token:
                        db.execute("INSERT INTO model_create_requests(token,model_id,created_at) VALUES(?,?,?)", (creation_token, model_id, now))
            return self.respond({"model": self.app.model(model_id), "replayed": previous is not None}, 200 if previous is not None else 201)
        if path == "/api/tagging" and method == "PATCH":
            with self.app.tagging_lock:
                if self.app.tagging_status["running"]:
                    raise APIError("Wait for the current rebuild to finish before changing tagging rules", 409)
                result = self.app.tagger.configure(data)
            self.store.log("INFO", "Automatic tagging rules updated; rebuild to apply them to all stored images")
            return self.respond({**result, "status": self.app.tag_status()})
        if path == "/api/tagging/preview" and method == "POST":
            image_id = integer(data.get("image_id"), "image_id", 1, 2**63-1)
            self.app.image(image_id)
            draft = {key: data[key] for key in ("settings", "rules") if key in data}
            return self.respond(self.app.tagger.preview(image_id, draft or None))
        if path == "/api/tagging/rebuild" and method == "POST":
            return self.respond({"status": self.app.start_retagging()}, 202)
        if match := re.fullmatch(r"/api/models/(\d+)/scan", path):
            if method != "POST":
                raise APIError("Method not allowed", 405)
            return self.respond(self.app.scan_collection(int(match[1])), 202)
        if match := re.fullmatch(r"/api/models/(\d+)/reference-uploads/(\d+)/(select|retry)", path):
            if method != "POST":
                raise APIError("Method not allowed", 405)
            model_id, upload_id = int(match[1]), int(match[2])
            self.app.model(model_id)
            if match[3] == "select":
                face_index = integer(data.get("face_index"), "face_index", 0, 10000)
                face_key = text(data.get("face_key", ""), "face_key", 64, True)
                upload = self.app.reference_uploads.select(upload_id, model_id, face_index, face_key)
            else:
                upload = self.app.reference_uploads.retry(upload_id, model_id)
            queued = self.app.queue_analysis(upload["image_id"])["queued"] if upload["status"] == "pending" else False
            return self.respond({"upload": upload, "queued": queued}, 202)
        if path == "/api/enrollment/review" and method == "POST":
            ids = data.get("ids")
            if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
                raise APIError("Select between 1 and 100 enrollment candidates")
            ids = list(dict.fromkeys(integer(value, "candidate id", 1, 2**63-1) for value in ids))
            action = data.get("action")
            if action not in ("confirm", "reject"):
                raise APIError("Enrollment action must be confirm or reject")
            if data.get("model_id") not in (None, ""):
                model_id = integer(data["model_id"], "model_id", 1, 2**63-1)
                self.app.model(model_id)
                with self.store.connection() as db:
                    rows = db.execute("SELECT model_id FROM face_enrollment_queue WHERE id IN (" + ",".join("?" for _ in ids) + ")", ids)
                    if any(row[0] != model_id for row in rows):
                        raise APIError("The selection includes a candidate from another model collection")
            result = self.app.enrollment.review(ids, action)
            self.app.refresh_tags(result.get("image_ids", []))
            self.app.tagger.retag_models(result.get("model_ids", []))
            self.store.log("INFO", "Face enrollment review completed", details={key: result[key] for key in ("confirmed", "rejected", "skipped")})
            return self.respond(result)
        if match := re.fullmatch(r"/api/models/(\d+)", path):
            return self.change_model(method, int(match[1]), data)
        if match := re.fullmatch(r"/api/references/(\d+)", path):
            if method != "DELETE":
                raise APIError("Method not allowed", 405)
            with self.store.connection() as db:
                row = db.execute("SELECT model_id FROM face_refs WHERE id=?", (int(match[1]),)).fetchone()
                if not row:
                    raise APIError("Reference not found", 404)
                db.execute("DELETE FROM face_refs WHERE id=?", (int(match[1]),))
                db.execute("DELETE FROM face_matches WHERE model_id=? AND status='suggested'", (row[0],))
                db.execute("UPDATE face_enrollment_queue SET status='stale',reason='The supporting reference was removed',updated_at=? WHERE model_id=? AND status='pending' AND reference_id IS NULL", (time.time(), row[0]))
            return self.respond({"ok": True})
        if match := re.fullmatch(r"/api/images/(\d+)(?:/(analyze|feedback|enroll|retag))?", path):
            return self.change_image(method, int(match[1]), match[2], data)
        if match := re.fullmatch(r"/api/matches/(\d+)/(confirm|reject)", path):
            if method != "POST":
                raise APIError("Method not allowed", 405)
            with self.store.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT * FROM face_matches WHERE id=?", (int(match[1]),)).fetchone()
                if not row:
                    raise APIError("Match not found", 404)
                old_models = {r[0] for r in db.execute("SELECT model_id FROM images WHERE id=? UNION SELECT model_id FROM face_matches WHERE image_id=? AND status='confirmed'", (row["image_id"], row["image_id"])) if r[0] is not None}
                status = "confirmed" if match[2] == "confirm" else "rejected"
                if status == "confirmed" and db.execute("SELECT 1 FROM face_refs WHERE image_id=? AND face_index=? AND model_id<>?", (row["image_id"], row["face_index"], row["model_id"])).fetchone():
                    raise APIError("This face is an enrolled reference for another model; remove that reference before confirming a different identity", 409)
                db.execute("UPDATE face_matches SET status=? WHERE id=?", (status, row["id"]))
                if status == "confirmed":
                    db.execute("UPDATE face_matches SET status='rejected' WHERE image_id=? AND face_index=? AND id<>?", (row["image_id"], row["face_index"], row["id"]))
                    db.execute("UPDATE images SET model_id=? WHERE id=?", (row["model_id"], row["image_id"]))
                else:
                    db.execute("UPDATE images SET model_id=NULL WHERE id=? AND model_id=?", (row["image_id"], row["model_id"]))
                if status == "rejected":
                    db.execute("DELETE FROM face_refs WHERE image_id=? AND face_index=? AND model_id=?", (row["image_id"], row["face_index"], row["model_id"]))
                    db.execute("UPDATE face_enrollment_queue SET status='rejected',reason='The face match was rejected',updated_at=? WHERE image_id=? AND face_index=? AND model_id=? AND status IN ('pending','confirmed')", (time.time(), row["image_id"], row["face_index"], row["model_id"]))
            self.app.enrollment.refresh(image_id=row["image_id"])
            if status == "rejected":
                self.app.enrollment.refresh(model_id=row["model_id"])
            self.app.refresh_tags([row["image_id"]])
            self.app.tagger.retag_models(list(old_models | {row["model_id"]}))
            return self.respond({"ok": True})
        if path == "/api/settings" and method == "PATCH":
            allowed = {"yunet_path", "sface_path", "object_model_path", "face_threshold", "object_threshold"}
            if set(data) - allowed:
                raise APIError("Unknown analysis setting")
            validated = {}
            for key, value in data.items():
                validated[key] = number(value, key, 0, 1) if key.endswith("threshold") else text(value, key, 4096)
            for key, value in validated.items():
                self.store.set_setting(key, value)
            self.app.enrollment.refresh()
            self.store.log("INFO", "Analysis settings updated")
            return self.respond(self.app.settings())
        if path == "/api/analysis/retry" and method == "POST":
            with self.store.connection() as db:
                ids = [r[0] for r in db.execute("SELECT id FROM images WHERE analysis_status IN ('pending','unavailable','error','partial','queued')")]
            queued = sum(bool(self.app.queue_analysis(i)["queued"]) for i in ids)
            return self.respond({"queued": queued})
        if path == "/api/backup" and method == "POST":
            backup = self.store.backup()
            return self.respond({"download_url": "/api/backup/file/" + backup.name})
        raise APIError("API endpoint or method not found", 404)

    def change_job(self, method, job_id, action, data):
        job = self.app.job(job_id)
        now = time.time()
        if method == "POST" and action == "clone":
            config = job["config"]
            with self.store.connection() as db:
                new_id = db.execute("INSERT INTO jobs(name,query,model_id,status,config,created_at,updated_at) VALUES(?,?,?,'paused',?,?,?)", (job["name"] + " (copy)", job["query"], job["model_id"], json.dumps(config), now, now)).lastrowid
            self.app.crawler.seed_job(new_id)
            with self.store.connection() as db:
                db.execute("UPDATE jobs SET status='queued' WHERE id=?", (new_id,))
            self.app.crawler.wake()
            return self.respond({"job": self.app.job(new_id)}, 201)
        if method == "POST" and action == "retry":
            if job["status"] in ("running", "queued"):
                raise APIError("Pause this job before retrying failed tasks", 409)
            if job["task_counts"].get("active", 0):
                raise APIError("Wait for active requests to finish before retrying", 409)
            self.app.crawler.retry_failed(job_id)
            self.app.crawler.wake()
            return self.respond({"job": self.app.job(job_id)})
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            active = db.execute("SELECT COUNT(*) FROM tasks WHERE job_id=? AND status='active'", (job_id,)).fetchone()[0]
            if method == "DELETE" and action is None:
                if row["status"] not in ("paused", "completed", "cancelled", "error") or active:
                    raise APIError("Pause or cancel the job, then wait for active requests before deleting it", 409)
                db.execute("DELETE FROM jobs WHERE id=?", (job_id,))
                db.commit()
                return self.respond({"ok": True})
            if method == "PATCH" and action is None:
                if row["status"] not in ("paused", "queued") or active:
                    raise APIError("Pause the job and wait for active requests before editing", 409)
                if "model_id" in data:
                    target = None if data["model_id"] in (None, "") else integer(data["model_id"], "model_id", 1, 2**63-1)
                    if target != row["model_id"]:
                        raise APIError("Create a new collection job to change its model", 409)
                if "query" in data and text(data["query"], "query", 500) != row["query"]:
                    raise APIError("Create a new collection job to change its search query", 409)
                name = text(data.get("name", row["name"]), "name", 200, True)
                config = job_config(data.get("config", {}), json.loads(row["config"]))
                if config["seed_urls"] != json.loads(row["config"]).get("seed_urls", []):
                    raise APIError("Create or clone a job to change seed URLs")
                db.execute("UPDATE jobs SET name=?,config=?,updated_at=? WHERE id=?", (name, json.dumps(config), now, job_id))
            elif method == "POST" and action in ("pause", "resume", "cancel"):
                if action == "pause":
                    if row["status"] not in ("running", "queued"):
                        raise APIError("Only running or queued jobs can be paused", 409)
                    status = "paused"
                elif action == "resume":
                    if row["status"] not in ("paused", "error", "cancelled"):
                        raise APIError("Only paused, cancelled or errored jobs can be resumed", 409)
                    status = "queued"
                else:
                    status = "cancelled"
                db.execute("UPDATE jobs SET status=?,updated_at=? WHERE id=?", (status, now, job_id))
            else:
                raise APIError("Method not allowed", 405)
        self.app.crawler.wake()
        self.store.log("INFO", f"Job {action or 'updated'}", job_id=job_id)
        return self.respond({"job": self.app.job(job_id)})

    def change_model(self, method, model_id, data):
        model = self.app.model(model_id)
        affected = self.app.model_image_ids(model_id)
        if method == "DELETE":
            with self.store.connection() as db:
                db.execute("DELETE FROM models WHERE id=?", (model_id,))
            self.app.refresh_tags(affected)
            return self.respond({"ok": True})
        with self.store.connection() as db:
            if method != "PATCH":
                raise APIError("Method not allowed", 405)
            name = text(data.get("name", model["name"]), "name", 200, True)
            notes = text(data.get("notes", model["notes"]), "notes", 10000)
            tags = string_list(data.get("tags", model["tags"]), "tags")
            consent = boolean(data.get("consent", model["consent"]), "consent")
            contacts = model_contacts(data, model)
            db.execute("UPDATE models SET name=?,notes=?,tags=?,consent=?,phone_numbers=?,email_addresses=?,aliases=?,social_accounts=?,updated_at=? WHERE id=?", (name, notes, json.dumps(tags), int(consent), json.dumps(contacts["phone_numbers"]), json.dumps(contacts["email_addresses"]), json.dumps(contacts["aliases"]), json.dumps(contacts["social_accounts"]), time.time(), model_id))
            if not consent:
                db.execute("DELETE FROM face_refs WHERE model_id=?", (model_id,))
                db.execute("DELETE FROM face_matches WHERE model_id=?", (model_id,))
                db.execute("DELETE FROM face_enrollment_queue WHERE model_id=?", (model_id,))
                db.execute("DELETE FROM reference_uploads WHERE model_id=?", (model_id,))
        self.app.refresh_tags(affected)
        self.app.tagger.retag_models([model_id])
        return self.respond({"model": self.app.model(model_id)})

    def change_image(self, method, image_id, action, data):
        image = self.app.image(image_id)
        old_models = {match["model_id"] for match in image["matches"] if match["status"] == "confirmed"}
        if image.get("model_id"):
            old_models.add(image["model_id"])
        if method == "POST" and action == "analyze":
            return self.respond(self.app.queue_analysis(image_id))
        if method == "POST" and action == "retag":
            self.app.tagger.retag_image(image_id)
            return self.respond({"image": self.app.image(image_id)})
        if method == "POST" and action == "enroll":
            model_id = integer(data.get("model_id"), "model_id", 1, 2**63-1)
            face_index = integer(data.get("face_index", 0), "face_index", 0, 10000)
            try:
                result = self.app.analyzer.enroll(model_id, image_id, face_index)
            except RuntimeError as exc:
                raise APIError(str(exc), 409) from exc
            self.app.enrollment.refresh(image_id=image_id)
            self.app.refresh_tags([image_id])
            scan = self.app.scan_collection(model_id, exclude_image_id=image_id)
            return self.respond({**result, "collection_scan_queued": scan["queued"]})
        if method == "POST" and action == "feedback":
            data = {"feedback": data.get("value")}
        elif method != "PATCH" or action:
            raise APIError("Method not allowed", 405)
        updates = {}
        if "title" in data:
            updates["title"] = text(data["title"], "title", 1000)
        if "tags" in data:
            updates["tags"] = json.dumps(string_list(data["tags"], "tags"))
        if "feedback" in data:
            updates["feedback"] = integer(data["feedback"], "feedback", -1, 1)
        if "model_id" in data:
            updates["model_id"] = None if data["model_id"] in (None, "") else integer(data["model_id"], "model_id", 1, 2**63-1)
            if updates["model_id"]:
                self.app.model(updates["model_id"])
        if not updates:
            raise APIError("No image changes supplied")
        with self.store.connection() as db:
            db.execute("UPDATE images SET " + ",".join(f"{key}=?" for key in updates) + " WHERE id=?", (*updates.values(), image_id))
        if "model_id" in updates:
            self.app.enrollment.refresh(image_id=image_id)
        self.app.refresh_tags([image_id])
        self.app.tagger.retag_models(list(old_models))
        if updates.get("model_id") and updates["model_id"] != image.get("model_id"):
            with self.store.connection() as db:
                has_refs = db.execute("SELECT 1 FROM face_refs WHERE model_id=? LIMIT 1", (updates["model_id"],)).fetchone()
            if has_refs:
                self.app.queue_analysis(image_id)
        return self.respond({"image": self.app.image(image_id)})

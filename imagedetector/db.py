"""Versioned, transactional SQLite storage and operational telemetry."""

from __future__ import annotations

import contextlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sqlite3
import threading
import time


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS models(
 id INTEGER PRIMARY KEY,name TEXT NOT NULL,notes TEXT NOT NULL DEFAULT '',
 tags TEXT NOT NULL DEFAULT '[]',consent INTEGER NOT NULL DEFAULT 0,
 phone_numbers TEXT NOT NULL DEFAULT '[]',email_addresses TEXT NOT NULL DEFAULT '[]',
 aliases TEXT NOT NULL DEFAULT '[]',social_accounts TEXT NOT NULL DEFAULT '[]',
 created_at REAL NOT NULL,updated_at REAL NOT NULL,
 auto_tags TEXT NOT NULL DEFAULT '[]',auto_tag_evidence TEXT NOT NULL DEFAULT '{}',
 auto_tagged_at REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS model_create_requests(
 token TEXT PRIMARY KEY,model_id INTEGER REFERENCES models(id) ON DELETE SET NULL,
 created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY,name TEXT NOT NULL,query TEXT NOT NULL DEFAULT '',
 model_id INTEGER REFERENCES models(id) ON DELETE SET NULL,
 status TEXT NOT NULL DEFAULT 'queued',config TEXT NOT NULL DEFAULT '{}',
 created_at REAL NOT NULL,updated_at REAL NOT NULL,last_error TEXT NOT NULL DEFAULT '',
 downloaded INTEGER NOT NULL DEFAULT 0,duplicates INTEGER NOT NULL DEFAULT 0,
 filtered INTEGER NOT NULL DEFAULT 0,failed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tasks(
 id INTEGER PRIMARY KEY,job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
 kind TEXT NOT NULL,url TEXT NOT NULL,payload TEXT NOT NULL DEFAULT '{}',
 depth INTEGER NOT NULL DEFAULT 0,status TEXT NOT NULL DEFAULT 'pending',
 attempts INTEGER NOT NULL DEFAULT 0,available_at REAL NOT NULL DEFAULT 0,
 error TEXT NOT NULL DEFAULT '',created_at REAL NOT NULL,updated_at REAL NOT NULL,
 UNIQUE(job_id,kind,url));
CREATE TABLE IF NOT EXISTS images(
 id INTEGER PRIMARY KEY,sha256 TEXT NOT NULL UNIQUE,pixel_hash TEXT NOT NULL UNIQUE,
 dhash TEXT NOT NULL,path TEXT NOT NULL,thumb_path TEXT NOT NULL,
 title TEXT NOT NULL DEFAULT '',source_url TEXT NOT NULL DEFAULT '',
 page_url TEXT NOT NULL DEFAULT '',mime TEXT NOT NULL,width INTEGER NOT NULL,
 height INTEGER NOT NULL,bytes INTEGER NOT NULL,created_at REAL NOT NULL,
 job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
 tags TEXT NOT NULL DEFAULT '[]',objects TEXT NOT NULL DEFAULT '[]',faces TEXT NOT NULL DEFAULT '[]',
 analysis_status TEXT NOT NULL DEFAULT 'pending',analysis_error TEXT NOT NULL DEFAULT '',
 duplicate_of INTEGER REFERENCES images(id) ON DELETE SET NULL,
 feedback INTEGER NOT NULL DEFAULT 0,model_id INTEGER REFERENCES models(id) ON DELETE SET NULL,
 auto_tags TEXT NOT NULL DEFAULT '[]',auto_tag_evidence TEXT NOT NULL DEFAULT '{}',
 auto_tagged_at REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS image_sources(
 id INTEGER PRIMARY KEY,image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
 job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,url TEXT NOT NULL,
 page_url TEXT NOT NULL DEFAULT '',title TEXT NOT NULL DEFAULT '',UNIQUE(image_id,url));
CREATE TABLE IF NOT EXISTS job_images(
 job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
 image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
 PRIMARY KEY(job_id,image_id));
CREATE TABLE IF NOT EXISTS model_images(
 model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
 image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
 created_at REAL NOT NULL,source TEXT NOT NULL DEFAULT 'collection',
 PRIMARY KEY(model_id,image_id));
CREATE TABLE IF NOT EXISTS face_refs(
 id INTEGER PRIMARY KEY,model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
 image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
 face_index INTEGER NOT NULL DEFAULT 0,embedding TEXT NOT NULL,created_at REAL NOT NULL,
 UNIQUE(model_id,image_id,face_index));
CREATE TABLE IF NOT EXISTS face_matches(
 id INTEGER PRIMARY KEY,image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
 face_index INTEGER NOT NULL,model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
 score REAL NOT NULL,status TEXT NOT NULL DEFAULT 'suggested',
 UNIQUE(image_id,face_index,model_id));
CREATE TABLE IF NOT EXISTS logs(
 id INTEGER PRIMARY KEY,created_at REAL NOT NULL,level TEXT NOT NULL,
 message TEXT NOT NULL,job_id INTEGER,details TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS resources(
 id INTEGER PRIMARY KEY,created_at REAL NOT NULL,cpu REAL,memory REAL,disk REAL,
 rss INTEGER,download_bps REAL,upload_bps REAL);
CREATE INDEX IF NOT EXISTS idx_tasks_claim ON tasks(status,available_at,job_id);
CREATE INDEX IF NOT EXISTS idx_images_created ON images(created_at);
CREATE INDEX IF NOT EXISTS idx_images_job ON images(job_id);
CREATE INDEX IF NOT EXISTS idx_images_model ON images(model_id);
CREATE INDEX IF NOT EXISTS idx_model_images_image ON model_images(image_id,model_id);
CREATE INDEX IF NOT EXISTS idx_images_analysis ON images(analysis_status);
CREATE INDEX IF NOT EXISTS idx_image_sources_job ON image_sources(job_id,image_id);
CREATE INDEX IF NOT EXISTS idx_logs_created ON logs(created_at);
CREATE INDEX IF NOT EXISTS idx_face_matches_image ON face_matches(image_id,status);
"""


class Store:
    """One connection per operation; never share connections across worker threads."""

    def __init__(self, data_dir):
        self.root = Path(data_dir).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        for directory in ("media", "thumbs", "models", "logs", "backups"):
            (self.root / directory).mkdir(exist_ok=True, mode=0o700)
        self.db_path = self.root / "catalog.sqlite3"
        self._initialize()
        try:
            self.db_path.chmod(0o600)
        except OSError:
            pass
        self._logger = logging.getLogger("imagedetector." + str(self.root))
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        if not self._logger.handlers:
            handler = RotatingFileHandler(self.root / "logs" / "image-detector.log",
                                          maxBytes=5 * 1024 * 1024, backupCount=4, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            self._logger.addHandler(handler)

    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=30000")
        return db

    @contextlib.contextmanager
    def connection(self):
        db = self.connect()
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _initialize(self):
        from .enrollment import QUEUE_SCHEMA
        from .reference_uploads import UPLOAD_SCHEMA
        from .monitoring import MONITOR_SCHEMA
        with self.connection() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > 5:
                raise RuntimeError("This catalog was created by a newer Image Detector. Use that release.")
            known = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if known and "settings" not in known:
                raise RuntimeError("The selected directory contains an unrelated database. Choose another data directory.")
            if version in (1, 2, 3, 4) and "images" in known:
                self.backup(self.root / "backups" / f"before-schema-5-{time.time_ns()}.sqlite3")
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + QUEUE_SCHEMA + UPLOAD_SCHEMA + MONITOR_SCHEMA)
            for table in ("images", "models"):
                present = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
                additions = {"auto_tags": "TEXT NOT NULL DEFAULT '[]'",
                             "auto_tag_evidence": "TEXT NOT NULL DEFAULT '{}'",
                             "auto_tagged_at": "REAL NOT NULL DEFAULT 0"}
                if table == "models":
                    additions.update({field: "TEXT NOT NULL DEFAULT '[]'" for field in
                                      ("phone_numbers", "email_addresses", "aliases", "social_accounts")})
                for column, declaration in additions.items():
                    if column not in present:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
            job_columns = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
            if "model_id" not in job_columns:
                db.execute("ALTER TABLE jobs ADD COLUMN model_id INTEGER REFERENCES models(id) ON DELETE SET NULL")
            db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_model ON jobs(model_id)")
            db.execute("PRAGMA user_version=5")
            required = {"tasks": {"kind", "payload", "available_at"},
                        "images": {"pixel_hash", "analysis_status", "faces"}}
            for table, columns in required.items():
                present = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
                if not columns <= present:
                    raise RuntimeError(f"Incompatible {table} schema; use a separate Image Detector data directory.")

    def setting(self, key, default=None):
        with self.connection() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row[0])
        except (TypeError, json.JSONDecodeError):
            return default

    def set_setting(self, key, value):
        with self.connection() as db:
            db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, json.dumps(value, ensure_ascii=False)))

    def image_path(self, image):
        path = (self.root / image["path"]).resolve()
        if not path.is_relative_to(self.root / "media"):
            raise ValueError("Image path is outside managed media storage")
        return path

    def log(self, level, message, job_id=None, details=None):
        level = str(level).upper()
        if level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            level = "INFO"
        message = str(message)[:4000]
        if details is not None and not isinstance(details, str):
            details = json.dumps(details, ensure_ascii=False, default=str)
        details = (details or "")[:16000]
        with self.connection() as db:
            db.execute("INSERT INTO logs(created_at,level,message,job_id,details) VALUES(?,?,?,?,?)",
                       (time.time(), level, message, job_id, details))
            # Bound long-running catalogs while preserving a useful live history.
            db.execute("DELETE FROM logs WHERE id <= (SELECT MAX(id)-20000 FROM logs)")
        self._logger.log(getattr(logging, level), "%s%s%s", f"job={job_id} " if job_id else "",
                         message, f" | {details}" if details else "")

    def backup(self, destination=None):
        destination = Path(destination or self.root / "backups" / f"catalog-{time.time_ns()}.sqlite3")
        destination.parent.mkdir(parents=True, exist_ok=True)
        source = self.connect()
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
            result = target.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise RuntimeError("Backup integrity check failed: " + result)
        finally:
            target.close()
            source.close()
        destination.chmod(0o600)
        return destination


class ResourceSampler:
    def __init__(self, store, interval=3):
        self.store, self.interval = store, interval
        self.stop_event = threading.Event()
        self.thread = None
        self.previous = None
        try:
            import psutil
            self.psutil = psutil
        except ImportError:
            self.psutil = None

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._run, name="resource-sampler", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=4)

    def sample(self):
        now = time.time()
        cpu = memory = rss = down = up = None
        import shutil
        disk_info = shutil.disk_usage(self.store.root)
        disk = 100.0 * disk_info.used / disk_info.total if disk_info.total else 0
        if self.psutil:
            # Android may deny individual /proc metrics; keep the others available.
            try:
                cpu = self.psutil.cpu_percent(interval=None)
            except (OSError, self.psutil.Error):
                pass
            try:
                memory = self.psutil.virtual_memory().percent
            except (OSError, self.psutil.Error):
                pass
            try:
                rss = self.psutil.Process().memory_info().rss
            except (OSError, self.psutil.Error):
                pass
            try:
                counters = self.psutil.net_io_counters()
                if counters:
                    if self.previous:
                        elapsed = max(0.01, now - self.previous[0])
                        down = max(0, counters.bytes_recv - self.previous[1]) / elapsed
                        up = max(0, counters.bytes_sent - self.previous[2]) / elapsed
                    self.previous = (now, counters.bytes_recv, counters.bytes_sent)
            except (OSError, self.psutil.Error):
                pass
        with self.store.connection() as db:
            db.execute("INSERT INTO resources(created_at,cpu,memory,disk,rss,download_bps,upload_bps) VALUES(?,?,?,?,?,?,?)",
                       (now, cpu, memory, disk, rss, down, up))
            db.execute("DELETE FROM resources WHERE id <= (SELECT MAX(id)-1200 FROM resources)")

    def _run(self):
        while not self.stop_event.is_set():
            try:
                self.sample()
            except Exception as exc:
                self.store.log("WARNING", "Resource sample unavailable", details=str(exc))
            self.stop_event.wait(self.interval)

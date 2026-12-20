"""Durable bounded crawling with SQLite queue claims and cooperative control."""
from __future__ import annotations

from html.parser import HTMLParser
import json
import re
import sqlite3
import threading
import time
from urllib.parse import urljoin, urlsplit

from .media import ingest_bytes, looks_like_image, MediaError
from .net import SafeFetcher, FetchError, BlockedURL, RobotsDenied, normalize_url
from .providers import DuckDuckGoProvider


class PageParser(HTMLParser):
    """Extract visible image candidates and links; never execute page scripts."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.images = []
        self.links = []
        self.title_parts = []
        self.in_title = False
        self.base = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "base" and not self.base and attrs.get("href"):
            self.base = attrs["href"]
        elif tag in ("img", "source"):
            for key in ("src", "data-src", "data-original", "data-lazy-src"):
                if attrs.get(key):
                    self.images.append((attrs[key], attrs.get("alt", "")))
            for key in ("srcset", "data-srcset"):
                if attrs.get(key):
                    # Data URLs are rejected at the URL normalization boundary.
                    for candidate in attrs[key].split(","):
                        parts = candidate.strip().split()
                        if parts:
                            self.images.append((parts[0], attrs.get("alt", "")))
        elif tag == "meta" and attrs.get("property", attrs.get("name", "")).lower() in ("og:image", "og:image:url", "twitter:image"):
            if attrs.get("content"):
                self.images.append((attrs["content"], ""))
        elif tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)

    @property
    def title(self):
        return " ".join(self.title_parts).strip()[:2000]


def _domain_match(host, domains):
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def domain_allowed(url, config):
    try:
        host = (urlsplit(normalize_url(url)).hostname or "").lower()
    except (ValueError, BlockedURL):
        return False
    allowed = [str(d).lower().strip().lstrip(".").rstrip(".") for d in config.get("allowed_domains", []) if str(d).strip()]
    blocked = [str(d).lower().strip().lstrip(".").rstrip(".") for d in config.get("blocked_domains", []) if str(d).strip()]
    return (not allowed or _domain_match(host, allowed)) and not _domain_match(host, blocked)


def terms_allowed(text, config):
    text = text.casefold()
    required = [str(term).strip().casefold() for term in config.get("include_terms", []) if str(term).strip()]
    excluded = [str(term).strip().casefold() for term in config.get("exclude_terms", []) if str(term).strip()]
    return (not required or any(term in text for term in required)) and not any(term in text for term in excluded)


class Crawler:
    def __init__(self, store, analyzer=None, provider=None, fetcher=None):
        self.store = store
        self.analyzer = analyzer
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.fetcher = fetcher or SafeFetcher(stop_event=self._stop)
        self.provider = provider or DuckDuckGoProvider(self.fetcher)
        self._threads = []
        self._lifecycle = threading.Lock()

    def start(self):
        with self._lifecycle:
            if any(t.is_alive() for t in self._threads):
                return
            self._stop.clear()
            self.recover()
            self._threads = [threading.Thread(target=self._worker, name=f"image-worker-{i + 1}", daemon=True) for i in range(8)]
            for thread in self._threads:
                thread.start()
            self.wake()

    def stop(self, timeout=5):
        self._stop.set()
        self.wake()
        end = time.monotonic() + max(0, timeout)
        for thread in self._threads:
            thread.join(max(0, end - time.monotonic()))

    def wake(self):
        self._wake.set()

    def recover(self):
        """Call before workers start, after acquiring the application process lock."""
        now = time.time()
        with self.store.connection() as db:
            count = db.execute("SELECT COUNT(*) FROM tasks WHERE status='active'").fetchone()[0]
            db.execute("UPDATE tasks SET status='pending',available_at=?,updated_at=? WHERE status='active'", (now, now))
            db.execute("UPDATE jobs SET status='queued',updated_at=? WHERE status='running'", (now,))
        if count:
            self.store.log("WARNING", f"Recovered {count} interrupted queue tasks; completed downloads remain cataloged")

    def _enqueue(self, db, job_id, kind, url, payload, depth, config):
        if kind in ("page", "image"):
            try:
                url = normalize_url(url)
            except BlockedURL:
                return False
            if not domain_allowed(url, config):
                return False
        if db.execute("SELECT COUNT(*) FROM tasks WHERE job_id=?", (job_id,)).fetchone()[0] >= int(config.get("max_tasks", 3000)):
            return False
        if kind == "page" and db.execute("SELECT COUNT(*) FROM tasks WHERE job_id=? AND kind='page'", (job_id,)).fetchone()[0] >= int(config.get("max_pages", 100)):
            return False
        now = time.time()
        changed = db.execute("""INSERT OR IGNORE INTO tasks(job_id,kind,url,payload,depth,status,created_at,updated_at)
                                 VALUES(?,?,?,?,?,'pending',?,?)""",
                             (job_id, kind, url, json.dumps(payload, ensure_ascii=False), depth, now, now)).rowcount
        return bool(changed)

    def seed_job(self, job_id):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not job:
                raise ValueError("Job does not exist")
            config = json.loads(job["config"])
            if job["query"].strip():
                self._enqueue(db, job_id, "search", "ddg:" + job["query"],
                              {"query": job["query"], "page": 1}, 0, config)
            for url in config.get("seed_urls", [])[:100]:
                try:
                    path = urlsplit(normalize_url(url)).path.lower()
                except BlockedURL:
                    continue
                image = bool(re.search(r"\.(?:jpe?g|png|gif|webp|avif|heic|heif|bmp|tiff?)$", path))
                self._enqueue(db, job_id, "image" if image else "page", url,
                              {"title": "", "page_url": url, "root_host": urlsplit(url).hostname}, 0, config)
        self.wake()

    def retry_failed(self, job_id):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not job:
                raise ValueError("Job does not exist")
            if job["status"] in ("running", "queued"):
                raise ValueError("Pause the job before retrying failed tasks")
            now = time.time()
            count = db.execute("UPDATE tasks SET status='pending',attempts=0,available_at=0,error='',updated_at=? WHERE job_id=? AND status='failed'", (now, job_id)).rowcount
            db.execute("UPDATE jobs SET status='queued',failed=0,last_error='',updated_at=? WHERE id=?", (now, job_id))
        self.wake()
        return count

    def _claim(self):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            jobs = db.execute("SELECT * FROM jobs WHERE status IN ('queued','running') ORDER BY updated_at,id").fetchall()
            now = time.time()
            for job in jobs:
                config = json.loads(job["config"])
                active = db.execute("SELECT COUNT(*) FROM tasks WHERE job_id=? AND status='active'", (job["id"],)).fetchone()[0]
                if job["downloaded"] >= int(config.get("max_images", 200)):
                    db.execute("UPDATE tasks SET status='skipped',error='Job image limit reached',updated_at=? WHERE job_id=? AND status='pending' AND kind!='analyze'", (now, job["id"]))
                if active >= max(1, min(8, int(config.get("workers", 3)))):
                    continue
                task = db.execute("SELECT * FROM tasks WHERE job_id=? AND status='pending' AND available_at<=? ORDER BY CASE kind WHEN 'image' THEN 0 WHEN 'analyze' THEN 1 WHEN 'page' THEN 2 ELSE 3 END,id LIMIT 1", (job["id"], now)).fetchone()
                if task:
                    db.execute("UPDATE tasks SET status='active',attempts=attempts+1,updated_at=? WHERE id=?", (now, task["id"]))
                    db.execute("UPDATE jobs SET status='running',updated_at=? WHERE id=?", (now, job["id"]))
                    out = dict(task)
                    out["attempts"] += 1
                    out["config"] = config
                    out["payload"] = json.loads(out["payload"])
                    return out
                pending = db.execute("SELECT COUNT(*) FROM tasks WHERE job_id=? AND status='pending'", (job["id"],)).fetchone()[0]
                if not active and not pending:
                    failed = db.execute("SELECT COUNT(*) FROM tasks WHERE job_id=? AND status='failed'", (job["id"],)).fetchone()[0]
                    db.execute("UPDATE jobs SET status=?,failed=?,updated_at=? WHERE id=?", ("error" if failed else "completed", failed, now, job["id"]))
        return None

    def _worker(self):
        while not self._stop.is_set():
            try:
                task = self._claim()
            except Exception as exc:
                self.store.log("ERROR", "Worker queue claim failed", details=str(exc))
                self._stop.wait(1)
                continue
            if not task:
                self._wake.wait(0.4)
                self._wake.clear()
                continue
            try:
                if self._stop.is_set():
                    raise FetchError("Worker stopped", retryable=True)
                outcome = self._process(task)
                with self.store.connection() as db:
                    db.execute("UPDATE tasks SET status=?,error=?,updated_at=? WHERE id=?", (outcome or "done", "", time.time(), task["id"]))
            except Exception as exc:
                self._failure(task, exc)
            finally:
                self.wake()

    def _failure(self, task, exc):
        now = time.time()
        message = str(exc)[:4000]
        if self._stop.is_set():
            status, available, level = "pending", now, "INFO"
        elif isinstance(exc, (RobotsDenied, BlockedURL)):
            status, available, level = "skipped", now, "WARNING"
        elif isinstance(exc, FetchError) and exc.retryable and task["attempts"] < 3:
            status, available, level = "pending", now + max(exc.retry_after, min(300, 5 * (2 ** task["attempts"]))), "WARNING"
        else:
            status, available, level = "failed", now, "ERROR"
        with self.store.connection() as db:
            job = db.execute("SELECT status FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
            if job and job["status"] == "cancelled":
                status = "skipped"
            db.execute("UPDATE tasks SET status=?,available_at=?,error=?,updated_at=? WHERE id=?", (status, available, message, now, task["id"]))
            db.execute("UPDATE jobs SET last_error=?,failed=failed+?,updated_at=? WHERE id=?", (message, int(status == "failed"), now, task["job_id"]))
        self.store.log(level, f"{task['kind'].capitalize()} task {task['id']}: {message}", job_id=task["job_id"],
                       details={"url": task["url"], "state": status, "attempt": task["attempts"]})

    def _process(self, task):
        with self.store.connection() as db:
            job = db.execute("SELECT status FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
        if not job or job["status"] == "cancelled":
            return "skipped"
        if task["kind"] == "search":
            self._search(task)
        elif task["kind"] == "page":
            self._page(task)
        elif task["kind"] == "image":
            self._image(task)
        elif task["kind"] == "analyze":
            if self.analyzer:
                self.analyzer(int(task["payload"]["image_id"]))
            else:
                with self.store.connection() as db:
                    db.execute("UPDATE images SET analysis_status='unavailable',analysis_error='Recognition runtime is not configured' WHERE id=?", (task["payload"]["image_id"],))
        else:
            raise ValueError("Unknown queue task kind")
        return "done"

    def _search(self, task):
        config, payload = task["config"], task["payload"]
        result = self.provider.search(payload["query"], cursor=payload.get("cursor"),
                                      safesearch=config.get("safesearch", "moderate"),
                                      delay=config.get("per_host_delay", 2))
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            for item in result.get("results", []):
                image_url, page_url, title = item.get("image", ""), item.get("url", ""), item.get("title", "")
                if not terms_allowed(title + " " + image_url + " " + page_url, config):
                    db.execute("UPDATE jobs SET filtered=filtered+1 WHERE id=?", (task["job_id"],))
                    continue
                if image_url:
                    self._enqueue(db, task["job_id"], "image", image_url, {"title": title, "page_url": page_url}, 0, config)
                if config.get("follow_pages", True) and page_url:
                    self._enqueue(db, task["job_id"], "page", page_url,
                                  {"title": title, "root_host": urlsplit(page_url).hostname}, 0, config)
            page = int(payload.get("page", 1))
            if result.get("next") is not None and page < min(100, int(config.get("max_pages", 100))):
                cursor = result["next"]
                self._enqueue(db, task["job_id"], "search", "ddg:" + payload["query"] + ":" + json.dumps(cursor, sort_keys=True),
                              {"query": payload["query"], "cursor": cursor, "page": page + 1}, 0, config)
        self.store.log("INFO", f"DuckDuckGo page {payload.get('page', 1)} returned {len(result.get('results', []))} image candidates", job_id=task["job_id"])

    def _fetch(self, task, max_bytes):
        config = task["config"]
        root_host = task["payload"].get("root_host")
        enforce_root = task["kind"] == "page" and task["depth"] > 0 and config.get("same_domain", True) and root_host
        def permitted(url):
            if not domain_allowed(url, config):
                return False
            return not enforce_root or urlsplit(url).hostname == root_host
        return self.fetcher.fetch(task["url"], max_bytes=max_bytes,
                                  delay=config.get("per_host_delay", 2), honor_robots=True,
                                  url_policy=permitted)

    def _page(self, task):
        config, payload = task["config"], task["payload"]
        response = self._fetch(task, int(config.get("max_bytes", 20 * 1024 * 1024)))
        mime = response.headers.get("content-type", "").split(";", 1)[0].lower()
        if mime.startswith("image/") or looks_like_image(response.data):
            self._save_image(task, response.data, response.url)
            return
        if mime and mime not in ("text/html", "application/xhtml+xml", "text/plain", "application/octet-stream"):
            raise MediaError("Source URL returned neither a webpage nor a supported image: " + mime)
        if len(response.data) > 5 * 1024 * 1024:
            raise MediaError("HTML source exceeds the 5 MiB page parsing limit")
        if response.data.lstrip().startswith((b"{", b"[")):
            raise MediaError("Source page returned JSON rather than an HTML page")
        parser = PageParser()
        parser.feed(response.text)
        title = parser.title or payload.get("title", "")
        base = urljoin(response.url, parser.base) if parser.base else response.url
        root_host = urlsplit(response.url).hostname if task["depth"] == 0 else (payload.get("root_host") or urlsplit(response.url).hostname)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            for image_url, alt in parser.images:
                absolute = urljoin(base, image_url)
                label = alt or title
                if not terms_allowed(label + " " + absolute, config):
                    db.execute("UPDATE jobs SET filtered=filtered+1 WHERE id=?", (task["job_id"],))
                    continue
                self._enqueue(db, task["job_id"], "image", absolute,
                              {"title": label, "page_url": response.url}, task["depth"], config)
            if task["depth"] < int(config.get("max_depth", 1)):
                for link in parser.links:
                    absolute = urljoin(base, link)
                    try:
                        host = urlsplit(absolute).hostname
                    except ValueError:
                        continue
                    if config.get("same_domain", True) and host != root_host:
                        continue
                    path = urlsplit(absolute).path.lower()
                    if re.search(r"\.(?:zip|pdf|mp4|mp3|exe|dmg|deb|apk|woff2?|css|js)$", path):
                        continue
                    is_image = bool(re.search(r"\.(?:jpe?g|png|gif|webp|avif|heic|heif|bmp|tiff?)$", path))
                    self._enqueue(db, task["job_id"], "image" if is_image else "page", absolute,
                                  {"title": title, "page_url": response.url, "root_host": root_host}, task["depth"] + 1, config)

    def _image(self, task):
        response = self._fetch(task, int(task["config"].get("max_bytes", 20 * 1024 * 1024)))
        self._save_image(task, response.data, response.url)

    def _save_image(self, task, data, resolved_url):
        payload, config = task["payload"], task["config"]
        result = ingest_bytes(self.store, data, title=payload.get("title", ""), source_url=task["url"],
                              page_url=payload.get("page_url", ""), job_id=task["job_id"], config=config)
        if result["status"] == "saved":
            self.store.log("INFO", f"Saved image {result['image_id']}: {payload.get('title', '')[:120]}", job_id=task["job_id"])
        needs_analysis = result["status"] == "saved" or (result["status"] == "duplicate" and result.get("collection_added"))
        if needs_analysis:
            if config.get("analyze", True):
                with self.store.connection() as db:
                    db.execute("BEGIN IMMEDIATE")
                    # A previously analyzed duplicate can newly join a model's
                    # collection. Reuse its durable task instead of letting the
                    # unique URL silently discard the required matching pass.
                    analysis_url = "image:" + str(result["image_id"])
                    refreshed = db.execute(
                        "UPDATE tasks SET status='pending',attempts=0,available_at=0,error='',updated_at=? "
                        "WHERE job_id=? AND kind='analyze' AND url=? AND status IN ('done','failed','skipped')",
                        (time.time(), task["job_id"], analysis_url),
                    ).rowcount
                    if not refreshed:
                        self._enqueue(db, task["job_id"], "analyze", analysis_url,
                                      {"image_id": result["image_id"]}, task["depth"], config)
            elif result["status"] == "saved":
                with self.store.connection() as db:
                    db.execute("UPDATE images SET analysis_status='skipped',analysis_error='Analysis disabled for this job' WHERE id=?", (result["image_id"],))
        elif result["status"] == "filtered":
            self.store.log("INFO", "Filtered image: " + result["reason"], job_id=task["job_id"])

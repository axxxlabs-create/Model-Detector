"""Behavioral tests with real SQLite/files and deterministic network boundaries."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from PIL import Image, PngImagePlugin

from imagedetector.db import Store
from imagedetector.crawler import Crawler, PageParser, domain_allowed, terms_allowed
from imagedetector.media import ingest_bytes, MediaError
from imagedetector.net import FetchError, FetchResponse, BlockedURL
from imagedetector.providers import DuckDuckGoProvider, SearchUnavailable


def picture(color="red", size=(64, 48), comment=None):
    img = Image.new("RGB", size, color)
    img.putpixel((4, 7), (123, 12, 245))
    data = BytesIO()
    meta = PngImagePlugin.PngInfo()
    if comment:
        meta.add_text("comment", comment)
    img.save(data, format="PNG", pnginfo=meta)
    return data.getvalue()


class FakeFetcher:
    def __init__(self, mapping):
        self.mapping = mapping
        self.calls = []
        self.lock = threading.Lock()

    def fetch(self, url, **kwargs):
        with self.lock:
            self.calls.append(url)
        if kwargs.get("url_policy") and not kwargs["url_policy"](url):
            raise AssertionError("Crawler violated domain policy")
        value = self.mapping[url]
        if isinstance(value, BaseException):
            raise value
        if isinstance(value, FetchResponse):
            return value
        return FetchResponse(value, url, 200, {"content-type": "image/png" if value.startswith(b"\x89PNG") else "text/html"})


class FakeProvider:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def search(self, query, cursor=None, **kwargs):
        self.calls.append((query, cursor))
        return self.pages[0 if cursor is None else cursor["s"]]


class CatalogCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(self.temp.name)
        self.crawlers = []

    def tearDown(self):
        for crawler in self.crawlers:
            crawler.stop()
        for handler in self.store._logger.handlers[:]:
            handler.close()
            self.store._logger.removeHandler(handler)
        self.temp.cleanup()

    def job(self, query="", **config):
        defaults = {"workers": 3, "max_images": 50, "max_pages": 20, "max_depth": 1, "max_tasks": 100,
                    "min_width": 0, "min_height": 0, "analyze": False, "per_host_delay": 0.5,
                    "near_duplicate_distance": 0, "seed_urls": []}
        defaults.update(config)
        now = time.time()
        with self.store.connection() as db:
            cursor = db.execute("INSERT INTO jobs(name,query,status,config,created_at,updated_at) VALUES(?,?,'queued',?,?,?)",
                                ("fixture", query, json.dumps(defaults), now, now))
            return cursor.lastrowid, defaults

    def wait_done(self, job_id, timeout=6):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self.store.connection() as db:
                job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
            if job["status"] in ("completed", "error"):
                return job
            time.sleep(0.03)
        self.fail("Job failed to finish: " + repr(job))

    def crawler(self, **kwargs):
        crawler = Crawler(self.store, **kwargs)
        self.crawlers.append(crawler)
        return crawler


class MediaTests(CatalogCase):
    def test_actual_mime_and_stripped_metadata(self):
        result = ingest_bytes(self.store, picture(comment="private metadata"), title="photo.jpg", source_url="https://example.test/looks-like.json")
        self.assertEqual(result["status"], "saved")
        with self.store.connection() as db:
            image = db.execute("SELECT * FROM images WHERE id=?", (result["image_id"],)).fetchone()
        self.assertEqual(image["mime"], "image/jpeg")
        with Image.open(self.store.image_path(image)) as opened:
            self.assertEqual(opened.format, "JPEG")
            self.assertNotIn("comment", opened.info)
            self.assertEqual(opened.size, (64, 48))
        self.assertTrue((self.store.root / image["thumb_path"]).is_file())

    def test_pixel_dedupe_preserves_sources(self):
        a = ingest_bytes(self.store, picture(comment="one"), source_url="https://a.test/a")
        b = ingest_bytes(self.store, picture(comment="two"), source_url="https://b.test/b")
        self.assertEqual(a["image_id"], b["image_id"])
        self.assertEqual(b["status"], "duplicate")
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM image_sources").fetchone()[0], 2)

    def test_duplicate_same_url_is_associated_with_each_job(self):
        first_job, config = self.job()
        second_job, other_config = self.job()
        first = ingest_bytes(self.store, picture(), source_url="https://photos.test/a.png", job_id=first_job, config=config)
        second = ingest_bytes(self.store, picture(), source_url="https://photos.test/a.png", job_id=second_job, config=other_config)
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(first["image_id"], second["image_id"])
        with self.store.connection() as db:
            pairs = [tuple(row) for row in db.execute("SELECT job_id,image_id FROM job_images ORDER BY job_id")]
            self.assertEqual(pairs, [(first_job, first["image_id"]), (second_job, first["image_id"])])
            db.execute("DELETE FROM jobs WHERE id=?", (first_job,))
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM job_images WHERE job_id=?", (second_job,)).fetchone()[0], 1)

    def test_html_and_dimension_filters(self):
        with self.assertRaisesRegex(MediaError, "HTML"):
            ingest_bytes(self.store, b"<html>sign in</html>")
        with self.assertRaises(MediaError):
            ingest_bytes(self.store, b"not a picture")
        result = ingest_bytes(self.store, picture(), config={"min_width": 100})
        self.assertEqual(result["status"], "filtered")
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 0)

    def test_metadata_filters_apply_to_all_ingestion_paths(self):
        for config, title, source in [({"exclude_terms": ["logo"]}, "Gallery", "https://photos.test/logo.png"),
                                      ({"include_terms": ["bird"]}, "A cat", "https://photos.test/cat.png")]:
            result = ingest_bytes(self.store, picture(), title=title, source_url=source, config=config)
            self.assertEqual(result["status"], "filtered")
        result = ingest_bytes(self.store, picture(), title="A bird", config={"include_terms": ["bird"], "exclude_terms": ["logo"]})
        self.assertEqual(result["status"], "saved")

    def test_maximum_images_is_atomic_under_parallel_ingestion(self):
        job_id, config = self.job(max_images=2)
        payloads = [picture(color=(i * 20, i * 9, i * 3)) for i in range(8)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda data: ingest_bytes(self.store, data, job_id=job_id, config=config), payloads))
        self.assertEqual(sum(x["status"] == "saved" for x in results), 2)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT downloaded FROM jobs WHERE id=?", (job_id,)).fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 2)
        self.assertEqual(list(self.store.root.rglob("*.part")), [])

    def test_exact_duplicate_race_creates_one_file(self):
        data = picture()
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: ingest_bytes(self.store, data), range(6)))
        self.assertEqual(sum(x["status"] == "saved" for x in results), 1)
        self.assertEqual(len(list((self.store.root / "media").rglob("*.jpg"))), 1)


class CrawlerTests(CatalogCase):
    def test_recursive_search_crawl_dedupes_and_respects_depth(self):
        provider = FakeProvider([{ "results": [{"image": "https://photos.test/a.jpg", "url": "https://photos.test/page", "title": "red bird"}], "next": None}])
        fetcher = FakeFetcher({
            "https://photos.test/a.jpg": picture("red"),
            "https://photos.test/page": b'<title>Bird gallery</title><img src="/a-copy.png"><img data-src="/b.png"><a href="/next">Next</a><a href="https://outside.test/no">Outside</a>',
            "https://photos.test/a-copy.png": picture("red", comment="metadata variant"),
            "https://photos.test/b.png": picture("blue"),
            "https://photos.test/next": b'<img src="/c.png"><a href="/too-deep">Deeper</a>',
            "https://photos.test/c.png": picture("green"),
        })
        job_id, _ = self.job("birds")
        crawler = self.crawler(provider=provider, fetcher=fetcher)
        crawler.seed_job(job_id)
        crawler.start()
        job = self.wait_done(job_id)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["downloaded"], 3)
        self.assertEqual(job["duplicates"], 1)
        self.assertNotIn("https://photos.test/too-deep", fetcher.calls)
        self.assertNotIn("https://outside.test/no", fetcher.calls)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE status IN ('active','pending')").fetchone()[0], 0)

    def test_extensionless_octet_stream_seed_is_decoded_as_image(self):
        url = "https://photos.test/image?id=7"
        response = FetchResponse(picture("orange"), url, 200, {"content-type": "application/octet-stream"})
        fetcher = FakeFetcher({url: response})
        job_id, _ = self.job(seed_urls=[url])
        crawler = self.crawler(fetcher=fetcher)
        crawler.seed_job(job_id)
        crawler.start()
        job = self.wait_done(job_id)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["downloaded"], 1)

    def test_canonical_root_redirect_updates_site_and_descendant_escape_is_blocked(self):
        initial = "https://photos.test/gallery"
        canonical = "https://www.photos.test/gallery"
        redirected = FetchResponse(b'<img src="/a.png"><a href="/next">Next</a>', canonical, 200, {"content-type": "text/html"})
        offsite = FetchResponse(b'<img src="/forbidden.png">', "https://outside.test/escaped", 200, {"content-type": "text/html"})
        class RedirectFetcher(FakeFetcher):
            def fetch(self, url, **kwargs):
                result = super().fetch(url, **kwargs)
                if kwargs.get("url_policy") and not kwargs["url_policy"](result.url):
                    raise BlockedURL("Redirect escapes page domain")
                return result
        fetcher = RedirectFetcher({initial: redirected, "https://www.photos.test/a.png": picture(), "https://www.photos.test/next": offsite})
        job_id, _ = self.job(seed_urls=[initial])
        crawler = self.crawler(fetcher=fetcher)
        crawler.seed_job(job_id)
        crawler.start()
        job = self.wait_done(job_id)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["downloaded"], 1)
        self.assertIn("https://www.photos.test/next", fetcher.calls)
        self.assertNotIn("https://outside.test/forbidden.png", fetcher.calls)
        with self.store.connection() as db:
            task = db.execute("SELECT status,error FROM tasks WHERE url='https://www.photos.test/next'").fetchone()
            self.assertEqual(task["status"], "skipped")
            self.assertIn("domain", task["error"])

    def test_restart_reclaims_active_without_refetching_done(self):
        job_id, _ = self.job(seed_urls=["https://photos.test/a.png", "https://photos.test/b.png"])
        fetcher = FakeFetcher({"https://photos.test/a.png": picture("red"), "https://photos.test/b.png": picture("blue")})
        first = self.crawler(fetcher=fetcher)
        first.seed_job(job_id)
        task = first._claim()
        first._process(task)
        with self.store.connection() as db:
            db.execute("UPDATE tasks SET status='done' WHERE id=?", (task["id"],))
        interrupted = first._claim()
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT status FROM tasks WHERE id=?", (interrupted["id"],)).fetchone()[0], "active")
        second = self.crawler(fetcher=fetcher)
        second.start()
        job = self.wait_done(job_id)
        self.assertEqual(job["downloaded"], 2)
        self.assertEqual(fetcher.calls.count("https://photos.test/a.png"), 1)
        self.assertEqual(fetcher.calls.count("https://photos.test/b.png"), 1)

    def test_failure_is_visible_and_bulk_retry_preserves_successes(self):
        job_id, _ = self.job(seed_urls=["https://photos.test/a.png", "https://photos.test/b.png"])
        fetcher = FakeFetcher({"https://photos.test/a.png": picture("red"), "https://photos.test/b.png": FetchError("HTTP 404", status=404)})
        crawler = self.crawler(fetcher=fetcher)
        crawler.seed_job(job_id)
        crawler.start()
        job = self.wait_done(job_id)
        self.assertEqual(job["status"], "error")
        self.assertEqual(job["failed"], 1)
        fetcher.mapping["https://photos.test/b.png"] = picture("blue")
        self.assertEqual(crawler.retry_failed(job_id), 1)
        job = self.wait_done(job_id)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["downloaded"], 2)
        self.assertEqual(fetcher.calls.count("https://photos.test/a.png"), 1)

    def test_paused_job_is_not_claimed_and_worker_limit_enforced(self):
        job_id, _ = self.job(workers=1, seed_urls=["https://photos.test/a.png", "https://photos.test/b.png"])
        crawler = self.crawler()
        crawler.seed_job(job_id)
        with self.store.connection() as db:
            db.execute("UPDATE jobs SET status='paused' WHERE id=?", (job_id,))
        self.assertIsNone(crawler._claim())
        with self.store.connection() as db:
            db.execute("UPDATE jobs SET status='queued' WHERE id=?", (job_id,))
        self.assertIsNotNone(crawler._claim())
        self.assertIsNone(crawler._claim())

    def test_domain_and_term_filters(self):
        self.assertTrue(domain_allowed("https://img.example.com/a", {"allowed_domains": ["example.com"]}))
        self.assertFalse(domain_allowed("https://badexample.com/a", {"allowed_domains": ["example.com"]}))
        self.assertFalse(domain_allowed("https://ads.example.com/a", {"blocked_domains": ["example.com"]}))
        self.assertTrue(terms_allowed("Blue bird in park", {"include_terms": ["bird", "cat"]}))
        self.assertFalse(terms_allowed("Blue bird logo", {"include_terms": ["bird"], "exclude_terms": ["logo"]}))

    def test_provider_cursor_saved_and_second_page_processed(self):
        provider = FakeProvider([
            {"results": [{"image": "https://photos.test/a.png", "title": "a"}], "next": {"s": 1}},
            {"results": [{"image": "https://photos.test/b.png", "title": "b"}], "next": None},
        ])
        fetcher = FakeFetcher({"https://photos.test/a.png": picture("red"), "https://photos.test/b.png": picture("blue")})
        job_id, _ = self.job("birds")
        crawler = self.crawler(fetcher=fetcher, provider=provider)
        crawler.seed_job(job_id)
        crawler.start()
        job = self.wait_done(job_id)
        self.assertEqual(job["downloaded"], 2)
        self.assertEqual(provider.calls, [("birds", None), ("birds", {"s": 1})])


class ProviderTests(unittest.TestCase):
    def test_ddg_adapter_refreshes_token_and_persists_only_offset(self):
        class ProviderFetcher:
            def __init__(self):
                self.urls = []
            def fetch(self, url, **kwargs):
                self.urls.append(url)
                if "/i.js?" not in url:
                    return FetchResponse(b'vqd="4-fresh-token"', url, 200, {})
                return FetchResponse(json.dumps({"results": [{"image": "https://images.test/a.png", "title": "Bird"}],
                                                "next": "i.js?s=200&vqd=secret"}).encode(), url, 200, {})
        fetcher = ProviderFetcher()
        result = DuckDuckGoProvider(fetcher).search("birds", cursor={"s": 100})
        self.assertEqual(result["next"], {"s": 200})
        self.assertIn("vqd=4-fresh-token", fetcher.urls[-1])
        self.assertIn("s=100", fetcher.urls[-1])
        self.assertEqual(result["results"][0]["image"], "https://images.test/a.png")

    def test_challenge_never_becomes_an_empty_success(self):
        fetcher = FakeFetcher({"https://duckduckgo.com/?q=birds&iax=images&ia=images": b"<html>captcha</html>"})
        with self.assertRaises(SearchUnavailable):
            DuckDuckGoProvider(fetcher).search("birds")


if __name__ == "__main__":
    unittest.main()

"""Optional browser workflow check against the real local HTTP application.

Run with IMAGEDETECTOR_BROWSER_TEST=1 python -m unittest discover -s tests -p test_browser.py -v.
Requires Python Playwright and Chromium. No public-network requests are made:
the real queue is manipulated through the UI with the crawler workers stopped.
Crawler execution and lifecycle are verified independently in the other tests.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest

from PIL import Image

from imagedetector.auth import password_hash
from imagedetector.db import Store
from imagedetector.server import Application, Server


@unittest.skipUnless(os.environ.get("IMAGEDETECTOR_BROWSER_TEST") == "1", "optional Chromium workflow; set IMAGEDETECTOR_BROWSER_TEST=1")
class BrowserWorkflowTests(unittest.TestCase):
    def test_workspace_desktop_and_mobile(self):
        try:
            from playwright.sync_api import sync_playwright, expect
        except ImportError:
            self.skipTest("Python Playwright is not installed")
        executable = os.environ.get("IMAGEDETECTOR_CHROMIUM") or shutil.which("chromium") or shutil.which("chromium-browser")
        password = "FixtureOnlyPassphrase-2026"
        with tempfile.TemporaryDirectory(prefix="image-detector-browser-") as temp:
            store = Store(temp)
            store.set_setting("auth_password", password_hash(password))
            app = Application(store, start_workers=False)
            server = Server(("127.0.0.1", 0), app)
            serving = threading.Thread(target=server.serve_forever, daemon=True)
            serving.start()
            app.resources.start()
            try:
                with sync_playwright() as playwright:
                    kwargs = {"headless": True}
                    if executable:
                        kwargs["executable_path"] = executable
                    browser = playwright.chromium.launch(**kwargs)
                    try:
                        page = browser.new_page(viewport={"width": 1440, "height": 1000})
                        page.set_default_timeout(10000)
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.on("dialog", lambda dialog: dialog.accept())
                        page.goto(f"http://127.0.0.1:{server.server_port}")
                        page.locator("#password").fill(password)
                        page.locator("#login-form button").click()
                        expect(page.locator("#overview-stats")).to_be_visible()
                        expect(page.locator("#resource-chart")).to_be_visible()
                        self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))

                        # Actual subject CRUD and approved-reference flag.
                        page.locator("a[data-route=models]").click()
                        page.locator("#add-model").click()
                        page.locator("#model-name").fill("Fixture Subject")
                        page.locator("#model-notes").fill("Internal browser verification fixture")
                        page.locator("#model-tags").fill("fixture, mountain")
                        page.locator("[name=consent]").check()
                        page.locator("#model-form button[type=submit]").click()
                        expect(page.locator(".model-card")).to_have_count(1)
                        page.locator("[data-edit-model]").click()
                        page.locator("#model-name").fill("Edited Fixture Subject")
                        page.locator("#model-form button[type=submit]").click()
                        expect(page.locator(".model-card h2")).to_have_text("Edited Fixture Subject")

                        # Binary uploads go through real Pillow validation and deduplication.
                        page.locator("a[data-route=search]").click()
                        page.locator("#upload-input").wait_for(state="attached")
                        data = io.BytesIO()
                        Image.new("RGB", (440, 330), (120, 40, 80)).save(data, format="PNG")
                        fixture = {"name": "fixture.png", "mimeType": "image/png", "buffer": data.getvalue()}
                        page.locator("#upload-input").set_input_files(fixture)
                        expect(page.locator(".image-card")).to_have_count(1)
                        expect(page.locator("#upload-status")).to_contain_text("1 saved")
                        page.locator("#upload-input").set_input_files(fixture)
                        expect(page.locator("#upload-status")).to_contain_text("1 duplicates")
                        expect(page.locator(".image-card")).to_have_count(1)

                        page.locator("[data-open-image]").click()
                        page.locator("#image-title").fill("Mountain fixture")
                        page.locator("#image-tags").fill("mountain, fixture")
                        page.locator("#image-model").select_option(label="Edited Fixture Subject")
                        page.locator("#image-edit-form button[type=submit]").click()
                        expect(page.locator("#modal-title")).to_have_text("Mountain fixture")
                        page.locator("#detail-relevant").click()
                        expect(page.locator("#detail-relevant")).to_have_attribute("aria-pressed", "true")
                        page.locator("#modal-close").click()
                        page.locator("#search-query").fill("mountain")
                        page.locator("#search-form button[type=submit]").click()
                        expect(page.locator("#result-count")).to_contain_text("matching")
                        expect(page.locator(".image-card")).to_have_count(1)
                        page.locator("#toggle-filters").click()
                        page.locator("#filter-width").fill("800")
                        page.locator("#search-form button[type=submit]").click()
                        expect(page.locator(".image-card")).to_have_count(0)
                        page.locator("#clear-filters").click()
                        expect(page.locator(".image-card")).to_have_count(1)

                        # Draft logical rules can be previewed before persisting or rebuilding.
                        page.locator("a[data-route=tagging]").click()
                        page.locator("#tag-min-confidence").fill("0.6")
                        page.locator("#tag-model-min-images").fill("1")
                        page.locator("#tag-model-min-fraction").fill("20")
                        page.locator("#add-tag-rule").click()
                        page.locator("#rule-name").fill("Fixture profile context")
                        page.locator("#rule-model-tags").fill("fixture")
                        page.locator("#rule-emit-tags").fill("context:fixture")
                        page.locator("#tag-rule-form button[type=submit]").click()
                        expect(page.locator("#tag-rules-list")).to_contain_text("Fixture profile context")
                        expect(page.locator("#rebuild-tags")).to_be_disabled()
                        page.locator("#tag-preview-image").fill("1")
                        page.locator("#tag-preview-form button[type=submit]").click()
                        expect(page.locator("#tag-preview-result")).to_contain_text("context:fixture")
                        expect(page.locator("#tag-preview-result")).to_contain_text("Not saved")
                        page.locator("#tagging-form button[type=submit]").click()
                        expect(page.locator("#rebuild-tags")).to_be_enabled()
                        page.locator("#rebuild-tags").click()
                        expect(page.locator("#tagging-status-badge")).to_have_text("Finished")
                        page.locator("a[data-route=search]").click()
                        expect(page.locator(".image-card .tag.automatic").first).to_be_visible()
                        page.locator("[data-open-image]").click()
                        expect(page.locator("#modal-content")).to_contain_text("context:fixture")
                        expect(page.locator("#image-tags")).to_have_value("mountain, fixture")
                        page.locator("#retag-image").click()
                        expect(page.locator("#retag-image")).to_be_enabled()
                        page.locator("#modal-close").click()

                        # Real HTTP job creation and durable queue transitions; no live search.
                        page.locator("a[data-route=jobs]").click()
                        page.locator("#new-job").click()
                        page.locator("#name").fill("Browser collection fixture")
                        page.locator("#query").fill("mountain fixture")
                        page.locator("#job-form button[type=submit]").click()
                        expect(page.locator("#jobs-list tbody tr")).to_have_count(1)
                        page.locator("#jobs-list [data-action=pause]").click()
                        expect(page.locator("#jobs-list .badge.paused")).to_be_visible()
                        page.locator("#jobs-list [data-action=details]").click()
                        page.locator("#job-details [data-action=edit]").click()
                        page.locator("#name").fill("Edited browser collection")
                        page.locator("#max_images").fill("25")
                        page.locator("#job-form button[type=submit]").click()
                        expect(page.locator(".job-name")).to_have_text("Edited browser collection")
                        page.locator("#jobs-list [data-action=resume]").click()
                        expect(page.locator("#jobs-list .badge.queued")).to_be_visible()
                        page.locator("#jobs-list [data-action=details]").click()
                        page.locator("#job-details [data-action=cancel]").click()
                        expect(page.locator("#job-details .badge.cancelled")).to_be_visible()
                        page.locator("#job-details [data-action=clone]").click()
                        expect(page.locator("#jobs-list tbody tr")).to_have_count(2)
                        page.locator("#job-details [data-action=delete]").click()
                        expect(page.locator("#jobs-list tbody tr")).to_have_count(1)

                        page.locator("a[data-route=recognition]").click()
                        page.locator("#face_threshold").fill("0.6")
                        page.locator("#settings-form button[type=submit]").click()
                        expect(page.locator("#face_threshold")).to_have_value("0.6")
                        page.locator("a[data-route=logs]").click()
                        expect(page.locator(".log-entry").first).to_be_visible()
                        page.locator("#pause-logs").click()
                        expect(page.locator("#pause-logs")).to_contain_text("Resume view")
                        page.locator("#log-level").select_option("ERROR")
                        page.locator("#log-level").select_option("")
                        page.locator("#pause-logs").click()

                        page.set_viewport_size({"width": 390, "height": 844})
                        page.locator("#menu-button").click()
                        page.locator("a[data-route=overview]").click()
                        expect(page.locator("#overview-stats")).to_be_visible()
                        self.assertFalse(page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
                        self.assertEqual(page.locator("#menu-button").get_attribute("aria-expanded"), "false")
                        if os.environ.get("IMAGEDETECTOR_SCREENSHOTS"):
                            screenshots = Path(os.environ["IMAGEDETECTOR_SCREENSHOTS"])
                            screenshots.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(screenshots / "mobile-overview.png"), full_page=True)
                            page.set_viewport_size({"width": 1440, "height": 1000})
                            page.screenshot(path=str(screenshots / "desktop-overview.png"), full_page=True)
                        page.locator("#menu-button").click() if page.viewport_size["width"] < 760 else None
                        page.locator("a[data-route=models]").click()
                        page.locator("[data-edit-model]").click()
                        page.locator("#delete-model").click()
                        expect(page.locator(".model-card")).to_have_count(0)
                        self.assertEqual(errors, [], "Browser reported JavaScript errors")
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()
                serving.join(timeout=5)
                app.close()


if __name__ == "__main__":
    unittest.main()

"""Scheduled monitoring uses actual SQLite and a deterministic search boundary."""

from concurrent.futures import ThreadPoolExecutor
import json
import tempfile
import threading
import time
import unittest

from imagedetector.db import Store
from imagedetector.monitoring import (DEFAULT_PROFILE, ENGINE_IDS, MONITOR_SCHEMA,
                                     Monitoring, build_queries, result_signals)


class FixtureRegistry:
    def __init__(self):
        self.available = {"duckduckgo", "google"}
        self.calls = []
        self.hook = None
        self.result = None

    def catalog(self):
        return [{"id": engine, "name": engine.title(), "provider": "fixture", "mode": "test",
                 "available": engine in self.available, "reason": "" if engine in self.available else "Credentials not configured"}
                for engine in ENGINE_IDS]

    def search(self, engine, query, limit=10):
        self.calls.append((engine, query, limit))
        if self.hook:
            self.hook()
        if callable(self.result):
            return self.result(engine, query, limit)
        if self.result is not None:
            return self.result
        return {"engine": engine, "provider": "fixture", "mode": "test", "status": "completed", "error": "",
                "results": [{"url": "https://example.org/posts/42?utm_source=" + engine,
                             "title": "Example Model public post", "snippet": "@example.second appears in this result."}]}


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(self.directory.name)
        with self.store.connection() as db:
            db.executescript(MONITOR_SCHEMA)
        self.now = 1000000.0
        self.registry = FixtureRegistry()
        self.monitor = Monitoring(self.store, registry=self.registry, clock=lambda: self.now)
        self.model_id = self.model()

    def tearDown(self):
        self.monitor.stop()
        for handler in self.store._logger.handlers[:]:
            handler.close()
            self.store._logger.removeHandler(handler)
        self.directory.cleanup()

    def model(self, name="Example Model", **fields):
        with self.store.connection() as db:
            count = db.execute("SELECT COUNT(*) FROM models").fetchone()[0]
            return db.execute("INSERT INTO models(name,aliases,phone_numbers,email_addresses,social_accounts,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                              (name, json.dumps(fields.get("aliases", [])), json.dumps(fields.get("phone_numbers", [])),
                               json.dumps(fields.get("email_addresses", [])), json.dumps(fields.get("social_accounts", [])),
                               self.now + count / 1000, self.now)).lastrowid

    def configure(self, **changes):
        return self.monitor.configure(self.model_id, {"engines": ["duckduckgo"], **changes})

    def finish(self, run_id):
        for _ in range(200):
            run = self.monitor.run(run_id)
            if run["status"] not in ("queued", "running"):
                return run
            self.monitor.process_once()
        self.fail("Fixture run did not complete")

    def finding(self):
        return self.monitor.findings(self.model_id)["findings"][0]

    def test_query_plan_includes_all_identifiers_and_repeated_platform_accounts(self):
        model_id = self.model(name='Example "Quoted" Name', aliases=["First Alias", "first alias"],
                              phone_numbers=["+1 (555) 010-1234 ext. 9"], email_addresses=["model@example.com"],
                              social_accounts=[{"platform": "Instagram", "username": "@example.first"},
                                               {"platform": "Instagram", "username": "@example.second"}])
        self.monitor.configure(model_id, {"include_emails": True})
        preview = self.monitor.query_preview(model_id)
        values = {row["value"] for row in preview["queries"]}
        self.assertTrue({"Example Quoted Name", "First Alias", "+1 (555) 010-1234 ext. 9", "15550101234",
                         "model@example.com", "@example.first", "@example.second"} <= values)
        self.assertEqual(preview["omitted"], 0)
        self.assertEqual(len(preview["queries"]), 7)
        self.assertEqual(preview["calls_count"], 56)
        for entry in preview["queries"]:
            self.assertTrue(entry["query"].startswith('"') and entry["query"].endswith('"'))
            self.assertEqual(len(entry["links"]), 8)
            self.assertTrue(all(link["url"].startswith("https://") for link in entry["links"]))

    def test_smaller_query_cap_discloses_omitted_identifiers_in_preview_and_run(self):
        with self.store.connection() as db:
            db.execute('UPDATE models SET aliases=? WHERE id=?', (json.dumps(["First Alias", "Second Alias"]), self.model_id))
        profile = self.configure(max_queries=1)
        self.assertEqual(profile["query_preview"]["omitted"], 2)
        run = self.monitor.run_now(self.model_id)
        self.assertEqual((run["total_queries"], run["omitted_queries"], run["task_count"]), (3, 2, 1))
        self.assertIn("omits 2", run["warnings"][0])
        self.assertEqual(self.finish(run["id"])["status"], "partial")

    def test_profile_defaults_validation_and_empty_plan_are_atomic(self):
        profile = self.monitor.profile(self.model_id)
        self.assertFalse(profile["enabled"])
        self.assertEqual(profile["interval_hours"], 24)
        self.assertEqual(profile["engines"], list(ENGINE_IDS))
        self.assertFalse(profile["include_emails"])
        self.configure(interval_hours=12)
        for changes in ({"interval_hours": 0}, {"interval_hours": True}, {"engines": []}, {"engines": ["unknown"]},
                        {"enabled": "true"}, {"flag_terms": "not list"}, {"max_queries": 401}, {"unexpected": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.monitor.configure(self.model_id, changes)
        self.assertEqual(self.monitor.profile(self.model_id)["interval_hours"], 12)
        disabled = {key: False for key in DEFAULT_PROFILE if key.startswith("include_")}
        with self.assertRaises(ValueError):
            self.monitor.configure(self.model_id, {**disabled, "enabled": True})
        self.assertTrue(self.monitor.profile(self.model_id)["include_name"])

    def test_daily_schedule_is_due_once_and_manual_start_deduplicates_active_run(self):
        self.configure(enabled=True)
        self.assertTrue(self.monitor.process_once())
        runs = self.monitor.runs(self.model_id)
        self.assertEqual(len(runs), 1)
        self.assertEqual((runs[0]["trigger"], runs[0]["status"]), ("scheduled", "completed"))
        self.assertFalse(self.monitor.process_once())
        self.now += 24 * 3600
        self.assertTrue(self.monitor.process_once())
        self.assertEqual(len(self.monitor.runs(self.model_id)), 2)
        active = self.monitor.run_now(self.model_id)
        again = self.monitor.run_now(self.model_id)
        self.assertEqual(active["id"], again["id"])
        self.assertEqual(self.monitor.profile(self.model_id)["next_run_at"], self.now + 24 * 3600)

    def test_pause_cancels_scheduled_inflight_result_but_explicit_run_is_available(self):
        self.configure(enabled=True)
        self.registry.hook = lambda: self.monitor.configure(self.model_id, {"enabled": False})
        self.assertTrue(self.monitor.process_once())
        run = self.monitor.runs(self.model_id)[0]
        self.assertEqual(run["status"], "cancelled")
        self.assertEqual(self.monitor.findings(self.model_id)["total"], 0)
        self.registry.hook = None
        manual = self.monitor.run_now(self.model_id)
        self.assertEqual(self.finish(manual["id"])["status"], "completed")
        self.assertFalse(self.monitor.profile(self.model_id)["enabled"])

    def test_partial_coverage_unavailable_engines_and_completed_empty_are_distinct(self):
        self.configure(engines=["duckduckgo", "bing"])
        run = self.finish(self.monitor.run_now(self.model_id)["id"])
        self.assertEqual(run["status"], "partial")
        coverage = {row["engine"]: row for row in run["coverage"]}
        self.assertEqual(coverage["bing"]["status"], "unavailable")
        self.assertEqual(coverage["duckduckgo"]["status"], "completed")
        self.assertEqual(len(self.registry.calls), 1)
        self.configure(engines=["bing"])
        missing = self.monitor.run_now(self.model_id)
        self.assertEqual(missing["status"], "failed")
        self.assertEqual(missing["coverage"][0]["unavailable"], 1)
        self.configure(engines=["duckduckgo"])
        self.registry.result = {"status": "completed", "results": []}
        empty = self.finish(self.monitor.run_now(self.model_id)["id"])
        self.assertEqual(empty["status"], "completed")
        self.assertEqual(empty["finding_count"], 0)

    def test_url_dedup_across_engines_queries_and_rescans_preserves_review(self):
        with self.store.connection() as db:
            db.execute('UPDATE models SET aliases=? WHERE id=?', ('["Example Alias"]', self.model_id))
        self.configure(engines=["google", "duckduckgo"])
        run = self.finish(self.monitor.run_now(self.model_id)["id"])
        self.assertEqual(run["finding_count"], 1)
        hit = self.finding()
        self.assertEqual(set(hit["engines"]), {"google", "duckduckgo"})
        self.assertEqual(hit["url"], "https://example.org/posts/42")
        self.assertEqual(len(self.monitor.finding(hit["id"])["sources"]), 4)
        self.monitor.review([hit["id"]], "irrelevant", notes="Different person with a similar name")
        self.now += 100
        self.finish(self.monitor.run_now(self.model_id)["id"])
        current = self.finding()
        self.assertEqual(current["id"], hit["id"])
        self.assertEqual(current["status"], "irrelevant")
        self.assertEqual(current["notes"], "Different person with a similar name")
        self.assertEqual(current["first_seen"], hit["first_seen"])
        self.assertEqual(current["last_seen"], self.now)

    def test_resolved_result_resurfaces_once_per_run_without_overwriting_decision(self):
        self.configure(engines=["google", "duckduckgo"])
        self.finish(self.monitor.run_now(self.model_id)["id"])
        hit = self.finding()
        self.monitor.review([hit["id"]], "resolved", notes="Publisher addressed the report")
        self.now += 100
        self.finish(self.monitor.run_now(self.model_id)["id"])
        current = self.finding()
        self.assertEqual(current["status"], "resolved")
        self.assertTrue(current["resurfaced"])
        self.assertEqual(current["resurface_count"], 1)
        self.assertEqual(self.monitor.summary()["resurfaced_count"], 1)
        self.monitor.review([hit["id"]], "resolved")
        self.assertFalse(self.finding()["resurfaced"])
        self.assertEqual(self.monitor.summary()["resurfaced_count"], 0)

    def test_review_draft_requires_owner_reason_and_never_claims_sending_or_ownership(self):
        hit = self.monitor.add_finding(self.model_id, "https://example.org/manual", notes="Inspect this")
        with self.assertRaises(ValueError):
            self.monitor.removal_draft(hit["id"])
        rejected = self.monitor.review([hit["id"]], "approved_for_removal")
        self.assertEqual((rejected["updated"], rejected["skipped"]), (0, 1))
        approved = self.monitor.review([hit["id"]], "approved_for_removal", removal_reason="I want this personal information reviewed.")
        self.assertEqual(approved["updated"], 1)
        draft = self.monitor.removal_draft(hit["id"])
        self.assertFalse(draft["sent"])
        self.assertIn("personal information reviewed", draft["body"])
        self.assertIn("[Your name and contact details]", draft["body"])
        self.assertNotIn("copyright owner", draft["body"])
        self.monitor.review([hit["id"]], "submitted", request_reference="Case 123")
        current = self.monitor.finding(hit["id"])
        self.assertEqual(current["submitted_at"], self.now)
        self.assertEqual(current["request_reference"], "Case 123")
        self.assertEqual(self.registry.calls, [])

    def test_manual_urls_are_validated_and_duplicate_add_does_not_reset_review(self):
        for url in ("javascript:alert(1)", "http://localhost/private", "http://127.0.0.1/private", "https://user:pass@example.org/private"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.monitor.add_finding(self.model_id, url)
        hit = self.monitor.add_finding(self.model_id, "https://example.org/manual?utm_medium=test", title="First title", notes="Keep note")
        self.monitor.review([hit["id"]], "irrelevant")
        duplicate = self.monitor.add_finding(self.model_id, "https://example.org/manual", title="New title")
        self.assertEqual(duplicate["id"], hit["id"])
        self.assertEqual((duplicate["status"], duplicate["notes"]), ("irrelevant", "Keep note"))

    def test_recovery_resumes_interrupted_task_and_invalidates_old_attempt(self):
        self.configure()
        run = self.monitor.run_now(self.model_id)
        task_id = run["tasks"][0]["id"]
        with self.store.connection() as db:
            db.execute("UPDATE monitor_tasks SET status='running',attempt_token='old-token',attempts=1 WHERE id=?", (task_id,))
            db.execute("UPDATE monitor_runs SET status='running' WHERE id=?", (run["id"],))
            old_task = dict(db.execute("SELECT t.*,r.model_id,r.model_created_at,r.snapshot FROM monitor_tasks t JOIN monitor_runs r ON r.id=t.run_id WHERE t.id=?", (task_id,)).fetchone())
        resumed = Monitoring(self.store, registry=self.registry, clock=lambda: self.now)
        self.assertEqual(resumed.recover()["recovered_tasks"], 1)
        resumed._record_task(old_task, "old-token", json.loads(old_task["snapshot"]), {"status": "completed", "results": [{"url": "https://example.org/stale"}]})
        self.assertEqual(resumed.findings(self.model_id)["total"], 0)
        self.assertTrue(resumed.process_once())
        self.assertEqual(resumed.run(run["id"])["status"], "completed")
        self.assertNotIn("attempt_token", json.dumps(resumed.run(run["id"])))

    def test_stop_during_request_leaves_resumable_task_without_saving_response(self):
        self.configure()
        run = self.monitor.run_now(self.model_id)
        self.registry.hook = self.monitor.stop
        self.monitor.process_once()
        self.assertEqual(self.monitor.run(run["id"])["status"], "queued")
        self.assertEqual(self.monitor.findings(self.model_id)["total"], 0)
        self.registry.hook = None
        resumed = Monitoring(self.store, registry=self.registry, clock=lambda: self.now)
        resumed.recover()
        resumed.process_once()
        self.assertEqual(resumed.run(run["id"])["status"], "completed")

    def test_reused_model_id_cannot_receive_a_deleted_models_search_response(self):
        self.configure()
        run = self.monitor.run_now(self.model_id)
        def replace():
            with self.store.connection() as db:
                db.execute("DELETE FROM models WHERE id=?", (self.model_id,))
                db.execute("INSERT INTO models(id,name,created_at,updated_at) VALUES(?,?,?,?)", (self.model_id, "Replacement model", self.now + 1, self.now + 1))
        self.registry.hook = replace
        self.monitor.process_once()
        self.assertEqual(self.monitor.findings(self.model_id)["total"], 0)
        self.assertEqual(self.monitor.runs(self.model_id), [])
        with self.assertRaises(ValueError):
            self.monitor.run(run["id"])

    def test_retryable_failure_has_persisted_delay_and_finite_attempts(self):
        self.configure()
        self.registry.result = {"status": "error", "error": "Temporary provider problem", "results": [], "retryable": True, "retry_after": 30}
        run = self.monitor.run_now(self.model_id)
        for attempt in range(1, 4):
            self.assertTrue(self.monitor.process_once())
            current = self.monitor.run(run["id"])
            self.assertEqual(current["tasks"][0]["attempts"], attempt)
            if attempt < 3:
                self.assertEqual(current["tasks"][0]["available_at"], self.now + 30)
                self.assertFalse(self.monitor.process_once())
                self.now += 30
        self.assertEqual(current["status"], "failed")
        self.assertEqual(current["tasks"][0]["status"], "error")
        self.assertEqual(len(self.registry.calls), 3)

    def test_malformed_or_unsafe_provider_results_are_errors_not_empty_success(self):
        self.configure()
        invalid_results = [{"status": "completed", "results": [{"url": "http://127.0.0.1/private"}]},
                           {"status": "completed", "results": "invalid"}, None]
        for result in invalid_results:
            self.registry.result = lambda *args, value=result: value
            run = self.finish(self.monitor.run_now(self.model_id)["id"])
            self.assertEqual(run["status"], "failed", result)
        self.assertEqual(self.monitor.findings(self.model_id)["total"], 0)

    def test_unexpected_provider_exception_does_not_expose_query_or_secret(self):
        self.configure()
        def fail(*_args):
            raise RuntimeError("secret-key-and-private-phone")
        self.registry.result = fail
        run = self.finish(self.monitor.run_now(self.model_id)["id"])
        self.assertNotIn("secret-key-and-private-phone", json.dumps(run))
        self.assertEqual(run["status"], "failed")

    def test_concurrent_run_requests_create_one_active_run(self):
        self.configure()
        with ThreadPoolExecutor(max_workers=5) as workers:
            runs = list(workers.map(lambda _: self.monitor.run_now(self.model_id), range(10)))
        self.assertEqual(len({run["id"] for run in runs}), 1)
        self.assertEqual(len(self.monitor.runs(self.model_id)), 1)

    def test_single_worker_prevents_overlapping_search_calls(self):
        self.configure()
        self.monitor.run_now(self.model_id)
        entered, release = threading.Event(), threading.Event()
        def hold():
            entered.set()
            self.assertTrue(release.wait(3))
        self.registry.hook = hold
        worker = threading.Thread(target=self.monitor.process_once)
        worker.start()
        self.assertTrue(entered.wait(3))
        self.assertFalse(self.monitor.process_once())
        self.assertEqual(len(self.registry.calls), 1)
        release.set()
        worker.join(3)
        self.assertFalse(worker.is_alive())

    def test_review_bulk_is_selected_only_and_validates_before_mutation(self):
        first = self.monitor.add_finding(self.model_id, "https://example.org/one")
        second = self.monitor.add_finding(self.model_id, "https://example.org/two")
        for ids, status in (([], "irrelevant"), ([True], "irrelevant"), ([first["id"]], "invented"), ([first["id"]]*101, "irrelevant")):
            with self.assertRaises(ValueError):
                self.monitor.review(ids, status)
        self.assertEqual(self.monitor.finding(first["id"])["status"], "new")
        result = self.monitor.review([first["id"], 999999], "reviewing", notes="Inspect later")
        self.assertEqual((result["updated"], result["skipped"]), (1, 1))
        self.assertEqual(self.monitor.finding(second["id"])["status"], "new")
        self.assertEqual(self.monitor.findings(status="reviewing")["total"], 1)
        self.assertEqual(self.monitor.findings(status=None)["total"], 2)

    def test_neutral_signals_do_not_claim_a_violation_or_fabricate_phone_match(self):
        model = {"name": "Example Model", "phone_numbers": '["15550101234"]'}
        config = {**DEFAULT_PROFILE, "engines": ["duckduckgo"], "flag_terms": ["unwanted"]}
        snapshot = {"config": config, "queries": build_queries(model, config)["queries"]}
        unrelated = {"url": "https://example.org/posts/1234", "title": "15550 comments", "snippet": "101 posts"}
        signals, _score = result_signals(unrelated, snapshot)
        self.assertFalse(any("Phone" in signal for signal in signals))
        across_fields = {"url": "https://example.org/post", "title": "1 555", "snippet": "010 1234"}
        signals, _score = result_signals(across_fields, snapshot)
        self.assertFalse(any("Phone" in signal for signal in signals))
        spaced = {**model, "phone_numbers": '["1 555 010 1234"]'}
        signals, _score = result_signals(across_fields, {**snapshot, "queries": build_queries(spaced, config)["queries"]})
        self.assertFalse(any("Phone" in signal for signal in signals))
        result = {"url": "https://example.org/posts/42", "title": "Example Model public post", "snippet": "An unwanted post includes 1 (555) 010-1234."}
        signals, score = result_signals(result, snapshot)
        self.assertIn("Phone number appears in result text or URL", signals)
        self.assertIn("Owner flag term: unwanted", signals)
        self.assertGreater(score, 0)
        self.assertFalse(any("violation" in signal or "unlawful" in signal for signal in signals))

    def test_summary_profiles_and_model_deletion_keep_scopes_separate(self):
        other = self.model(name="Other model")
        self.configure(enabled=True)
        self.monitor.add_finding(self.model_id, "https://example.org/shared")
        self.monitor.add_finding(other, "https://example.org/shared")
        self.assertEqual(self.monitor.summary()["total"], 2)
        self.assertEqual(self.monitor.summary()["enabled_profiles"], 1)
        self.assertEqual(len(self.monitor.profiles()), 2)
        with self.store.connection() as db:
            db.execute("DELETE FROM models WHERE id=?", (self.model_id,))
        self.assertEqual(self.monitor.summary()["total"], 1)
        self.assertEqual(self.monitor.findings(other)["total"], 1)

    def test_run_lists_and_profile_summaries_omit_task_and_query_bodies(self):
        self.configure()
        run = self.monitor.run_now(self.model_id)
        self.assertIn("tasks", run)
        self.assertIn("queries", run)
        for summary in (self.monitor.runs(self.model_id)[0], self.monitor.profile(self.model_id)["latest_run"]):
            self.assertNotIn("tasks", summary)
            self.assertNotIn("queries", summary)
            self.assertNotIn("config", summary)
            self.assertEqual(summary["task_count"], 1)
            self.assertEqual(summary["coverage"][0]["engine"], "duckduckgo")

    def test_background_start_is_idempotent_and_stop_joins_worker(self):
        self.configure(enabled=True)
        self.monitor.start()
        worker = self.monitor.worker
        self.monitor.start()
        self.assertIs(self.monitor.worker, worker)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            runs = self.monitor.runs(self.model_id)
            if runs and runs[0]["status"] == "completed":
                break
            time.sleep(.01)
        self.monitor.stop()
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.monitor.runs(self.model_id)[0]["status"], "completed")
        self.assertEqual(len(self.registry.calls), 1)


if __name__ == "__main__":
    unittest.main()

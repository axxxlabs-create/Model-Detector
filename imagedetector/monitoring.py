"""Durable public-search monitoring and owner-reviewed removal tracking.

Search results are leads for the owner to review. This module never contacts a
publisher, submits a removal request, or asserts that a post is unlawful.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
import unicodedata
from urllib.parse import unquote, urlsplit

from .config import boolean, integer, string_list, text


ENGINE_IDS = ("google", "bing", "yahoo", "yandex", "baidu", "naver", "duckduckgo", "brave")
FINDING_STATES = ("new", "reviewing", "irrelevant", "approved_for_removal", "submitted", "resolved")
ACTIVE_RUN_STATES = ("queued", "running")
DEFAULT_PROFILE = {
    "enabled": False, "interval_hours": 24, "engines": list(ENGINE_IDS),
    "include_name": True, "include_aliases": True, "include_phones": True,
    "include_emails": False, "include_social": True, "flag_terms": [],
    "results_per_query": 10, "max_queries": 400,
}

MONITOR_SCHEMA = """
CREATE TABLE IF NOT EXISTS monitor_profiles(
 model_id INTEGER PRIMARY KEY REFERENCES models(id) ON DELETE CASCADE,
 model_created_at REAL NOT NULL,enabled INTEGER NOT NULL DEFAULT 0,
 interval_hours INTEGER NOT NULL DEFAULT 24,config TEXT NOT NULL DEFAULT '{}',
 next_run_at REAL NOT NULL DEFAULT 0,last_run_at REAL NOT NULL DEFAULT 0,
 created_at REAL NOT NULL,updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_monitor_profiles_due ON monitor_profiles(enabled,next_run_at);
CREATE TABLE IF NOT EXISTS monitor_runs(
 id INTEGER PRIMARY KEY AUTOINCREMENT,model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
 model_created_at REAL NOT NULL,trigger TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'queued',snapshot TEXT NOT NULL,
 total_queries INTEGER NOT NULL,omitted_queries INTEGER NOT NULL DEFAULT 0,
 created_at REAL NOT NULL,started_at REAL,finished_at REAL,error TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS idx_monitor_one_active_run ON monitor_runs(model_id)
 WHERE status IN ('queued','running');
CREATE INDEX IF NOT EXISTS idx_monitor_runs_model ON monitor_runs(model_id,id);
CREATE TABLE IF NOT EXISTS monitor_tasks(
 id INTEGER PRIMARY KEY AUTOINCREMENT,run_id INTEGER NOT NULL REFERENCES monitor_runs(id) ON DELETE CASCADE,
 engine TEXT NOT NULL,query TEXT NOT NULL,query_info TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,
 attempt_token TEXT NOT NULL DEFAULT '',available_at REAL NOT NULL DEFAULT 0,
 provider TEXT NOT NULL DEFAULT '',mode TEXT NOT NULL DEFAULT '',
 result_count INTEGER NOT NULL DEFAULT 0,error TEXT NOT NULL DEFAULT '',
 created_at REAL NOT NULL,updated_at REAL NOT NULL,UNIQUE(run_id,engine,query));
CREATE INDEX IF NOT EXISTS idx_monitor_tasks_claim ON monitor_tasks(status,available_at,id);
CREATE TABLE IF NOT EXISTS monitor_findings(
 id INTEGER PRIMARY KEY AUTOINCREMENT,model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
 model_created_at REAL NOT NULL,url TEXT NOT NULL,title TEXT NOT NULL DEFAULT '',snippet TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL DEFAULT 'new',signals TEXT NOT NULL DEFAULT '[]',match_score INTEGER NOT NULL DEFAULT 0,
 engines TEXT NOT NULL DEFAULT '[]',first_seen REAL NOT NULL,last_seen REAL NOT NULL,
 notes TEXT NOT NULL DEFAULT '',removal_reason TEXT NOT NULL DEFAULT '',request_reference TEXT NOT NULL DEFAULT '',
 reviewed_at REAL,submitted_at REAL,resolved_at REAL,updated_at REAL NOT NULL,
 resurface_count INTEGER NOT NULL DEFAULT 0,last_resurfaced_at REAL,last_resurface_run_id INTEGER,
 UNIQUE(model_id,url));
CREATE INDEX IF NOT EXISTS idx_monitor_findings_review ON monitor_findings(model_id,status,last_seen);
CREATE TABLE IF NOT EXISTS monitor_sources(
 id INTEGER PRIMARY KEY AUTOINCREMENT,finding_id INTEGER NOT NULL REFERENCES monitor_findings(id) ON DELETE CASCADE,
 task_id INTEGER NOT NULL REFERENCES monitor_tasks(id) ON DELETE CASCADE,
 engine TEXT NOT NULL,query TEXT NOT NULL,title TEXT NOT NULL DEFAULT '',snippet TEXT NOT NULL DEFAULT '',
 observed_at REAL NOT NULL,UNIQUE(finding_id,task_id));
CREATE INDEX IF NOT EXISTS idx_monitor_sources_finding ON monitor_sources(finding_id,observed_at);
"""


def _json(value, default):
    try:
        result = json.loads(value) if isinstance(value, str) else value
        return result if result is not None else default
    except (ValueError, TypeError):
        return default


def _fold(value):
    return unicodedata.normalize("NFKC", str(value)).casefold()


def _positive(value, name):
    return integer(value, name, 1, 2**63 - 1)


def validate_profile(data, previous=None):
    if not isinstance(data, dict):
        raise ValueError("Monitoring settings must be an object")
    if set(data) - set(DEFAULT_PROFILE):
        raise ValueError("Unknown monitoring setting: " + sorted(set(data) - set(DEFAULT_PROFILE))[0])
    result = {**DEFAULT_PROFILE, **(previous or {})}
    for key in ("enabled", "include_name", "include_aliases", "include_phones", "include_emails", "include_social"):
        if key in data:
            result[key] = boolean(data[key], key)
    for key, low, high in (("interval_hours", 1, 720), ("results_per_query", 1, 20), ("max_queries", 1, 400)):
        if key in data:
            result[key] = integer(data[key], key, low, high)
    if "engines" in data:
        result["engines"] = string_list(data["engines"], "engines", count=len(ENGINE_IDS), length=30)
    if not result["engines"] or set(result["engines"]) - set(ENGINE_IDS):
        raise ValueError("Select one or more supported search engines")
    if "flag_terms" in data:
        result["flag_terms"] = string_list(data["flag_terms"], "flag_terms", count=50, length=100)
    return result


def build_queries(model, config):
    """One quoted search per identifier, plus a useful normalized phone variant."""
    entries, seen = [], set()

    def add(kind, value, platform=None):
        if not isinstance(value, str):
            return
        value = " ".join(value.replace('"', " ").replace("\\", " ").split()).strip()
        if not value:
            return
        query = '"' + value + '"'
        key = _fold(query)
        if key in seen:
            return
        seen.add(key)
        entry = {"query": query, "kind": kind, "value": value}
        if platform:
            entry["platform"] = str(platform)
        entries.append(entry)

    if config["include_name"]:
        add("name", model.get("name", ""))
    if config["include_aliases"]:
        for value in _json(model.get("aliases"), []):
            add("alias", value)
    if config["include_phones"]:
        for value in _json(model.get("phone_numbers"), []):
            add("phone", value)
            base = re.sub(r"\s+(?:ext\.?|extension|x)\s*\d+\s*$", "", str(value), flags=re.I)
            digits = re.sub(r"\D", "", base)
            if len(digits) >= 7:
                add("phone", digits)
    if config["include_emails"]:
        for value in _json(model.get("email_addresses"), []):
            add("email", value)
    if config["include_social"]:
        for account in _json(model.get("social_accounts"), []):
            if isinstance(account, dict):
                add("social", account.get("username", ""), account.get("platform"))
    total = len(entries)
    selected = entries[:config["max_queries"]]
    omitted = total - len(selected)
    warnings = []
    if omitted:
        warnings.append(f"The query limit omits {omitted} identifiers from this run. Raise max_queries to include them.")
    if not selected:
        warnings.append("No searchable identifiers are enabled for this model.")
    from .monitor_search import manual_search_url
    queries = [{**entry, "links": [{"engine": engine, "url": manual_search_url(engine, entry["query"])}
                                   for engine in config["engines"]]} for entry in selected]
    return {"queries": queries, "total": total, "omitted": omitted, "warnings": warnings,
            "engines_count": len(config["engines"]), "calls_count": len(queries) * len(config["engines"])}


def result_signals(result, snapshot):
    fields = [_fold(result.get("title") or ""), _fold(result.get("snippet") or ""), _fold(unquote(result["url"]))]
    content = " ".join(fields)
    phone_runs = {re.sub(r"\D", "", match) for match in
                  [match for field in fields for match in re.findall(r"(?<!\w)\+?\d[\d\s().-]{5,}\d(?!\w)", field)]}
    signals, score = [], 0
    labels = {"name": "Model name", "alias": "Possible alias", "phone": "Phone number", "email": "Email address", "social": "Social username"}
    for entry in snapshot["queries"]:
        value = _fold(entry["value"])
        found = bool(re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", content))
        if entry["kind"] == "phone":
            found = any(re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", field) for field in fields)
            phone_digits = re.sub(r"\D", "", value)
            found = found or (len(phone_digits) >= 7 and phone_digits in phone_runs)
        if found:
            signal = labels[entry["kind"]] + " appears in result text or URL"
            if signal not in signals:
                signals.append(signal)
                score += 25 if entry["kind"] in ("phone", "email") else 15
    for term in snapshot["config"]["flag_terms"]:
        if _fold(term) in content:
            signals.append("Owner flag term: " + term)
            score += 10
    if not signals:
        signals.append("Search engine returned this result; relevance needs owner review")
    return signals[:25], min(score, 100)


class Monitoring:
    def __init__(self, store, registry=None, clock=None):
        self.store = store
        self.clock = clock or time.time
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.worker = None
        self._lifecycle = threading.Lock()
        self._processing = threading.Lock()
        if registry is None:
            from .monitor_search import ProviderRegistry
            from .net import SafeFetcher
            registry = ProviderRegistry(lambda: store.setting("monitor_provider_keys", {}),
                                        fetcher=SafeFetcher(stop_event=self.stop_event))
        self.registry = registry

    @staticmethod
    def _model(db, model_id):
        model_id = _positive(model_id, "model_id")
        row = db.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
        if row is None:
            raise ValueError("Model not found")
        return dict(row)

    @staticmethod
    def _settings(row):
        settings = {**DEFAULT_PROFILE, **(_json(row["config"], {}) if row else {})}
        if row:
            settings.update(enabled=bool(row["enabled"]), interval_hours=row["interval_hours"])
        return settings

    def query_preview(self, model_id, data=None):
        with self.store.connection() as db:
            model = self._model(db, model_id)
            row = db.execute("SELECT * FROM monitor_profiles WHERE model_id=?", (model_id,)).fetchone()
            config = validate_profile(data or {}, self._settings(row))
        return build_queries(model, config)

    def profile(self, model_id):
        with self.store.connection() as db:
            model = self._model(db, model_id)
            row = db.execute("SELECT * FROM monitor_profiles WHERE model_id=?", (model_id,)).fetchone()
            config = self._settings(row)
            latest = db.execute("SELECT id FROM monitor_runs WHERE model_id=? ORDER BY id DESC LIMIT 1", (model_id,)).fetchone()
            counts = {r[0]: r[1] for r in db.execute("SELECT status,COUNT(*) FROM monitor_findings WHERE model_id=? GROUP BY status", (model_id,))}
        return {**config, "model_id": model_id, "model_name": model["name"],
                "next_run_at": row["next_run_at"] if row else 0, "last_run_at": row["last_run_at"] if row else 0,
                "query_preview": build_queries(model, config), "counts": counts,
                "latest_run": self._run(latest[0], detail=False) if latest else None}

    def profiles(self):
        with self.store.connection() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM models ORDER BY name COLLATE NOCASE,id")]
        return [self.profile(model_id) for model_id in ids]

    def summary(self):
        with self.store.connection() as db:
            counts = {r[0]: r[1] for r in db.execute("SELECT status,COUNT(*) FROM monitor_findings GROUP BY status")}
            enabled = db.execute("SELECT COUNT(*) FROM monitor_profiles WHERE enabled=1").fetchone()[0]
            active = db.execute("SELECT COUNT(*) FROM monitor_runs WHERE status IN ('queued','running')").fetchone()[0]
            next_run = db.execute("SELECT MIN(next_run_at) FROM monitor_profiles WHERE enabled=1").fetchone()[0]
            resurfaced = db.execute("SELECT COUNT(*) FROM monitor_findings WHERE status='resolved' AND last_resurfaced_at>resolved_at").fetchone()[0]
        return {"counts": {status: counts.get(status, 0) for status in FINDING_STATES}, "total": sum(counts.values()),
                "enabled_profiles": enabled, "active_runs": active, "next_run_at": next_run, "resurfaced_count": resurfaced}

    def configure(self, model_id, data):
        now = self.clock()
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            model = self._model(db, model_id)
            old = db.execute("SELECT * FROM monitor_profiles WHERE model_id=?", (model_id,)).fetchone()
            config = validate_profile(data, self._settings(old))
            if config["enabled"] and not build_queries(model, config)["queries"]:
                raise ValueError("Enable at least one nonempty model identifier before scheduling searches")
            next_run = old["next_run_at"] if old else now
            if config["enabled"] and (not old or not old["enabled"]):
                next_run = now
            elif old and config["interval_hours"] != old["interval_hours"]:
                next_run = max(now, old["last_run_at"] + config["interval_hours"] * 3600)
            db.execute("INSERT INTO monitor_profiles(model_id,model_created_at,enabled,interval_hours,config,next_run_at,created_at,updated_at) "
                       "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(model_id) DO UPDATE SET model_created_at=excluded.model_created_at,enabled=excluded.enabled,"
                       "interval_hours=excluded.interval_hours,config=excluded.config,next_run_at=excluded.next_run_at,updated_at=excluded.updated_at",
                       (model_id, model["created_at"], int(config["enabled"]), config["interval_hours"], json.dumps(config), next_run, now, now))
            if not config["enabled"]:
                scheduled = [r[0] for r in db.execute("SELECT id FROM monitor_runs WHERE model_id=? AND trigger='scheduled' AND status IN ('queued','running')", (model_id,))]
                for run_id in scheduled:
                    self._cancel(db, run_id, now, "Periodic monitoring was paused")
        self.wake()
        return self.profile(model_id)

    @staticmethod
    def _cancel(db, run_id, now, reason):
        db.execute("UPDATE monitor_runs SET status='cancelled',finished_at=?,error=? WHERE id=?", (now, reason, run_id))
        db.execute("UPDATE monitor_tasks SET status='cancelled',attempt_token='',error=?,updated_at=? WHERE run_id=? AND status IN ('pending','running')", (reason, now, run_id))

    def _enqueue(self, model_id, trigger, expected_generation=None):
        now = self.clock()
        catalog = {row["id"]: row for row in self.registry.catalog()}
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            model = self._model(db, model_id)
            if expected_generation is not None and model["created_at"] != expected_generation:
                return None
            profile = db.execute("SELECT * FROM monitor_profiles WHERE model_id=?", (model_id,)).fetchone()
            config = self._settings(profile)
            if trigger == "scheduled" and (not profile or not profile["enabled"] or profile["next_run_at"] > now or profile["model_created_at"] != model["created_at"]):
                return None
            active = db.execute("SELECT id FROM monitor_runs WHERE model_id=? AND status IN ('queued','running')", (model_id,)).fetchone()
            if active:
                return active[0]
            preview = build_queries(model, config)
            if not preview["queries"]:
                raise ValueError("No model identifiers are enabled for monitoring")
            queries = [{key: value for key, value in row.items() if key != "links"} for row in preview["queries"]]
            snapshot = {"model_name": model["name"], "config": config, "queries": queries, "warnings": preview["warnings"]}
            run_id = db.execute("INSERT INTO monitor_runs(model_id,model_created_at,trigger,snapshot,total_queries,omitted_queries,created_at) VALUES(?,?,?,?,?,?,?)",
                                (model_id, model["created_at"], trigger, json.dumps(snapshot), preview["total"], preview["omitted"], now)).lastrowid
            for engine in config["engines"]:
                available = catalog.get(engine, {}).get("available", False)
                for query in queries:
                    db.execute("INSERT INTO monitor_tasks(run_id,engine,query,query_info,status,provider,mode,error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                               (run_id, engine, query["query"], json.dumps(query), "pending" if available else "unavailable",
                                catalog.get(engine, {}).get("provider", ""), catalog.get(engine, {}).get("mode", ""),
                                "" if available else catalog.get(engine, {}).get("reason", "Search engine is not configured"), now, now))
            db.execute("INSERT INTO monitor_profiles(model_id,model_created_at,enabled,interval_hours,config,next_run_at,last_run_at,created_at,updated_at) "
                       "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(model_id) DO UPDATE SET next_run_at=excluded.next_run_at,last_run_at=excluded.last_run_at,updated_at=excluded.updated_at",
                       (model_id, model["created_at"], int(config["enabled"]), config["interval_hours"], json.dumps(config), now + config["interval_hours"] * 3600, now, now, now))
            self._finish_run(db, run_id, now)
        return run_id

    def run_now(self, model_id):
        run_id = self._enqueue(_positive(model_id, "model_id"), "manual")
        self.wake()
        return self.run(run_id)

    def _schedule_due(self):
        with self.store.connection() as db:
            due = [(r[0], r[1]) for r in db.execute("SELECT p.model_id,p.model_created_at FROM monitor_profiles p WHERE p.enabled=1 AND p.next_run_at<=? "
                                                   "AND NOT EXISTS(SELECT 1 FROM monitor_runs r WHERE r.model_id=p.model_id AND r.status IN ('queued','running')) ORDER BY p.next_run_at,p.model_id LIMIT 20", (self.clock(),))]
        for model_id, generation in due:
            try:
                self._enqueue(model_id, "scheduled", generation)
            except ValueError:
                with self.store.connection() as db:
                    db.execute("UPDATE monitor_profiles SET next_run_at=?,updated_at=? WHERE model_id=? AND model_created_at=?",
                               (self.clock() + 3600, self.clock(), model_id, generation))
                self.store.log("WARNING", f"Monitoring model {model_id} has no valid scheduled query plan; review its settings")

    @staticmethod
    def _finish_run(db, run_id, now):
        run = db.execute("SELECT status,omitted_queries FROM monitor_runs WHERE id=?", (run_id,)).fetchone()
        if not run or run["status"] not in ACTIVE_RUN_STATES:
            return
        counts = {r[0]: r[1] for r in db.execute("SELECT status,COUNT(*) FROM monitor_tasks WHERE run_id=? GROUP BY status", (run_id,))}
        if counts.get("pending") or counts.get("running"):
            return
        completed = counts.get("completed", 0)
        status = "completed" if completed and completed == sum(counts.values()) and not run["omitted_queries"] else "partial" if completed else "failed"
        error = "" if status == "completed" else "Coverage is incomplete; review each engine's task outcomes."
        db.execute("UPDATE monitor_runs SET status=?,finished_at=?,error=? WHERE id=?", (status, now, error, run_id))

    def run(self, run_id):
        return self._run(run_id, detail=True)

    def _run(self, run_id, detail):
        run_id = _positive(run_id, "run_id")
        with self.store.connection() as db:
            columns = ("r.*" if detail else "r.id,r.model_id,r.model_created_at,r.trigger,r.status,r.total_queries,r.omitted_queries,"
                       "r.created_at,r.started_at,r.finished_at,r.error")
            row = db.execute("SELECT " + columns + ",m.name AS model_name FROM monitor_runs r JOIN models m ON m.id=r.model_id WHERE r.id=?", (run_id,)).fetchone()
            if row is None:
                raise ValueError("Monitoring run not found")
            result = dict(row)
            snapshot = _json(result.pop("snapshot", None), {})
            tasks = ([dict(r) for r in db.execute("SELECT id,engine,query,query_info,status,attempts,available_at,provider,mode,result_count,error,created_at,updated_at FROM monitor_tasks WHERE run_id=? ORDER BY id", (run_id,))] if detail else [])
            grouped = [dict(r) for r in db.execute("SELECT engine,MAX(provider) AS provider,MAX(mode) AS mode,status,COUNT(*) AS total,SUM(result_count) AS result_count FROM monitor_tasks WHERE run_id=? GROUP BY engine,status ORDER BY MIN(id)", (run_id,))]
            finding_count = db.execute("SELECT COUNT(DISTINCT s.finding_id) FROM monitor_sources s JOIN monitor_tasks t ON t.id=s.task_id WHERE t.run_id=?", (run_id,)).fetchone()[0]
        coverage, counts = {}, {}
        for task in tasks:
            task["query_info"] = _json(task["query_info"], {})
        for group in grouped:
            counts[group["status"]] = counts.get(group["status"], 0) + group["total"]
            item = coverage.setdefault(group["engine"], {"engine": group["engine"], "provider": group["provider"], "mode": group["mode"], "total": 0,
                                                        "completed": 0, "failed": 0, "unavailable": 0, "pending": 0, "running": 0, "cancelled": 0, "result_count": 0})
            item["total"] += group["total"]
            item["failed" if group["status"] == "error" else group["status"]] += group["total"]
            item["result_count"] += group["result_count"]
        for item in coverage.values():
            item["status"] = ("running" if item["running"] else "pending" if item["pending"] else
                              "completed" if item["completed"] == item["total"] else "partial" if item["completed"] else
                              "unavailable" if item["unavailable"] == item["total"] else "cancelled" if item["cancelled"] == item["total"] else "failed")
        result.update(coverage=list(coverage.values()), counts=counts, task_count=sum(counts.values()),
                      completed_tasks=sum(counts.get(status, 0) for status in ("completed", "unavailable", "error", "cancelled")),
                      finding_count=finding_count, warnings=([f"The query limit omits {result['omitted_queries']} identifiers from this run."] if result["omitted_queries"] else []))
        if detail:
            result.update(tasks=tasks, queries=snapshot.get("queries", []), warnings=snapshot.get("warnings", []),
                          config=snapshot.get("config", {}), searched_model_name=snapshot.get("model_name", result["model_name"]))
        return result

    def runs(self, model_id=None, limit=50):
        limit = integer(limit, "limit", 1, 100)
        with self.store.connection() as db:
            if model_id is not None:
                self._model(db, model_id)
            ids = [r[0] for r in db.execute("SELECT id FROM monitor_runs WHERE (? IS NULL OR model_id=?) ORDER BY id DESC LIMIT ?", (model_id, model_id, limit))]
        return [self._run(run_id, detail=False) for run_id in ids]

    def recover(self):
        now = self.clock()
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            interrupted = db.execute("UPDATE monitor_tasks SET status='pending',attempt_token='',available_at=0,updated_at=? WHERE status='running'", (now,)).rowcount
            db.execute("UPDATE monitor_runs SET status='queued' WHERE status='running'")
            cancelled = [r[0] for r in db.execute("SELECT r.id FROM monitor_runs r LEFT JOIN monitor_profiles p ON p.model_id=r.model_id JOIN models m ON m.id=r.model_id "
                                                 "WHERE r.status IN ('queued','running') AND (r.model_created_at<>m.created_at OR (r.trigger='scheduled' AND COALESCE(p.enabled,0)=0))")]
            for run_id in cancelled:
                self._cancel(db, run_id, now, "The monitoring profile was paused or replaced")
        return {"recovered_tasks": interrupted, "cancelled_runs": len(cancelled)}

    def start(self):
        with self._lifecycle:
            if self.worker and self.worker.is_alive():
                return
            self.recover()
            self.stop_event.clear()
            self.worker = threading.Thread(target=self._loop, name="model-monitoring", daemon=True)
            self.worker.start()

    def stop(self, timeout=5):
        self.stop_event.set()
        self.wake_event.set()
        worker = self.worker
        if worker and worker is not threading.current_thread():
            worker.join(timeout)

    def wake(self):
        self.wake_event.set()

    def _loop(self):
        while not self.stop_event.is_set():
            try:
                worked = self.process_once()
            except Exception as exc:
                self.store.log("ERROR", "Monitoring worker failed; saved tasks remain available", details=type(exc).__name__)
                worked = False
            self.wake_event.wait(.1 if worked else 3)
            self.wake_event.clear()

    def process_once(self):
        if self.stop_event.is_set() or not self._processing.acquire(blocking=False):
            return False
        try:
            self._schedule_due()
            now = self.clock()
            with self.store.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                task = db.execute("SELECT t.*,r.model_id,r.model_created_at,r.snapshot FROM monitor_tasks t JOIN monitor_runs r ON r.id=t.run_id "
                                  "JOIN models m ON m.id=r.model_id WHERE t.status='pending' AND t.available_at<=? AND r.status IN ('queued','running') "
                                  "AND r.model_created_at=m.created_at ORDER BY t.id LIMIT 1", (now,)).fetchone()
                if task is None:
                    return False
                task = dict(task)
                token = secrets.token_hex(24)
                db.execute("UPDATE monitor_tasks SET status='running',attempts=attempts+1,attempt_token=?,updated_at=? WHERE id=?", (token, now, task["id"]))
                db.execute("UPDATE monitor_runs SET status='running',started_at=COALESCE(started_at,?) WHERE id=?", (now, task["run_id"]))
            snapshot = _json(task["snapshot"], {})
            try:
                result = self.registry.search(task["engine"], task["query"], snapshot["config"]["results_per_query"])
                if not isinstance(result, dict) or result.get("status") not in ("completed", "error", "unavailable"):
                    raise ValueError("Invalid provider outcome")
            except Exception as exc:
                result = {"status": "error", "error": "Search provider failed (" + type(exc).__name__ + ")", "results": [], "retryable": False}
            self._record_task(task, token, snapshot, result)
            return True
        finally:
            self._processing.release()

    def _record_task(self, task, token, snapshot, result):
        from .monitor_search import normalize_result_url
        now = self.clock()
        valid, invalid = [], 0
        if result["status"] == "completed":
            if not isinstance(result.get("results"), list):
                result = {"status": "error", "error": "Provider returned an invalid result list", "results": []}
            else:
                for row in result["results"][:snapshot["config"]["results_per_query"]]:
                    try:
                        if not isinstance(row, dict):
                            raise ValueError("Invalid result")
                        url = normalize_result_url(row.get("url"))
                        title, snippet = str(row.get("title") or "")[:2000], str(row.get("snippet") or "")[:6000]
                        valid.append({"url": url, "title": title, "snippet": snippet})
                    except (TypeError, ValueError):
                        invalid += 1
                if invalid and not valid:
                    result = {"status": "error", "error": "Provider returned only unusable result URLs", "results": []}
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT t.attempts FROM monitor_tasks t JOIN monitor_runs r ON r.id=t.run_id JOIN models m ON m.id=r.model_id "
                                 "WHERE t.id=? AND t.attempt_token=? AND t.status='running' AND r.status IN ('queued','running') "
                                 "AND r.model_created_at=m.created_at AND r.model_created_at=?",
                                 (task["id"], token, task["model_created_at"])).fetchone()
            if current is None:
                return
            if self.stop_event.is_set():
                db.execute("UPDATE monitor_tasks SET status='pending',attempt_token='',available_at=0,updated_at=? WHERE id=?", (now, task["id"]))
                db.execute("UPDATE monitor_runs SET status='queued' WHERE id=?", (task["run_id"],))
                return
            status, error, available_at = result["status"], str(result.get("error") or "")[:2000], 0
            if status == "error" and result.get("retryable") and current["attempts"] < 3:
                status = "pending"
                try:
                    delay = max(2 ** current["attempts"], min(3600, float(result.get("retry_after") or 0)))
                except (TypeError, ValueError):
                    delay = 2 ** current["attempts"]
                available_at = now + delay
            if status == "completed":
                for row in valid:
                    self._upsert_result(db, task, snapshot, row, now)
                if invalid:
                    error = f"Skipped {invalid} unusable result URLs"
            db.execute("UPDATE monitor_tasks SET status=?,attempt_token='',available_at=?,result_count=?,error=?,provider=?,mode=?,updated_at=? WHERE id=?",
                       (status, available_at, len(valid) if status == "completed" else 0, error,
                        str(result.get("provider") or task["provider"])[:100], str(result.get("mode") or task["mode"])[:100], now, task["id"]))
            self._finish_run(db, task["run_id"], now)

    def _upsert_result(self, db, task, snapshot, row, now):
        existing = db.execute("SELECT * FROM monitor_findings WHERE model_id=? AND url=?", (task["model_id"], row["url"])).fetchone()
        signals, score = result_signals(row, snapshot)
        if existing:
            engines = list(dict.fromkeys(_json(existing["engines"], []) + [task["engine"]]))
            signals = list(dict.fromkeys(_json(existing["signals"], []) + signals))[:25]
            resurfaced = (existing["status"] == "resolved" and existing["resolved_at"] is not None and
                          now > existing["resolved_at"] and existing["last_resurface_run_id"] != task["run_id"])
            db.execute("UPDATE monitor_findings SET title=CASE WHEN ?<>'' THEN ? ELSE title END,snippet=CASE WHEN ?<>'' THEN ? ELSE snippet END,"
                       "signals=?,match_score=MAX(match_score,?),engines=?,last_seen=?,updated_at=?,resurface_count=resurface_count+?,"
                       "last_resurfaced_at=CASE WHEN ? THEN ? ELSE last_resurfaced_at END,last_resurface_run_id=CASE WHEN ? THEN ? ELSE last_resurface_run_id END WHERE id=?",
                       (row["title"], row["title"], row["snippet"], row["snippet"], json.dumps(signals), score, json.dumps(engines), now, now,
                        int(resurfaced), int(resurfaced), now, int(resurfaced), task["run_id"], existing["id"]))
            finding_id = existing["id"]
        else:
            finding_id = db.execute("INSERT INTO monitor_findings(model_id,model_created_at,url,title,snippet,signals,match_score,engines,first_seen,last_seen,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                    (task["model_id"], task["model_created_at"], row["url"], row["title"], row["snippet"], json.dumps(signals), score,
                                     json.dumps([task["engine"]]), now, now, now)).lastrowid
        db.execute("INSERT INTO monitor_sources(finding_id,task_id,engine,query,title,snippet,observed_at) VALUES(?,?,?,?,?,?,?) "
                   "ON CONFLICT(finding_id,task_id) DO UPDATE SET title=excluded.title,snippet=excluded.snippet,observed_at=excluded.observed_at",
                   (finding_id, task["id"], task["engine"], task["query"], row["title"], row["snippet"], now))

    @staticmethod
    def _public_finding(row):
        result = dict(row)
        result["signals"] = _json(result["signals"], [])
        result["engines"] = _json(result["engines"], [])
        result["resurfaced"] = bool(result["status"] == "resolved" and result["last_resurfaced_at"] and
                                    result["last_resurfaced_at"] > (result["resolved_at"] or 0))
        return result

    def finding(self, finding_id):
        finding_id = _positive(finding_id, "finding_id")
        with self.store.connection() as db:
            row = db.execute("SELECT f.*,m.name AS model_name FROM monitor_findings f JOIN models m ON m.id=f.model_id WHERE f.id=?", (finding_id,)).fetchone()
            if row is None:
                raise ValueError("Monitoring finding not found")
            result = self._public_finding(row)
            result["sources"] = [dict(r) for r in db.execute("SELECT s.engine,s.query,s.title,s.snippet,s.observed_at,t.run_id FROM monitor_sources s JOIN monitor_tasks t ON t.id=s.task_id WHERE s.finding_id=? ORDER BY s.observed_at DESC,s.id DESC LIMIT 100", (finding_id,))]
        return result

    def findings(self, model_id=None, status=None, limit=48, offset=0):
        limit, offset = integer(limit, "limit", 1, 100), integer(offset, "offset", 0, 10000000)
        if status == "all":
            status = None
        if status is not None and status not in FINDING_STATES:
            raise ValueError("Unknown monitoring review status")
        with self.store.connection() as db:
            if model_id is not None:
                self._model(db, model_id)
            args = (model_id, model_id, status, status)
            where = "(? IS NULL OR f.model_id=?) AND (? IS NULL OR f.status=?)"
            total = db.execute("SELECT COUNT(*) FROM monitor_findings f WHERE " + where, args).fetchone()[0]
            rows = db.execute("SELECT f.*,m.name AS model_name FROM monitor_findings f JOIN models m ON m.id=f.model_id WHERE " + where + " ORDER BY f.last_seen DESC,f.id DESC LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
            counts = {r[0]: r[1] for r in db.execute("SELECT status,COUNT(*) FROM monitor_findings WHERE (? IS NULL OR model_id=?) GROUP BY status", (model_id, model_id))}
        return {"findings": [self._public_finding(row) for row in rows], "total": total, "limit": limit, "offset": offset,
                "status_counts": {state: counts.get(state, 0) for state in FINDING_STATES}}

    def add_finding(self, model_id, url, title="", notes=""):
        from .monitor_search import normalize_result_url
        url = normalize_result_url(url)
        title, notes = text(title, "title", 2000), text(notes, "notes", 10000)
        now = self.clock()
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            model = self._model(db, model_id)
            db.execute("INSERT INTO monitor_findings(model_id,model_created_at,url,title,signals,notes,first_seen,last_seen,updated_at) VALUES(?,?,?,?,?,?,?,?,?) "
                       "ON CONFLICT(model_id,url) DO UPDATE SET last_seen=excluded.last_seen,updated_at=excluded.updated_at,"
                       "title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE title END,notes=CASE WHEN excluded.notes<>'' THEN excluded.notes ELSE notes END",
                       (model_id, model["created_at"], url, title, '["URL added manually for owner review"]', notes, now, now, now))
            finding_id = db.execute("SELECT id FROM monitor_findings WHERE model_id=? AND url=?", (model_id, url)).fetchone()[0]
        return self.finding(finding_id)

    def review(self, ids, status, notes=None, removal_reason=None, request_reference=None):
        if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
            raise ValueError("Select between 1 and 100 monitoring findings")
        ids = list(dict.fromkeys(_positive(value, "finding_id") for value in ids))
        if status not in FINDING_STATES:
            raise ValueError("Unknown monitoring review status")
        changes = {}
        for key, value, maximum in (("notes", notes, 10000), ("removal_reason", removal_reason, 4000), ("request_reference", request_reference, 1000)):
            if value is not None:
                changes[key] = text(value, key, maximum)
        now, results, updated = self.clock(), [], 0
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            for finding_id in ids:
                row = db.execute("SELECT * FROM monitor_findings WHERE id=?", (finding_id,)).fetchone()
                if row is None:
                    results.append({"id": finding_id, "outcome": "skipped", "reason": "Finding no longer exists"})
                    continue
                values = {key: changes.get(key, row[key]) for key in ("notes", "removal_reason", "request_reference")}
                if status in ("approved_for_removal", "submitted") and not values["removal_reason"].strip():
                    results.append({"id": finding_id, "outcome": "skipped", "reason": "Provide a removal reason before approving or recording submission"})
                    continue
                db.execute("UPDATE monitor_findings SET status=?,notes=?,removal_reason=?,request_reference=?,reviewed_at=?,"
                           "submitted_at=CASE WHEN ?='submitted' THEN COALESCE(submitted_at,?) ELSE submitted_at END,"
                           "resolved_at=CASE WHEN ?='resolved' THEN ? ELSE resolved_at END,updated_at=? WHERE id=?",
                           (status, values["notes"], values["removal_reason"], values["request_reference"], now, status, now, status, now, now, finding_id))
                updated += 1
                results.append({"id": finding_id, "outcome": "updated", "status": status})
        return {"updated": updated, "skipped": len(ids) - updated, "results": results}

    def removal_draft(self, finding_id):
        finding = self.finding(finding_id)
        if finding["status"] not in ("approved_for_removal", "submitted") or not finding["removal_reason"].strip():
            raise ValueError("Review this finding, provide a removal reason and approve it before preparing a request")
        subject = "Request to review content on " + (urlsplit(finding["url"]).hostname or "your website")
        body = ("Hello,\n\nI am requesting a review of the following page:\n" + finding["url"] +
                "\n\nName referenced in my report: " + finding["model_name"] +
                "\n\nReason for this request:\n" + finding["removal_reason"] +
                "\n\nPlease let me know which reporting process and verification you require to assess this request."
                "\n\nThank you,\n[Your name and contact details]\n")
        return {"finding_id": finding_id, "model_id": finding["model_id"], "model_name": finding["model_name"],
                "url": finding["url"], "subject": subject, "body": body, "sent": False}

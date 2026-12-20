"""Subprocess lifecycle checks. These never run install.sh or install packages."""

import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from imagedetector.cli import process_start
from imagedetector.db import Store


PROJECT = Path(__file__).resolve().parent.parent
PASSWORD = "ImageDetector-test-password-2026"


def unused_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class CLITests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="image-detector-cli-")
        self.root = Path(self.directory.name)
        self.env = dict(os.environ, IMAGEDETECTOR_DATA_DIR=str(self.root))
        self.other_processes = []

    def cli(self, *arguments, input=None, timeout=20):
        return subprocess.run([sys.executable, "-m", "imagedetector.cli", *arguments],
                              cwd=PROJECT, env=self.env, text=True, input=input,
                              capture_output=True, timeout=timeout)

    def setup_password(self):
        result = self.cli("setup", "--password-stdin", input=PASSWORD + "\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(PASSWORD, result.stdout + result.stderr)

    def tearDown(self):
        # Remove any synthetic instance record first. Only stop an actual service
        # process launched by these tests, never arbitrary recorded PIDs.
        path = self.root / "instance.json"
        try:
            state = json.loads(path.read_text())
            pid = int(state.get("pid", 0))
            command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            if b"imagedetector.cli" in command and b"serve" in command:
                self.cli("stop", timeout=16)
        except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
            pass
        for process in self.other_processes:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stdout:
                process.stdout.close()
            if process.stderr:
                process.stderr.close()
        self.directory.cleanup()

    def test_setup_start_health_second_start_stop_and_password_protection(self):
        self.setup_password()
        port = unused_port()
        started = self.cli("start", "--port", str(port))
        self.assertEqual(started.returncode, 0, started.stderr)
        first = json.loads(self.cli("status").stdout)
        self.assertEqual(first["port"], port)
        self.assertEqual(first["data_dir"], str(self.root))
        health = self.cli("health")
        self.assertEqual(health.returncode, 0, health.stderr)
        self.assertEqual(json.loads(health.stdout)["status"], "ok")
        repeated = self.cli("start", "--port", str(port))
        self.assertEqual(repeated.returncode, 0, repeated.stderr)
        second = json.loads(self.cli("status").stdout)
        self.assertEqual(first["pid"], second["pid"])
        reset = self.cli("setup", "--password-stdin", input="another-test-password-2026\n")
        self.assertNotEqual(reset.returncode, 0)
        self.assertIn("Stop", reset.stderr)
        stopped = self.cli("stop")
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertFalse((self.root / "instance.json").exists())
        self.assertEqual(self.cli("stop").returncode, 0)
        self.assertEqual(self.cli("status").returncode, 1)
        self.assertNotEqual(self.cli("health").returncode, 0)

    def test_monitoring_schedule_runs_after_cli_start_without_provider_credentials(self):
        from imagedetector.monitoring import Monitoring
        self.setup_password()
        store = Store(self.root)
        now = time.time()
        with store.connection() as db:
            model_id = db.execute('INSERT INTO models(name,created_at,updated_at) VALUES(?,?,?)',
                                  ('Scheduled fixture model',now,now)).lastrowid
        monitor = Monitoring(store)
        monitor.configure(model_id, {'enabled': True, 'engines': ['google'], 'interval_hours': 24})
        result = self.cli('start','--port',str(unused_port()))
        self.assertEqual(result.returncode,0,result.stderr)
        deadline = time.monotonic()+5
        runs=[]
        while time.monotonic()<deadline:
            runs=monitor.runs(model_id=model_id)
            if runs and runs[0]['status'] == 'failed':
                break
            time.sleep(.05)
        self.assertEqual(len(runs),1,runs)
        self.assertEqual(runs[0]['trigger'],'scheduled')
        self.assertEqual(runs[0]['status'],'failed',runs[0])
        self.assertEqual(runs[0]['coverage'][0]['status'],'unavailable')
        self.assertGreater(monitor.profile(model_id)['next_run_at'],now)

    def test_occupied_port_does_not_stop_unrelated_server_or_start_workers(self):
        self.setup_password()
        port = unused_port()
        unrelated = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", str(self.root)],
            cwd=PROJECT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.other_processes.append(unrelated)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                with opener.open(f"http://127.0.0.1:{port}", timeout=.25) as response:
                    self.assertEqual(response.status, 200)
                break
            except (OSError, urllib.error.URLError):
                time.sleep(.05)
        else:
            self.fail("Unrelated fixture server could not start")
        store = Store(self.root)
        with store.connection() as db:
            job_id = db.execute("INSERT INTO jobs(name,query,status,created_at,updated_at) "
                                "VALUES('Port conflict fixture','do not search','queued',?,?)",
                                (time.time(), time.time())).lastrowid
        result = self.cli("start", "--port", str(port))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Cannot listen", result.stderr)
        self.assertIsNone(unrelated.poll(), "A conflicting listener must not be terminated")
        with opener.open(f"http://127.0.0.1:{port}", timeout=2) as response:
            self.assertEqual(response.status, 200)
        with store.connection() as db:
            state = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()[0]
        self.assertEqual(state, "queued", "Workers must not start after a bind failure")
        self.assertFalse((self.root / "instance.json").exists())

    def test_backup_includes_committed_wal_state_and_remains_independent(self):
        self.setup_password()
        store = Store(self.root)
        live = store.connect()
        try:
            live.execute("PRAGMA wal_autocheckpoint=0")
            live.execute("INSERT INTO models(name,consent,created_at,updated_at) VALUES('Snapshot subject',1,?,?)",
                         (time.time(), time.time()))
            live.commit()
            result = self.cli("backup")
            self.assertEqual(result.returncode, 0, result.stderr)
            backup = Path(result.stdout.splitlines()[0])
            self.assertTrue(backup.is_file())
            with sqlite3.connect(backup) as snapshot:
                self.assertEqual(snapshot.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(snapshot.execute("SELECT name FROM models").fetchone()[0], "Snapshot subject")
                self.assertIsNotNone(snapshot.execute("SELECT value FROM settings WHERE key='auth_password'").fetchone())
            live.execute("UPDATE models SET name='Changed later'")
            live.commit()
            with sqlite3.connect(backup) as snapshot:
                self.assertEqual(snapshot.execute("SELECT name FROM models").fetchone()[0], "Snapshot subject")
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        finally:
            live.close()

    def test_environment_default_directory_and_bash_no_argument_status(self):
        result = self.cli("doctor")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["data_dir"], str(self.root))
        self.assertTrue((self.root / "catalog.sqlite3").exists())
        shell = subprocess.run(["bash", str(PROJECT / "image-detector.sh")],
                               cwd=self.root, env=self.env, text=True, capture_output=True, timeout=10)
        self.assertEqual(shell.returncode, 1)
        self.assertEqual(shell.stdout.strip(), "Not running")
        # The model installer must read the same environment-based data directory.
        models = subprocess.run([sys.executable, "-m", "imagedetector.model_assets", "check", "--models", "yunet"],
                                cwd=PROJECT, env=self.env, text=True, capture_output=True, timeout=10)
        report = json.loads(models.stdout)
        self.assertTrue(report["models"][0]["path"].startswith(str(self.root)))

    def test_malformed_state_files_are_not_running(self):
        Store(self.root)
        for content in ("not JSON", "null", "[]", '"text"', "{}", '{"pid":"abc"}',
                        json.dumps({"pid": os.getpid(), "process_start": process_start(os.getpid()),
                                    "data_dir": str(self.root)})):
            with self.subTest(content=content):
                (self.root / "instance.json").write_text(content)
                result = self.cli("status")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout.strip(), "Not running")
                self.assertNotIn("Traceback", result.stderr)

    def test_foreign_process_in_state_is_not_signaled(self):
        Store(self.root)
        foreign = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.other_processes.append(foreign)
        fake_state = {"pid": foreign.pid, "process_start": process_start(foreign.pid),
                      "host": "127.0.0.1", "port": unused_port(), "data_dir": str(self.root), "version": "1.0.0"}
        (self.root / "instance.json").write_text(json.dumps(fake_state))
        result = self.cli("stop", timeout=16)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(foreign.poll(), "Stop must verify service identity before signaling a PID")

    def test_bad_ports_fail_cleanly_for_start_and_serve(self):
        self.setup_password()
        for command in ("start", "serve"):
            for port in ("-1", "65536"):
                with self.subTest(command=command, port=port):
                    result = self.cli(command, "--port", port)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Port", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_password_is_required_and_short_passwords_rejected(self):
        failed = self.cli("start", "--port", str(unused_port()))
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("setup", failed.stderr)
        short = self.cli("setup", "--password-stdin", input="short\n")
        self.assertNotEqual(short.returncode, 0)
        store = Store(self.root)
        self.assertIsNone(store.setting("auth_password"))

    def test_invalid_database_reports_clean_error_without_overwriting_it(self):
        path = self.root / "catalog.sqlite3"
        original = b"not a SQLite database: preserve this fixture"
        path.write_bytes(original)
        result = self.cli("doctor")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("database", result.stderr.lower())
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(path.read_bytes(), original)

    def test_shutdown_preserves_pending_analysis_and_restart_recovers_it(self):
        from imagedetector.server import Application
        self.setup_password()
        store = Store(self.root)
        ids = []
        with store.connection() as db:
            for index in range(2):
                ids.append(db.execute(
                    "INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,mime,width,height,bytes,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (f"analysis-sha-{index}", f"analysis-pixel-{index}", "0", f"media/{index}.png",
                     f"thumbs/{index}.png", "image/png", 100, 100, 1, time.time()),
                ).lastrowid)
        started, release = threading.Event(), threading.Event()
        class BlockingAnalyzer:
            def analyze(inner, image_id):
                started.set()
                if not release.wait(5):
                    raise RuntimeError("Test release event timed out")
                with store.connection() as db:
                    db.execute("UPDATE images SET analysis_status='done' WHERE id=?", (image_id,))
                return {"status": "done"}
        app = Application(store, start_workers=False, analyzer=BlockingAnalyzer())
        try:
            app.queue_analysis(ids[0])
            self.assertTrue(started.wait(3))
            app.queue_analysis(ids[1])
            releaser = threading.Timer(.3, release.set)
            releaser.start()
            app.close()
            releaser.join(timeout=1)
        finally:
            release.set()
            if not app.closing:
                app.close()
        with store.connection() as db:
            statuses = [r[0] for r in db.execute("SELECT analysis_status FROM images ORDER BY id")]
        self.assertEqual(statuses, ["done", "queued"])
        self.assertFalse(app.queue_analysis(ids[1])["queued"])
        started_service = self.cli("start", "--port", str(unused_port()))
        self.assertEqual(started_service.returncode, 0, started_service.stderr)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with store.connection() as db:
                status = db.execute("SELECT analysis_status FROM images WHERE id=?", (ids[1],)).fetchone()[0]
            if status not in ("pending", "queued", "analyzing"):
                break
            time.sleep(.05)
        self.assertIn(status, ("done", "partial", "unavailable", "error"))


if __name__ == "__main__":
    unittest.main()

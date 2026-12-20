"""Service lifecycle, diagnostics, backups and password setup."""

from __future__ import annotations

import argparse
import fcntl
import getpass
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from . import __version__
from .auth import password_hash
from .db import Store


def default_data_dir():
    return os.environ.get("IMAGEDETECTOR_DATA_DIR", str(Path.home() / ".local" / "share" / "image-detector"))


def process_start(pid):
    try:
        return Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError, ValueError):
        return None


def instance(store):
    try:
        state = json.loads((store.root / "instance.json").read_text())
        required = {"pid", "process_start", "host", "port", "data_dir", "version"}
        if not isinstance(state, dict) or not required <= state.keys():
            return None
        pid = state["pid"]
        if type(pid) is not int or pid <= 1 or type(state["port"]) is not int or not 1 <= state["port"] <= 65535:
            return None
        if not all(isinstance(state[key], str) and state[key] for key in ("process_start", "host", "data_dir", "version")):
            return None
        if str(store.root) != state["data_dir"] or process_start(pid) != state["process_start"]:
            return None
        # A stale or damaged PID record must never target an unrelated process.
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        if not any(command[i:i+3] == [b"-m", b"imagedetector.cli", b"serve"] for i in range(len(command)-2)):
            return None
        os.kill(pid, 0)
        with (store.root / "service.lock").open("r+") as lockfile:
            try:
                fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass  # The actual serving process must still hold the directory lock.
            else:
                fcntl.flock(lockfile, fcntl.LOCK_UN)
                return None
        return state
    except (OSError, ValueError, KeyError, TypeError):
        return None


def serve(args, store):
    if not store.setting("auth_password"):
        raise RuntimeError("Set an owner password first: bash image-detector.sh setup")
    lockfile = open(store.root / "service.lock", "a+")
    try:
        fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lockfile.close()
        raise RuntimeError("Image Detector is already running for this data directory") from None
    from .server import Application, Server
    app = None
    server = None
    try:
        # Bind before starting workers, so a port conflict cannot run a hidden crawler.
        app = Application(store, start_workers=False)
        try:
            server = Server((args.host, args.port), app, args.allowed_host)
        except OSError as exc:
            raise RuntimeError(f"Cannot listen on {args.host}:{args.port}: {exc}. Choose another port with --port.") from exc
        app.crawler.start()
        app.resources.start()
        app.monitoring.start()
        with store.connection() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM images WHERE analysis_status IN ('pending','queued','analyzing')")]
        for image_id in ids:
            app.queue_analysis(image_id)
        state = {"pid": os.getpid(), "process_start": process_start(os.getpid()),
                 "host": args.host, "port": server.server_port, "data_dir": str(store.root), "version": __version__}
        state_file = store.root / "instance.json"
        temporary = store.root / "instance.json.tmp"
        temporary.write_text(json.dumps(state))
        temporary.chmod(0o600)
        os.replace(temporary, state_file)
        stopping = threading.Event()

        def stop(_signal, _frame):
            if not stopping.is_set():
                stopping.set()
                threading.Thread(target=server.shutdown, name="shutdown", daemon=True).start()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        url_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
        print(f"Image Detector {__version__}: http://{url_host}:{server.server_port}", flush=True)
        store.log("INFO", f"Server started on {args.host}:{server.server_port}")
        server.serve_forever(poll_interval=.25)
    finally:
        if server:
            server.server_close()
        if app:
            app.close()
        state_file = store.root / "instance.json"
        try:
            state = json.loads(state_file.read_text())
            if isinstance(state, dict) and state.get("pid") == os.getpid():
                state_file.unlink()
        except (OSError, ValueError):
            pass
        fcntl.flock(lockfile, fcntl.LOCK_UN)
        lockfile.close()


def start(args, store):
    current = instance(store)
    if current:
        print(f"Already running: PID {current['pid']}, port {current['port']}")
        return 0
    if not store.setting("auth_password"):
        raise RuntimeError("Run bash image-detector.sh setup before starting")
    command = [sys.executable, "-m", "imagedetector.cli", "serve", "--data-dir", str(store.root), "--host", args.host, "--port", str(args.port)]
    for host in args.allowed_host:
        command.extend(("--allowed-host", host))
    logfile = store.root / "logs" / "server.log"
    with logfile.open("ab") as out:
        child = subprocess.Popen(command, cwd=Path(__file__).resolve().parent.parent,
                                 stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                 start_new_session=True, close_fds=True)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if child.poll() is not None:
            tail = logfile.read_text(errors="replace")[-4000:]
            raise RuntimeError("Startup failed. Recent server log:\n" + tail)
        current = instance(store)
        if current and current["pid"] == child.pid:
            print(f"Started Image Detector (PID {child.pid})")
            print(f"Open http://127.0.0.1:{current['port']}")
            print(f"Logs: {logfile}")
            return 0
        time.sleep(.15)
    raise RuntimeError(f"Startup has not completed. Inspect {logfile}; do not launch another copy.")


def stop(store):
    current = instance(store)
    if not current:
        print("Not running for this data directory")
        return 0
    # Pin the process identity where Linux exposes pidfds, closing the tiny PID
    # reuse race between validation and the signal. Termux can use the recheck.
    if hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
        try:
            pidfd = os.pidfd_open(current["pid"])
        except (OSError, PermissionError):
            pidfd = None
        if pidfd is not None:
            try:
                if not instance(store):
                    raise RuntimeError("Service identity changed; no signal was sent")
                signal.pidfd_send_signal(pidfd, signal.SIGTERM)
            finally:
                os.close(pidfd)
        elif instance(store):
            os.kill(current["pid"], signal.SIGTERM)
    elif instance(store):
        os.kill(current["pid"], signal.SIGTERM)
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if not instance(store):
            print("Stopped Image Detector")
            return 0
        time.sleep(.2)
    raise RuntimeError("Shutdown is still finishing active work. Check status shortly; no forced kill was sent.")


def doctor(store):
    from PIL import Image, features
    from .recognition import Analyzer
    checks = {"version": __version__, "python": sys.version.split()[0], "data_dir": str(store.root),
              "password_configured": bool(store.setting("auth_password")), "service": instance(store),
              "codecs": {"JPEG": features.check("jpg"), "PNG": True, "WEBP": features.check("webp")}}
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        checks["codecs"]["HEIF"] = True
    except ImportError:
        checks["codecs"]["HEIF"] = False
    Image.init()
    checks["codecs"]["AVIF"] = "AVIF" in Image.OPEN
    with store.connection() as db:
        checks["database"] = db.execute("PRAGMA quick_check").fetchone()[0]
        checks["schema"] = db.execute("PRAGMA user_version").fetchone()[0]
    checks["recognition"] = Analyzer(store).capabilities()
    try:
        import psutil
        checks["psutil"] = psutil.__version__
    except ImportError:
        checks["psutil"] = "unavailable; disk usage remains available"
    print(json.dumps(checks, indent=2, ensure_ascii=False))
    return 0 if checks["database"] == "ok" else 1


def parser():
    p = argparse.ArgumentParser(description="Image Detector private image collection server")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("setup", "serve", "start", "stop", "restart", "status", "health", "doctor", "backup", "logs"):
        s = sub.add_parser(name)
        s.add_argument("--data-dir", default=default_data_dir())
        if name in ("serve", "start", "restart"):
            s.add_argument("--host", default="127.0.0.1")
            s.add_argument("--port", type=int, default=8787)
            s.add_argument("--allowed-host", action="append", default=[])
        if name == "setup":
            s.add_argument("--password-stdin", action="store_true", help="Read password from stdin; do not put passwords in shell arguments")
            s.add_argument("--generate-password", action="store_true", help="Generate and print an initial password")
        if name == "logs":
            s.add_argument("--lines", type=int, default=60)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    os.umask(0o077)
    try:
        if args.command in ("serve", "start", "restart") and not 1 <= args.port <= 65535:
            raise ValueError("Port must be 1–65535")
        store = Store(args.data_dir)
        if args.command == "setup":
            if instance(store):
                raise RuntimeError("Stop Image Detector before changing its password")
            if args.password_stdin and args.generate_password:
                raise ValueError("Choose one password input method")
            if args.generate_password:
                password = secrets.token_urlsafe(21)
            elif args.password_stdin:
                password = sys.stdin.readline().rstrip("\r\n")
            else:
                password = getpass.getpass("Owner password (at least 12 characters): ")
                if password != getpass.getpass("Repeat password: "):
                    raise ValueError("Passwords do not match")
            store.set_setting("auth_password", password_hash(password))
            print("Owner password saved.")
            if args.generate_password:
                print("Initial password (save it now): " + password)
            return 0
        if args.command == "serve":
            serve(args, store)
            return 0
        if args.command in ("start", "restart"):
            if args.command == "restart":
                stop(store)
            return start(args, store)
        if args.command == "stop":
            return stop(store)
        if args.command == "status":
            current = instance(store)
            print(json.dumps(current, indent=2) if current else "Not running")
            return 0 if current else 1
        if args.command == "doctor":
            return doctor(store)
        if args.command == "health":
            current = instance(store)
            if not current:
                raise RuntimeError("Not running")
            host = "127.0.0.1" if current["host"] == "0.0.0.0" else current["host"]
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"http://{host}:{current['port']}/api/health", timeout=5) as response:
                print(response.read().decode())
            return 0
        if args.command == "backup":
            print(store.backup())
            print("This backs up catalog metadata and references. Copy the media directory too for a complete backup.")
            return 0
        if args.command == "logs":
            file = store.root / "logs" / "image-detector.log"
            if file.exists():
                print("\n".join(file.read_text(errors="replace").splitlines()[-max(1, min(args.lines, 10000)):]))
            return 0
    except (RuntimeError, ValueError, OSError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

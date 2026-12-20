"""Private single-owner authentication: scrypt, expiring cookies and CSRF."""

from collections import defaultdict, deque
import hashlib
import hmac
import secrets
import threading
import time


def password_hash(password):
    if not isinstance(password, str) or len(password) < 12 or len(password) > 1024:
        raise ValueError("Use a password of 12–1024 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    return {"algorithm": "scrypt", "salt": salt.hex(), "digest": digest.hex(), "n": 16384, "r": 8, "p": 1}


def verify_password(password, stored):
    if not stored or not isinstance(password, str) or len(password) > 1024:
        return False
    try:
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(stored["salt"]),
                                n=stored["n"], r=stored["r"], p=stored["p"], dklen=32)
        return hmac.compare_digest(digest.hex(), stored["digest"])
    except (KeyError, ValueError, TypeError):
        return False


class Auth:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.sessions = {}
        self.attempts = defaultdict(deque)

    def login(self, password, peer):
        now = time.monotonic()
        with self.lock:
            attempts = self.attempts[peer]
            while attempts and attempts[0] < now - 600:
                attempts.popleft()
            if len(attempts) >= 8:
                raise PermissionError("Too many login attempts; wait 10 minutes")
            attempts.append(now)
        if not verify_password(password, self.store.setting("auth_password")):
            raise ValueError("Incorrect password")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.lock:
            self.attempts.pop(peer, None)
            self.sessions = {k: v for k, v in self.sessions.items() if v["expires"] > now}
            if len(self.sessions) >= 100:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[token] = {"csrf_token": csrf, "expires": now + 12 * 3600}
        return token, csrf

    def session(self, token):
        with self.lock:
            value = self.sessions.get(token)
            if value and value["expires"] > time.monotonic():
                return dict(value)
            self.sessions.pop(token, None)
        return None

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)

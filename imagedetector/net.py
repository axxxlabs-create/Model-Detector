"""Bounded HTTP downloads with public-address pinning and robots enforcement.

No proxy environment variables are consumed. Every redirect is validated again.
DNS results are resolved once and the chosen socket address is pinned while TLS
still verifies the original hostname, preventing DNS rebinding between checks.
"""
from __future__ import annotations

from dataclasses import dataclass
from email.utils import parsedate_to_datetime
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from urllib.parse import urljoin, urlsplit, urlunsplit, quote
from urllib.robotparser import RobotFileParser

USER_AGENT = "ImageDetector/1.0 (+private image collection; Python)"
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


class FetchError(RuntimeError):
    def __init__(self, message, *, retryable=False, status=None, retry_after=0):
        super().__init__(message)
        self.retryable = retryable
        self.status = status
        self.retry_after = retry_after


class BlockedURL(FetchError):
    pass


class RobotsDenied(FetchError):
    pass


@dataclass
class FetchResponse:
    data: bytes
    url: str
    status: int
    headers: dict

    @property
    def text(self):
        return self.data.decode("utf-8", errors="replace")


def normalize_url(url):
    """Normalize HTTP(S) URLs without changing query semantics."""
    if not isinstance(url, str) or not url or len(url) > 8192:
        raise BlockedURL("Empty or oversized URL")
    if any(ord(c) < 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise BlockedURL("Control characters or backslashes in URL")
    try:
        p = urlsplit(url.strip())
        if p.scheme.lower() not in ("http", "https") or not p.hostname:
            raise BlockedURL("Only absolute HTTP and HTTPS URLs are allowed")
        if p.username is not None or p.password is not None:
            raise BlockedURL("URLs containing credentials are not allowed")
        host = p.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        port = p.port
        if port not in (None, 80, 443):
            raise BlockedURL("Only public web ports 80 and 443 are allowed")
        display = "[" + host + "]" if ":" in host else host
        if port is not None and port != (443 if p.scheme.lower() == "https" else 80):
            display += ":" + str(port)
        # Preserve percent escapes and reserved URL characters.
        path = quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~")
        query = quote(p.query, safe="%/:?@!$&'()*+,;=-._~[]")
        return urlunsplit((p.scheme.lower(), display, path, query, ""))
    except (ValueError, UnicodeError) as exc:
        raise BlockedURL("Malformed URL") from exc


def public_addresses(url, resolver=socket.getaddrinfo):
    url = normalize_url(url)
    p = urlsplit(url)
    host = p.hostname
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".home")):
        raise BlockedURL("Local hostnames are not allowed")
    port = p.port or (443 if p.scheme == "https" else 80)
    try:
        values = resolver(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise FetchError("DNS resolution failed for " + host, retryable=True) from exc
    if not values:
        raise FetchError("No DNS records for " + host, retryable=True)
    result = []
    for family, socktype, proto, _canonname, sockaddr in values:
        try:
            addr = ipaddress.ip_address(sockaddr[0].split("%")[0])
        except ValueError as exc:
            raise BlockedURL("Invalid resolved address") from exc
        if not addr.is_global or addr.is_multicast or addr.is_unspecified:
            raise BlockedURL("Private, reserved or local network addresses are not allowed")
        if addr.version == 6 and (addr.ipv4_mapped or addr.sixtofour or addr.teredo or any(addr in prefix for prefix in _NAT64)):
            raise BlockedURL("IPv6 transition addresses are not allowed")
        result.append((family, socktype, proto, sockaddr))
    return url, result


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, addresses, timeout=20, secure=False):
        super().__init__(host, port=port, timeout=timeout)
        self.addresses = addresses
        self.secure = secure

    def connect(self):
        last = None
        for family, socktype, proto, sockaddr in self.addresses:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(self.timeout)
            try:
                sock.connect(sockaddr)
                if self.secure:
                    sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
                self.sock = sock
                return
            except OSError as exc:
                last = exc
                sock.close()
        raise last or OSError("Unable to connect")


class SafeFetcher:
    def __init__(self, *, timeout=20, user_agent=USER_AGENT, stop_event=None):
        self.timeout = min(max(float(timeout), 1), 60)
        self.user_agent = user_agent
        self.stop_event = stop_event
        self._lock = threading.RLock()
        self._next_request = {}
        self._robots = {}
        self._robots_locks = {}

    def _wait(self, seconds):
        if seconds <= 0:
            return
        if self.stop_event:
            if self.stop_event.wait(seconds):
                raise FetchError("Download interrupted", retryable=True)
        else:
            time.sleep(seconds)

    def _pace(self, origin, delay):
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next_request.get(origin, now))
            self._next_request[origin] = slot + max(0.5, float(delay))
        self._wait(slot - now)

    def _robots_allowed(self, url, delay):
        p = urlsplit(url)
        origin = p.scheme + "://" + p.netloc
        with self._lock:
            lock = self._robots_locks.setdefault(origin, threading.Lock())
        with lock:
            cached = self._robots.get(origin)
            if not cached or cached[0] < time.monotonic():
                parser = RobotFileParser(origin + "/robots.txt")
                try:
                    response = self.fetch(origin + "/robots.txt", max_bytes=512 * 1024,
                                          delay=delay, honor_robots=False, max_redirects=3)
                    parser.parse(response.text.splitlines())
                except FetchError as exc:
                    if exc.status in (404, 410):
                        parser.parse(["User-agent: *", "Allow: /"])
                    elif exc.status in (401, 403):
                        parser.parse(["User-agent: *", "Disallow: /"])
                    else:
                        # Do not crawl through temporary robots/network failures.
                        raise FetchError("Cannot check robots.txt: " + str(exc), retryable=exc.retryable,
                                         retry_after=exc.retry_after) from exc
                cached = (time.monotonic() + 1800, parser)
                self._robots[origin] = cached
        parser = cached[1]
        if not parser.can_fetch(self.user_agent, url):
            raise RobotsDenied("Blocked by robots.txt: " + origin)
        return max(float(delay), parser.crawl_delay(self.user_agent) or parser.crawl_delay("*") or 0)

    def fetch(self, url, *, max_bytes=20 * 1024 * 1024, delay=2.0,
              honor_robots=True, headers=None, max_redirects=5, url_policy=None):
        max_bytes = max(1, int(max_bytes))
        url = normalize_url(url)
        seen = set()
        for _ in range(max_redirects + 1):
            if self.stop_event and self.stop_event.is_set():
                raise FetchError("Download interrupted", retryable=True)
            url, addresses = public_addresses(url)
            if url_policy is not None and not url_policy(url):
                raise BlockedURL("URL is excluded by job domain filters")
            if url in seen:
                raise FetchError("Redirect loop")
            seen.add(url)
            p = urlsplit(url)
            origin = p.scheme + "://" + p.netloc
            effective_delay = self._robots_allowed(url, delay) if honor_robots else delay
            self._pace(origin, effective_delay)
            request_headers = {"User-Agent": self.user_agent, "Accept": "*/*",
                               "Accept-Encoding": "identity", "Connection": "close"}
            if headers:
                # No caller-supplied Host, Cookie or connection header can alter routing.
                for key, value in headers.items():
                    allowed = key.lower() in ("accept", "referer", "accept-language", "x-requested-with")
                    # The Brave API token is permitted only over TLS with all
                    # redirects disabled, so it cannot follow another origin.
                    token_allowed = key.lower() == "x-subscription-token" and max_redirects == 0 and p.scheme == "https"
                    if allowed or token_allowed:
                        request_headers[str(key)] = str(value)
            conn = _PinnedHTTPConnection(p.hostname, p.port or (443 if p.scheme == "https" else 80),
                                         addresses, timeout=self.timeout, secure=p.scheme == "https")
            try:
                conn.request("GET", p.path + ("?" + p.query if p.query else ""), headers=request_headers)
                response = conn.getresponse()
                status = response.status
                out_headers = {k.lower(): v for k, v in response.getheaders()}
                if status in (301, 302, 303, 307, 308):
                    location = out_headers.get("location")
                    if not location:
                        raise FetchError("Redirect without Location", status=status)
                    next_url = normalize_url(urljoin(url, location))
                    if p.scheme == "https" and urlsplit(next_url).scheme != "https":
                        raise BlockedURL("HTTPS downgrade redirect refused")
                    url = next_url
                    continue
                if status != 200:
                    retry_after = 0
                    value = out_headers.get("retry-after", "")
                    try:
                        retry_after = float(value)
                    except ValueError:
                        try:
                            retry_after = parsedate_to_datetime(value).timestamp() - time.time()
                        except (ValueError, TypeError, OverflowError):
                            pass
                    raise FetchError("HTTP " + str(status) + " from " + p.hostname,
                                     status=status, retryable=status in (408, 425, 429, 500, 502, 503, 504),
                                     retry_after=min(3600, max(0, retry_after)))
                content_encoding = out_headers.get("content-encoding", "identity").lower()
                if content_encoding not in ("identity", ""):
                    raise FetchError("Unexpected compressed HTTP transfer encoding")
                length = out_headers.get("content-length")
                if length:
                    try:
                        if int(length) > max_bytes:
                            raise FetchError("Response exceeds download size limit")
                    except ValueError:
                        raise FetchError("Invalid Content-Length")
                chunks = []
                total = 0
                deadline = time.monotonic() + self.timeout * 3
                while True:
                    if time.monotonic() > deadline:
                        raise FetchError("Download exceeded total time limit", retryable=True)
                    if self.stop_event and self.stop_event.is_set():
                        raise FetchError("Download interrupted", retryable=True)
                    chunk = response.read(min(65536, max_bytes - total + 1))
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise FetchError("Response exceeds download size limit")
                    chunks.append(chunk)
                if length and total != int(length):
                    raise FetchError("Incomplete download", retryable=True)
                return FetchResponse(b"".join(chunks), url, status, out_headers)
            except FetchError:
                raise
            except (OSError, http.client.HTTPException) as exc:
                raise FetchError("Network error: " + str(exc), retryable=True) from exc
            finally:
                conn.close()
        raise FetchError("Too many redirects")

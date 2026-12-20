"""Bounded, explicit search adapters for model mention monitoring.

The public DuckDuckGo HTML adapter is unofficial. Six named engines use
SerpAPI; Brave uses its official API. Missing credentials, challenges and
changed response shapes are coverage failures, never successful empty scans.
Adapters retrieve a single result page and never fetch result-page content.
"""
from __future__ import annotations

from html import unescape
from html.parser import HTMLParser
import ipaddress
import json
import math
import re
from urllib.parse import parse_qsl, quote, quote_plus, urlencode, urljoin, urlsplit, urlunsplit

from .net import FetchError, SafeFetcher, normalize_url


_ENGINES = (
    ("google", "Google", "serpapi", "SerpAPI", "serpapi_key"),
    ("bing", "Bing", "serpapi", "SerpAPI", "serpapi_key"),
    ("yahoo", "Yahoo", "serpapi", "SerpAPI", "serpapi_key"),
    ("duckduckgo", "DuckDuckGo", "public_html", "DuckDuckGo HTML (unofficial)", None),
    ("yandex", "Yandex", "serpapi", "SerpAPI", "serpapi_key"),
    ("baidu", "Baidu", "serpapi", "SerpAPI", "serpapi_key"),
    ("naver", "Naver", "serpapi", "SerpAPI", "serpapi_key"),
    ("brave", "Brave", "official_api", "Brave Search API", "brave_key"),
)
ENGINE_IDS = tuple(row[0] for row in _ENGINES)
_KEYS = ("serpapi_key", "brave_key")
_QUERY_PARAMETER = {"google": "q", "bing": "q", "yahoo": "p", "yandex": "text", "baidu": "q", "naver": "query"}
_TRACKING = {"fbclid", "gclid", "dclid", "msclkid", "igshid", "mc_cid", "mc_eid"}
_MANUAL = {
    "google": ("https://www.google.com/search", "q"),
    "bing": ("https://www.bing.com/search", "q"),
    "yahoo": ("https://search.yahoo.com/search", "p"),
    "duckduckgo": ("https://duckduckgo.com/", "q"),
    "yandex": ("https://yandex.com/search/", "text"),
    "baidu": ("https://www.baidu.com/s", "wd"),
    "naver": ("https://search.naver.com/search.naver", "query"),
    "brave": ("https://search.brave.com/search", "q"),
}


class SearchResponseError(ValueError):
    """An engine response cannot establish a completed result page."""


def validate_provider_config(data, previous=None):
    """Private configuration; callers must expose only configured flags."""
    if not isinstance(data, dict) or set(data) - set(_KEYS):
        raise ValueError("Provider settings accept only serpapi_key and brave_key")
    previous = previous or {}
    result = {}
    for name in _KEYS:
        value = data.get(name, previous.get(name, ""))
        if not isinstance(value, str) or len(value) > 1024:
            raise ValueError(f"{name} must be text of at most 1024 characters")
        if any(ord(char) < 32 or ord(char) > 126 for char in value):
            raise ValueError(f"{name} must contain printable ASCII characters")
        result[name] = value.strip()
    return result


def _query(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        raise ValueError("Search query must contain 1–1000 characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("Search queries cannot contain control characters")
    return value.strip()


def manual_search_url(engine_id, query):
    if engine_id not in _MANUAL:
        raise ValueError("Unknown search engine")
    target, parameter = _MANUAL[engine_id]
    return target + "?" + urlencode({parameter: _query(query)})


def normalize_result_url(value):
    """Remove known tracking parameters while retaining post IDs and fragments.

    This performs syntax/literal-address checks without DNS or page fetches.
    Any later server fetch must still use SafeFetcher for DNS pinning.
    """
    try:
        normalized = normalize_url(value)
    except FetchError as exc:
        raise ValueError(str(exc)) from None
    parts = urlsplit(normalized)
    host = parts.hostname
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".home", ".home.arpa", ".lan")):
        raise ValueError("Local result URLs are not allowed")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # Reject single-label and alternate numeric IPv4 forms without DNS.
        if ("." not in host or not re.search(r"[a-z]", host.rsplit(".", 1)[-1], re.I) or
                any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label, re.I) for label in host.split("."))):
            raise ValueError("A public result hostname is required")
    else:
        if (not address.is_global or address.is_multicast or address.is_unspecified or
                (address.version == 6 and (address.ipv4_mapped or address.sixtofour or address.teredo or
                                          address in ipaddress.ip_network("64:ff9b::/96") or
                                          address in ipaddress.ip_network("64:ff9b:1::/48")))):
            raise ValueError("Private, reserved or local result URLs are not allowed")
    kept = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True)
            if not name.casefold().startswith("utm_") and name.casefold() not in _TRACKING]
    # Fragment routes can identify separate posts, so retain them unlike fetch URLs.
    fragment = quote(urlsplit(value.strip()).fragment, safe="/%:@!$&'()*+,;=?-._~")
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept, doseq=True), fragment))


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _plain(value, maximum):
    if not isinstance(value, str):
        return ""
    parser = _Text()
    parser.feed(value[:maximum * 4])
    return " ".join("".join(parser.parts).split())[:maximum]


class _DuckHTML(HTMLParser):
    """Read only organic result title links and their adjacent snippets."""
    _VOID = {"br", "img", "input", "meta", "link", "hr", "area", "base", "col", "embed", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results = []
        self.capture = None
        self.empty = False
        self.challenge = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(attrs.get("class", "").split())
        if "no-results" in classes or "no-results__message" in classes:
            self.empty = True
        if any("anomaly-modal" in value or "challenge-form" in value for key, value in attrs.items() if key in ("class", "id") and value):
            self.challenge = True
        if self.capture and tag not in self._VOID:
            self.capture["depth"] += 1
        if tag == "a" and "result__a" in classes:
            self.results.append({"url": attrs.get("href", ""), "title": "", "snippet": ""})
            self.capture = {"field": "title", "depth": 1, "parts": []}
        elif "result__snippet" in classes and self.results:
            self.capture = {"field": "snippet", "depth": 1, "parts": []}

    def handle_endtag(self, tag):
        if self.capture and tag not in self._VOID:
            self.capture["depth"] -= 1
            if self.capture["depth"] == 0:
                self.results[-1][self.capture["field"]] = "".join(self.capture["parts"])
                self.capture = None

    def handle_data(self, data):
        if self.capture:
            self.capture["parts"].append(data)


def _duck_target(url):
    target = urljoin("https://html.duckduckgo.com/", unescape(url))
    parts = urlsplit(target)
    if parts.hostname in ("duckduckgo.com", "www.duckduckgo.com", "html.duckduckgo.com") and parts.path.startswith("/l/"):
        params = dict(parse_qsl(parts.query))
        target = params.get("uddg", "")
    return target


class ProviderRegistry:
    def __init__(self, config=None, fetcher=None):
        # A callable supplies freshly saved keys without mutating a registry
        # while another request is executing. Each search keeps one snapshot.
        self._config_source = config if config is not None else {}
        self.fetcher = fetcher or SafeFetcher(timeout=20)

    def _configuration(self):
        raw = self._config_source() if callable(self._config_source) else self._config_source
        return validate_provider_config(raw)

    def public_configuration(self):
        config = self._configuration()
        return {name + "_configured": bool(config[name]) for name in _KEYS}

    @staticmethod
    def _catalog(config):
        return [{"id": identifier, "name": name, "mode": mode, "provider": provider,
                 "available": key is None or bool(config[key]),
                 "reason": ("Unofficial HTML adapter; challenges or page changes can block a run." if key is None
                            else "" if config[key] else f"Configure {'SerpAPI' if key == 'serpapi_key' else 'Brave Search'} credentials to search this engine."),
                 "requires_key": key is not None, "max_results": 20, "coverage": "First result page only; configured does not mean live reachable."}
                for identifier, name, mode, provider, key in _ENGINES]

    def catalog(self):
        return self._catalog(self._configuration())

    @staticmethod
    def _redact(value, config):
        text = str(value)
        for key in config.values():
            if key:
                for representation in {key, quote(key, safe=""), quote_plus(key)}:
                    text = text.replace(representation, "[redacted]")
        text = re.sub(r"(?i)(api_key|x-subscription-token)([\s=:\"']+)[^\s&<>\"']+", r"\1\2[redacted]", text)
        return text

    def search(self, engine_id, query, limit=10):
        if engine_id not in ENGINE_IDS:
            raise ValueError("Unknown search engine")
        query = _query(query)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise ValueError("Search result limit must be between 1 and 20")
        config = self._configuration()
        info = next(row for row in self._catalog(config) if row["id"] == engine_id)
        result = {"engine": engine_id, "provider": info["provider"], "mode": info["mode"],
                  "status": "unavailable", "results": [], "error": "", "retryable": False, "retry_after": 0,
                  "coverage": info["coverage"]}
        if not info["available"]:
            result["error"] = info["reason"]
            return result
        if engine_id == "yandex" and len(query) > 400:
            return {**result, "status": "error", "error": "Yandex queries are limited to 400 characters; shorten this query."}
        try:
            if engine_id == "duckduckgo":
                rows = self._duckduckgo(query)
            elif engine_id == "brave":
                rows = self._brave(query, limit, config)
            else:
                rows = self._serpapi(engine_id, query, config)
            cleaned, seen = [], set()
            for item in rows[:500]:
                if not isinstance(item, dict):
                    continue
                try:
                    url = normalize_result_url(self._redact(item.get("url", ""), config))
                except ValueError:
                    continue
                if url in seen:
                    continue
                seen.add(url)
                cleaned.append({"url": url,
                                "title": self._redact(_plain(item.get("title"), 1000), config),
                                "snippet": self._redact(_plain(item.get("snippet"), 4000), config)})
                if len(cleaned) >= limit:
                    break
            if rows and not cleaned:
                raise SearchResponseError("Search results contained no usable public links; coverage is unverified")
            return {**result, "status": "completed", "results": cleaned}
        except (FetchError, SearchResponseError, ValueError, UnicodeError) as exc:
            retry_after = getattr(exc, "retry_after", 0)
            retry_after = min(3600, max(0, float(retry_after))) if isinstance(retry_after, (int, float)) and math.isfinite(retry_after) else 0
            return {**result, "status": "error", "error": self._redact(str(exc), config)[:1200],
                    "retryable": bool(getattr(exc, "retryable", False)), "retry_after": retry_after}
        except Exception as exc:
            # Unexpected transport exceptions may contain URLs or credentials.
            return {**result, "status": "error", "error": "Search provider failed: " + type(exc).__name__}

    @staticmethod
    def _json(response):
        try:
            payload = json.loads(response.data)
        except (ValueError, UnicodeError) as exc:
            raise SearchResponseError("Search provider returned non-JSON data; it may be challenged or unavailable.") from exc
        if not isinstance(payload, dict):
            raise SearchResponseError("Search response is not a JSON object")
        return payload

    def _serpapi(self, engine_id, query, config):
        params = {"engine": engine_id, _QUERY_PARAMETER[engine_id]: query,
                  "api_key": config["serpapi_key"], "output": "json"}
        if engine_id == "naver":
            params["where"] = "web"
        response = self.fetcher.fetch("https://serpapi.com/search.json?" + urlencode(params),
                                      max_bytes=3 * 1024 * 1024, delay=2, honor_robots=False,
                                      max_redirects=0, headers={"Accept": "application/json"})
        data = self._json(response)
        if data.get("error"):
            raise SearchResponseError("SerpAPI: " + str(data["error"]))
        metadata = data.get("search_metadata", {})
        if not isinstance(metadata, dict) or metadata.get("status", "Success") != "Success":
            raise SearchResponseError("SerpAPI did not return a completed search")
        field = "web_results" if engine_id == "naver" else "organic_results"
        rows = data.get(field)
        if not isinstance(rows, list):
            raise SearchResponseError(f"SerpAPI response is missing {field}; coverage is unverified")
        if rows and not any(isinstance(row, dict) and isinstance(row.get("link"), str) and row["link"] for row in rows):
            raise SearchResponseError("SerpAPI returned invalid result entries; coverage is unverified")
        return [{"url": row.get("link", ""), "title": row.get("title", ""), "snippet": row.get("snippet", "")}
                for row in rows[:500] if isinstance(row, dict)]

    def _brave(self, query, limit, config):
        params = {"q": query, "count": limit, "text_decorations": "false"}
        response = self.fetcher.fetch("https://api.search.brave.com/res/v1/web/search?" + urlencode(params),
                                      max_bytes=3 * 1024 * 1024, delay=2, honor_robots=False, max_redirects=0,
                                      headers={"Accept": "application/json", "X-Subscription-Token": config["brave_key"]})
        data = self._json(response)
        if data.get("error"):
            raise SearchResponseError("Brave Search: " + str(data["error"]))
        web = data.get("web")
        if not isinstance(web, dict) or not isinstance(web.get("results"), list):
            raise SearchResponseError("Brave response is missing web results; coverage is unverified")
        if web["results"] and not any(isinstance(row, dict) and isinstance(row.get("url"), str) and row["url"] for row in web["results"]):
            raise SearchResponseError("Brave returned invalid result entries; coverage is unverified")
        return [{"url": row.get("url", ""), "title": row.get("title", ""), "snippet": row.get("description", "")}
                for row in web["results"][:500] if isinstance(row, dict)]

    def _duckduckgo(self, query):
        url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
        response = self.fetcher.fetch(url, max_bytes=3 * 1024 * 1024, delay=3, honor_robots=True,
                                      max_redirects=2, headers={"Accept": "text/html"},
                                      url_policy=lambda value: urlsplit(value).hostname in ("html.duckduckgo.com", "duckduckgo.com", "www.duckduckgo.com"))
        parser = _DuckHTML()
        parser.feed(response.text)
        if parser.challenge or "anomaly.js" in response.text.lower():
            raise SearchResponseError("DuckDuckGo presented a challenge. This query was not completed; retry later or search manually.")
        if not parser.results and not parser.empty:
            raise SearchResponseError("DuckDuckGo HTML results were not recognized. The service may be challenged or its format may have changed.")
        return [{**row, "url": _duck_target(row["url"])} for row in parser.results[:500]]

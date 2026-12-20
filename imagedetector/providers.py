"""DuckDuckGo-only image discovery through its public web image endpoint.

This is an unofficial adapter. A challenge or upstream format change is a
visible job failure; no CAPTCHA solving, proxy rotation or fallback engine is
used. Search metadata is not a license to reuse the corresponding images.
Endpoint behavior is documented in the upstream fastai/fastbook utils.py and
DuckDuckGo engines of deedy5/ddgs and searxng/searxng (checked 2026-12-19).
"""
from __future__ import annotations
import json
import re
from urllib.parse import urlencode, urljoin, urlsplit, parse_qsl

from .net import SafeFetcher, FetchError


class SearchUnavailable(FetchError):
    pass


class DuckDuckGoProvider:
    def __init__(self, fetcher=None):
        self.fetcher = fetcher or SafeFetcher()

    def search(self, query, *, cursor=None, safesearch="moderate", delay=2.0):
        if not isinstance(query, str) or not query.strip():
            return {"results": [], "next": None}
        # A new token is obtained for every page, so persisted cursors remain
        # usable after a process restart or token expiration.
        landing = "https://duckduckgo.com/?" + urlencode({"q": query, "iax": "images", "ia": "images"})
        response = self.fetcher.fetch(landing, max_bytes=3 * 1024 * 1024, delay=max(delay, 2),
                                      honor_robots=False)
        text = response.text
        token = None
        for pattern in (r'vqd\s*[:=]\s*["\']([^"\']+)["\']', r'vqd=([\w-]+)',
                        r'name=["\']vqd["\'][^>]*value=["\']([^"\']+)'):
            match = re.search(pattern, text)
            if match:
                token = match.group(1)
                break
        if not token or len(token) > 512:
            raise SearchUnavailable("DuckDuckGo did not provide an image search token; the service may be rate limited, challenged, or changed. Try again later.")
        params = {"l": "us-en", "o": "json", "q": query, "vqd": token,
                  "f": ",,,,,", "p": {"on": "1", "moderate": "-1", "off": "-2"}.get(safesearch, "-1")}
        if cursor:
            # Persist only the numeric result offset, never an upstream URL or token.
            if isinstance(cursor, dict):
                offset = cursor.get("s", 0)
            else:
                offset = cursor
            try:
                params["s"] = str(max(0, min(int(offset), 100000)))
            except (ValueError, TypeError):
                raise SearchUnavailable("Invalid saved DuckDuckGo pagination cursor")
        target = "https://duckduckgo.com/i.js?" + urlencode(params)
        result = self.fetcher.fetch(target, max_bytes=5 * 1024 * 1024, delay=max(delay, 2),
                                   honor_robots=False,
                                   headers={"Referer": landing, "Accept": "application/json", "X-Requested-With": "XMLHttpRequest"})
        try:
            data = json.loads(result.data)
        except (ValueError, UnicodeError) as exc:
            raise SearchUnavailable("DuckDuckGo returned a challenge or non-JSON response. Search was stopped; retry later.") from exc
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise SearchUnavailable("DuckDuckGo image response format changed or access was challenged")
        items = []
        seen = set()
        for item in data["results"][:1000]:
            if not isinstance(item, dict) or not isinstance(item.get("image"), str):
                continue
            if item["image"] in seen:
                continue
            seen.add(item["image"])
            items.append({"image": item["image"], "url": str(item.get("url") or ""),
                          "title": str(item.get("title") or "")[:2000],
                          "width": item.get("width"), "height": item.get("height")})
        next_cursor = None
        if items and isinstance(data.get("next"), str):
            nxt = urlsplit(urljoin("https://duckduckgo.com/", data["next"]))
            if nxt.scheme == "https" and nxt.hostname == "duckduckgo.com" and nxt.path == "/i.js":
                try:
                    value = int(dict(parse_qsl(nxt.query)).get("s", -1))
                    previous = int(params.get("s", -1))
                    if 0 <= value <= 100000 and value > previous:
                        next_cursor = {"s": value}
                except (ValueError, TypeError):
                    pass
        return {"results": items, "next": next_cursor}

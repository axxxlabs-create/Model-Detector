# Reputation monitoring: search-engine coverage

Provider documentation checked **2026-12-19**. The monitoring adapter targets the eight engines below. Coverage is recorded per engine and query so a missing key, upstream challenge or failed request is visible. A configured adapter does not establish that an engine was reached successfully.

## Supported adapters

| Search engine | Automatic retrieval route | Configuration |
| --- | --- | --- |
| Google | SerpAPI Google Search | SerpAPI key |
| Bing | SerpAPI Bing Search | SerpAPI key |
| Yahoo | SerpAPI Yahoo Search | SerpAPI key |
| DuckDuckGo | Public non-JavaScript HTML search; unofficial parser | No API key |
| Yandex | SerpAPI Yandex Search | SerpAPI key |
| Baidu | SerpAPI Baidu Search | SerpAPI key |
| Naver | SerpAPI Naver Web Search | SerpAPI key |
| Brave | Official Brave Web Search API | Brave Search key |

SerpAPI is the third-party retrieval provider for the six named engines in that table. It is separate from those engines' own developer APIs. The DuckDuckGo adapter has no documented API stability guarantee: the official help page describes HTML/Lite search interfaces, and this application parses HTML result links. A challenge, robots denial, network failure or changed page shape is an error for that query. The app does not solve challenges or silently switch engines.

The result limit is 1–20 entries per query, drawn from the **first result page**. An engine may return fewer entries. There is no exhaustive crawl of every indexed mention and no access to private, authenticated, deleted or unindexed posts. Manual search links use the actual selected engine and can help review coverage gaps.

## Request and result semantics

Each scheduled query/engine pair uses the selected adapter's real request. SerpAPI uses `q` for Google/Bing/Baidu, `p` for Yahoo, `text` for Yandex, and `query` plus `where=web` for Naver. Yandex's documented 400-character query limit is enforced with a visible error instead of silently truncating a query. Other adapters accept at most 1,000 query characters locally.

SerpAPI organic results supply URL/title/snippet; Naver web results come from its `web_results` section. Brave returns the corresponding information under `web.results`. Sponsored placements, related searches and knowledge panels are not converted into discovered posts. Existing tracking parameters such as `utm_*`, `fbclid` and `gclid` are removed for deduplication, while meaningful query parameters, repeated IDs and fragment routes are preserved.

The adapters distinguish:

- **Completed:** a recognized result collection was returned, including an explicit empty collection.
- **Unavailable:** the selected credentialed provider has no configured key.
- **Error:** a request, response format, challenge or engine-specific input limit prevented a completed search.

Missing result sections and malformed responses cannot become a successful zero-result scan. A page disappearing from search results also does not establish that the source post was removed. Review and removal status are separate from search discovery.

## Credentials and transport

Private provider settings contain `serpapi_key` and `brave_key`. Public configuration exposes only whether each key is configured. A registry can read current settings through a callable, taking one credential snapshot per request. Updating credentials therefore affects later requests without changing the credentials of an already running one.

The SerpAPI key travels to the fixed HTTPS API endpoint as its documented `api_key` query parameter. The Brave key travels only in `X-Subscription-Token` to the fixed HTTPS Brave endpoint. Credentialed requests disable redirects. The shared transport permits that header only when HTTPS and zero redirects are selected. Error messages and result text redact configured keys; the provider does not return raw API requests or authentication headers to the browser.

All HTTP retrieval uses the existing public-address checks, DNS pinning, TLS verification, response-size bounds and request pacing. The DuckDuckGo HTML request honors robots policy and restricts redirects to DuckDuckGo hosts. Search result URLs receive syntax and literal-address checks without fetching their content; any later server-side page retrieval must still use the protected fetcher.

## Verification in this release

The provider suite has **14 deterministic tests** for engine-specific parameters, HTML parsing, explicit empty responses, changed formats, challenges, missing credentials, dynamic key updates, result deduplication, query/URL bounds and secret redaction. The network suite has **7 tests**, including the two new checks that API tokens require HTTPS with redirects disabled and never follow a redirect.

A real application request for the non-person query `Python documentation` through the DuckDuckGo HTML adapter failed with `DNS resolution failed for html.duckduckgo.com`. The result was correctly recorded as **error**, not a completed scan with no matches. Live API retrieval was not tested because provider credentials were not supplied. Deterministic adapter tests establish parsing and request behavior, not current paid-account availability or live results.

## Primary documentation

- [SerpAPI Google Search](https://serpapi.com/search-api)
- [SerpAPI Bing Search](https://serpapi.com/bing-search-api)
- [SerpAPI Yahoo Search](https://serpapi.com/yahoo-search-api)
- [SerpAPI Yandex Search](https://serpapi.com/yandex-search-api)
- [SerpAPI Baidu Search](https://serpapi.com/baidu-search-api)
- [SerpAPI Naver Search](https://serpapi.com/naver-search-api)
- [Brave Web Search API](https://api-dashboard.search.brave.com/documentation/services/web-search)
- [DuckDuckGo non-JavaScript search](https://duckduckgo.com/duckduckgo-help-pages/features/non-javascript)

The coverage table and adapter parameters are based on those provider-maintained sources. Search interfaces can change; an unexpected response remains a visible failed query until its adapter is updated.

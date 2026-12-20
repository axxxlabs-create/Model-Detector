# Periodic model mention and removal monitoring

Image Detector 1.3.0 searches saved model identifiers on a schedule, records possible mentions and helps the owner review and track removal requests. The scheduler runs inside the same private app service as the collection manager. Results and decisions persist in the local SQLite catalog.

## Enable monitoring

1. Add or edit a model's primary name, possible aliases, phone numbers and social accounts. Multiple accounts on the same platform remain separate profile entries.
2. Open **Monitoring**, or the model card's monitoring action, and choose that model.
3. Review the query preview and selected engines. Configure provider credentials for the engines you want to use.
4. Choose an interval and save **Enable periodic monitoring**. The default is 24 hours; supported intervals are 1–720 hours. You can run a manual check without enabling the repeating schedule.
5. Review new findings, classify unwanted posts and prepare requests where appropriate.

Existing and newly created models start with monitoring disabled until their schedule is enabled. Enabling a model makes its first check due immediately. Later checks use the saved interval. The app must stay running to execute schedules; an overdue schedule is picked up after restart. On Termux, Android suspending or stopping the app also delays its background work. Dates shown in the browser use the browser's local timezone.

Pause cancels pending/in-flight scheduled work for that model and invalidates the current task token before it can save a late response. Manual **Run now** remains available while the repeating schedule is paused. One model has at most one active run, including manual double clicks. A single monitoring worker executes requests sequentially, separately from image collection and serialized recognition.

## Search plan

| Profile data | Default | Query behavior |
| --- | --- | --- |
| Primary model name | Included | Quoted name |
| Possible aliases | Included | One quoted search per unique alias |
| Phone numbers | Included | Quoted entered form and, where useful, a digits-only variant without an extension |
| Social usernames | Included | Quoted username/handle from each saved account; identical terms are deduplicated |
| Email addresses | Optional, off | One quoted search per enabled saved address |

Queries cover the open web rather than only the social platform holding an account. This can find a username reposted elsewhere. A query is a discovery lead; matching a common name or handle does not confirm that the result concerns the intended person.

The preview shows exact query text, identifier type, manual search links, unique query count and planned query/engine pairs. For example, seven unique queries across eight selected engines produce 56 planned pairs. Unconfigured engines record unavailable tasks rather than issuing network requests. A provider's plan or quota may count each actual request; the app does not estimate a monetary charge.

Each engine/query pair retrieves one result page, retaining up to the selected 1–20 results; the default is 10. Some engines return fewer. Up to 400 unique queries can be planned per model/run. This covers the application profile limits; choosing a lower cap can omit identifiers. Omitted queries are counted and make overall coverage partial even if every attempted request succeeds.

Selected queries, including enabled contact details, are sent to the selected providers. You can exclude identifier categories and engines before enabling a schedule. Internal face embeddings, photo files and authentication data are never part of these query plans.

## Search engines and credentials

| Engine | Automatic adapter | Required configuration |
| --- | --- | --- |
| Google | Third-party SerpAPI Google Search | SerpAPI key |
| Bing | Third-party SerpAPI Bing Search | SerpAPI key |
| Yahoo | Third-party SerpAPI Yahoo Search | SerpAPI key |
| DuckDuckGo | Public HTML search, unofficial parser | No key |
| Yandex | Third-party SerpAPI Yandex Search | SerpAPI key |
| Baidu | Third-party SerpAPI Baidu Search | SerpAPI key |
| Naver | Third-party SerpAPI Naver Web Search | SerpAPI key |
| Brave | Official Brave Search API | Brave Search key |

Provider settings show configured flags, never saved key values. Blank key input preserves the current key; use the explicit clear action to remove it. Saving provider settings does not enable model schedules. New requests use updated credentials, while an already started request keeps its own credential snapshot.

The app sends credentialed requests only to fixed HTTPS API endpoints and disables redirects. It redacts configured keys in errors and returned text. The full SQLite backup contains private provider settings, just as it contains the app password hash and reference vectors; JSON catalog export excludes settings.

DuckDuckGo's HTML route can change, rate-limit or challenge automated access. A challenge, robots denial, DNS failure, malformed result or missing response section is recorded as an error. The app never silently substitutes another engine. A configured flag describes credentials, not verified reachability. Manual search links remain available to investigate an engine independently.

See [search-engine-coverage.md](search-engine-coverage.md) for primary provider documentation, endpoint differences and actual live-test limitations. This release targets the eight listed engines. It does not claim to inspect every search engine, all indexed pages, private accounts or unindexed content.

## Run history and coverage

A run records the model generation, saved settings and identifier query snapshot used for that check. Later profile edits apply to subsequent runs. Its details show each engine, query, attempt count, result count and error. Summary views retain counts and coverage without repeatedly downloading all task bodies.

| Run state | Meaning |
| --- | --- |
| Queued / running | The persistent run still has work waiting or executing. |
| Completed | Every planned query/engine task completed and no identifiers were omitted. This can include recognized empty result sets. |
| Partial | Some tasks completed but another engine/query failed, was unavailable, or some identifiers were omitted by the cap. |
| Failed | No planned task completed successfully. Inspect coverage details. |
| Cancelled | Periodic work was paused or its model/profile was replaced. |

Transient provider failures retry at most three attempts with a persisted delay and bounded Retry-After. Completed tasks are retained through restart. Interrupted tasks return to pending and receive a new attempt token. Deleting a model removes its monitoring records; late responses cannot attach to a replacement model that reuses the old integer ID.

## Review findings

Every finding records the source URL, search title/snippet, engine/query provenance, first-seen and last-seen dates, and explanatory signals. Signals can indicate a model name, alias, phone, email or username found in result text/URL, plus owner-selected flag terms. A score prioritizes textual evidence; it is not a probability, face identification or a decision that a post violates policy.

URL normalization removes known tracking parameters while retaining post IDs, other query semantics and fragment routes. The same URL is stored once per model across engines, queries and later runs. Different models can have their own review records for the same URL. Search snippets are retained as observed evidence; the app does not fetch or execute each result page automatically.

| Review state | Owner action |
| --- | --- |
| New | Inspect the possible mention and check whether it concerns this model. |
| Reviewing | Keep it under investigation and record notes. |
| Irrelevant | Exclude it from the new queue while retaining the decision. |
| Approved for removal | Record why removal is being requested and approve drafting. |
| Submitted | Record that you submitted a request outside the app, including its ticket/reference if available. |
| Resolved | Record the outcome after review or confirmation. |

Bulk actions apply only to selected finding IDs and report skipped entries separately. Approving/removal-submitted states require a removal reason. Rescans update observed text, source engines and last seen without erasing notes or decisions.

If a resolved URL appears again after its resolution time, it receives a recurrence flag/count. The monitoring summary links to resolved findings needing another look. The owner status stays intact until you change it. A result missing from one later search does not prove that its original post disappeared, so the app never automatically marks a request resolved on that basis.

You can add a public HTTP(S) URL manually with a title and notes. It enters the same review workflow even when search credentials are unavailable. Local-network URLs and executable URL schemes are rejected.

## Prepare and track a removal request

After reviewing a finding, enter a specific reason and choose **Approved for removal**. **Prepare request** creates a local draft containing the URL, model name, your reason and a requester-contact placeholder. It does not copy every saved phone/email or certify copyright ownership, legal authority or illegality.

Copy and edit the draft, then use the publisher's reporting process or the appropriate search-engine form. Record **Submitted** and the request reference when you have actually submitted it. Later record the resolution after checking the response or source. Image Detector provides no automated send/takedown endpoint.

Source-site removal and search-result delisting are separate. Google explains that it can remove a result without removing the website's content; Microsoft gives the same distinction for Bing. Each service reviews requests under its own applicable policies. An unwanted mention alone does not establish a particular removal basis.

Official help links included in the draft view:

- [Google personal-content removal](https://support.google.com/websearch/answer/3143948)
- [Bing reporting and removal help](https://support.microsoft.com/en-us/bing/how-to-report-a-concern-or-contact-bing)
- [Removing content at its source](https://support.google.com/websearch/answer/13652412)

## HTTP API

All endpoints require the existing owner session; mutations also require `X-CSRF-Token`. The base model/photo APIs remain compatible.

| Endpoint | Behavior |
| --- | --- |
| `GET /api/monitoring` | Model profiles, configured engine catalog and summary counts. |
| `GET /api/models/ID/monitoring` | Saved/default profile plus query preview. |
| `PATCH /api/models/ID/monitoring` | Validate/update schedule, engines, identifier categories, flag terms and result/query limits. |
| `POST /api/models/ID/monitoring/run` | Queue/reuse an active run and return `{run}` with HTTP 202. |
| `GET /api/monitoring/runs?model_id=ID` | Recent compact run summaries; optional limit up to 100. |
| `GET /api/monitoring/runs/RUN` | Full run details, task outcomes, coverage and query snapshot. |
| `GET /api/monitoring/findings?model_id=ID&status=new&page=1&limit=48` | Paged findings; status=all for every state. |
| `GET /api/monitoring/findings/FINDING` | Detailed finding and provenance. |
| `POST /api/monitoring/findings/review` | `{ids,status,notes?,removal_reason?,request_reference?,model_id?}`; up to 100 IDs, optional model scope guard. |
| `POST /api/models/ID/monitoring/findings` | Add `{url,title?,notes?}` manually. |
| `GET /api/monitoring/findings/FINDING/draft` | Approval/reason-gated local draft and official help links; no send action. |
| `GET /api/monitoring/providers` | Configured flags and engine capabilities, excluding secret values. |
| `PATCH /api/monitoring/providers` | Set serpapi_key/brave_key, preserve blank inputs, or explicitly clear_serpapi/clear_brave. |

Example profile update:

```json
{
  "enabled": true,
  "interval_hours": 24,
  "engines": ["google", "bing", "yahoo", "duckduckgo", "brave", "yandex", "baidu", "naver"],
  "include_name": true,
  "include_aliases": true,
  "include_phones": true,
  "include_social": true,
  "include_emails": false,
  "flag_terms": [],
  "results_per_query": 10,
  "max_queries": 400
}
```

## Upgrade and verification

Schema 5 adds monitoring profiles, runs, tasks, findings and source occurrences. Opening schema 1–4 creates a consistent `before-schema-5-*.sqlite3` backup before migration. Existing model names, contacts, aliases, social accounts, photos, references, upload intents and collection decisions are preserved. Keep the same data directory when installing the new release.

`TEST-RESULTS.md` records the integrated verification and remaining boundaries. Live DuckDuckGo retrieval failed DNS in the build environment, and credentialed search APIs were not exercised without keys. Deterministic provider tests and actual local HTTP/service/CLI tests establish the implemented behavior; they are not evidence that an external engine was reached or a post removed.

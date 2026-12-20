# Image Detector 1.3.0 — verification report

Verification date: **2026-12-19**. This release adds scheduled searches for model identifiers, eight search-engine adapters, deduplicated findings, review/recurrence tracking and local removal-request drafts. Existing image collection, recognition, model profiles and upload workflows remain covered.

## Integrated result

**206 Python tests discovered: 205 passed, 1 optional browser test skipped; no failures.** Duration: **27.002 seconds**. Exit status: **0**. The run included actual OpenCV inference for the existing face/object workflows. Monitoring network responses were tested with deterministic provider boundaries; that is separate from live search-engine coverage.

All three Node UI-handler harnesses passed, along with JavaScript and shell syntax checks. Full outputs are included in `docs/verification-output.txt` and `docs/ui-verification-output.txt`.

## Environment

| Component | Version |
| --- | --- |
| Platform | Linux x86_64 build workspace |
| Python | 3.12.16 |
| SQLite | 3.55.0 |
| Pillow | 13.0.0 |
| psutil | 7.2.2 |
| NumPy | 2.3.5 |
| OpenCV headless | 5.1.0 |

Test photographs, neural weights, verification runtimes, temporary databases, credentials and reference embeddings are excluded from the source release.

## Monitoring acceptance evidence

| Behavior | Executed evidence | Result |
| --- | --- | --- |
| Daily periodic checks with manual controls | Fake-clock service tests validate due times, next-run persistence, active-run dedupe, pause and manual Run now | Passed |
| Monitoring actually starts with the CLI service | Real subprocess startup processes a due Google-only fixture with missing credentials and records failed/unavailable coverage without a network request | Passed |
| Name, aliases, phones and multiple social accounts generate queries | Service and authenticated HTTP query previews include each identifier, normalized phone variant and repeated-platform usernames; email defaults off and can be enabled | Passed |
| Query caps cannot imply complete coverage | Explicit omitted count, preview warning and partial run status | Passed |
| All eight adapters build distinct requests | Provider fixtures assert Google/Bing/Baidu q, Yahoo p, Yandex text, Naver query/where, Brave endpoint/header and DuckDuckGo HTML parsing | Passed |
| Missing credentials, challenges and malformed data are coverage gaps | Provider/service tests distinguish unavailable/error from recognized empty completed responses | Passed |
| Per-engine/task outcomes are visible | HTTP run details expose coverage, counts, errors and query provenance | Passed |
| Safe credential storage and response masking | HTTP settings tests cover preserve/clear, typed ASCII validation, configured flags, no keys in logs/settings/export; provider tests redact key-bearing responses/errors | Passed |
| API tokens cannot follow redirects | Network fixtures verify header only on HTTPS with max_redirects=0 and no forwarded credentialed redirect | Passed |
| Persistent retries and recovery | Service tests cover finite three-attempt retries, stored delays, token rotation, stop/restart and completed task preservation | Passed |
| Deleted/replaced models reject late results | Real SQLite replacement and stale-token fixtures assert no saved result on a replacement model | Passed |
| Same URL deduplicates while preserving decisions | Cross-query/engine/rescan fixtures and real HTTP integration retain one finding, provenance, notes and owner status | Passed |
| Recurring resolved findings are visible | Service retains resolved status with recurrence count; summary and UI expose a review entry point | Passed |
| Relevance signals do not fabricate phone matches | Individual-field phone matching rejects unrelated numbers separated by words or across fields | Passed |
| Selected-only review and model scope | Service/API/UI tests cover bulk selected IDs, optional model guard, validation, missing rows and skipped outcomes | Passed |
| Removal drafts are local and reviewed | Approval/reason gate, neutral URL/name/reason body, no invented ownership, no automatic contact copying, sent:false, official help links | Passed |
| Manual results work without API credentials | HTTP URL/title/notes input, duplicate preservation and local/executable URL rejection | Passed |
| Phone UI avoids oversized history responses | Compact SQL run summaries omit task/query bodies; run detail remains available separately | Passed |
| Existing catalogs upgrade intact | Historical schemas 1–4 are backed up and migrated; contacts, social accounts, references, upload intents and creation tokens preserved | Passed |

## Suite totals

| Suite | Passed |
| --- | ---: |
| HTTP application | 10 |
| Collection/enrollment HTTP integration | 11 |
| Face-label HTTP integration | 5 |
| Profile/upload HTTP integration | 14 |
| Monitoring HTTP integration | 5 |
| Automatic-tagging HTTP integration | 8 |
| CLI/lifecycle | 11 |
| Collection membership/ingestion | 10 |
| Crawler/provider/media | 17 |
| Reviewed enrollment queue | 17 |
| Schema migration | 5 |
| Monitoring search adapters | 14 |
| Monitoring service | 23 |
| Network boundaries | 7 |
| Recognition | 14 |
| Reference-upload service | 17 |
| Actual HTTP recognition workflows | 2 |
| Logical tagging | 15 |
| **Total passed** | **205** |

The single skipped test is the optional Chromium desktop/mobile workflow. Four real-inference tests ran successfully: the face/object recognition fixture, two existing HTTP recognition workflows, and the approved-reference photo upload workflow.

## UI and shell verification

Executed successfully:

```text
node --check imagedetector/static/app.js
node tests/test_ui.cjs
node tests/test_ui_model_uploads.cjs
node tests/test_ui_monitoring.cjs
bash -n install.sh image-detector.sh
```

The new UI harness exercises actual application handlers with controlled DOM/fetch boundaries: navigation, per-model schedules, query/request previews, credential forms, engine coverage/error display, CSRF, action dedupe, finding selection, review/skipped outcomes, removal drafts/copy/help links, manual URLs, safe rendering, recurrence notices and stale response protection. Earlier upload/contact/social/enrollment harnesses also pass.

These are not browser layout or touch-interaction tests.

## Search-provider live boundary

A direct application probe for the non-person query `Python documentation` through the DuckDuckGo HTML adapter returned:

```text
status: error
DNS resolution failed for html.duckduckgo.com
```

This was correctly reported as failed coverage rather than a successful search with zero matches. Live SerpAPI and Brave calls were not attempted because credentials were not supplied. No real model identifiers were searched during verification, and no removal request or message was sent.

The eight adapters are implemented from current primary provider documentation, linked in `docs/search-engine-coverage.md`. Deterministic response fixtures verify request/parse/error behavior; they do not establish account access, live availability, search recall or exhaustive coverage. Adapters retrieve the first result page with a configurable 1–20 retained-result limit, default 10.

## Existing real recognition

YuNet/SFace approved-reference upload and collected-face queue/bulk-review workflows still pass through authenticated HTTP and actual inference. YOLOX detects expected fixture classes and supports searchable object/category tags and model summaries. Official recognition assets pass pinned size and SHA-256 checks.

These are functional fixture checks, not a broad recognition-accuracy benchmark. OpenCV emits its CPU graph-target warning; inference and assertions complete successfully.

## Review and deployment limits

A separate read-only review checked scheduling, active-run uniqueness, token/generation validation, pause/stop/recovery, retry limits, incomplete coverage, masked settings and review preservation. No unresolved high/medium finding remained. Root then executed the combined final state after compact-summary, query-cap, email-default and phone-evidence changes.

| Boundary | Status |
| --- | --- |
| Live search engines | DuckDuckGo DNS failed in this environment; credentialed APIs unverified without keys. |
| Removal outcomes | No actual post was reviewed or request submitted. The application produces drafts and tracks owner-recorded outcomes. |
| Desktop/mobile browser rendering | Unverified; Chromium unavailable. |
| Physical Termux device | Unverified on a phone; native installation workflow remains included. |
| Fresh Ubuntu apt/pip installation | Unverified as a fresh OS install; app runs in Linux verification workspace. |
| Large-scale crawl/monitor accuracy | Not benchmarked; no exhaustive-index or private-content coverage claim. |
| GitHub publication | Not completed. Prior connector write returned 403 Resource not accessible by integration; no alternate transport bypassed it. |

## Reproduce

From the installed app directory:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Without optional assets/browser configuration, four real-inference tests and the browser test are skipped. To enable inference fixtures:

```bash
IMAGEDETECTOR_TEST_MODEL_DIR="/absolute/path/to/models" \
IMAGEDETECTOR_TEST_FIXTURES="/absolute/path/to/fixtures" \
.venv/bin/python -m unittest discover -s tests -v
```

The model directory must contain verified YuNet/SFace/YOLOX files; fixtures must contain `face.jpg` and `objects.png`. Tests do not download them. See `docs/recognition.md` for setup.

Optional UI developer checks require Node but do not add a production runtime dependency. Optional browser execution requires Python Playwright, a functioning Chromium and `IMAGEDETECTOR_BROWSER_TEST=1`; `IMAGEDETECTOR_CHROMIUM` can specify its path.

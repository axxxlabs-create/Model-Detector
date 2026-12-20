# Architecture and acceptance decisions

## Product

Image Detector is a private, single-owner application for collecting public web images, retaining provenance, recognizing visual content, organizing subjects, and searching a local catalog. The first release implements each feature requested in the project prompt. Termux and Ubuntu are deployment targets; the executable verification environment is Linux with Python 3.12.

## Components

| Module | Responsibility |
| --- | --- |
| `cli.py` | Password setup, process identity, directory lock, service lifecycle, health, diagnostics, backup |
| `server.py` | Bounded threaded HTTP service, authenticated API, safe static/media delivery, analysis scheduling |
| `auth.py` | scrypt password verification, expiring sessions, login rate limits |
| `config.py` | Typed validation and limits for job/API settings |
| `db.py` | SQLite WAL schema, per-operation connections, rotating logs, telemetry, consistent backup |
| `crawler.py` | Durable task discovery, claims, state transitions, retries, source-page parsing, recursion |
| `net.py` | DNS validation and pinning, TLS hostname checks, redirects, response bounds, robots, pacing |
| `providers.py` | DuckDuckGo image discovery, token acquisition, result parsing and persisted offset |
| `media.py` | Actual image decoding, filtering, normalization, hashing, bounded decoding, catalog insertion |
| `collections.py` | Model membership distinct from identity, collection filtering and duplicate membership |
| `face_labels.py` | Live model-derived face labels without persisting names into detection JSON |
| `enrollment.py` | Durable candidates, evidence validation, selected bulk reference enrollment and rejection |
| `reference_uploads.py` | Durable approved-photo intents, exact group-face selection, retry/recovery and atomic enrollment tokens |
| `monitoring.py` | Periodic model-identifier searches, durable task/run recovery, finding provenance, review and local removal drafts |
| `monitor_search.py` | Eight engine adapters, credential readiness, safe result URLs, request boundaries and honest coverage errors |
| `recognition.py` | Serialized YuNet/SFace/YOLOX inference, references, suggestions and failure states |
| `model_assets.py` | Official model download, pinned size/digest verification and configured paths |
| `ranking.py` | Explainable local relevance scoring |
| `tagging.py` | Deterministic object ontology, logical rules, tag provenance and confirmed-model collection summaries |
| `static/` | Responsive standalone web application; local styles, icons, scripts and charts |

The backend uses the standard library rather than a separately compiled web framework. Pillow is the required media dependency. psutil provides host measurements. NumPy and OpenCV provide recognition. All third-party Python dependencies are declared or installed through the native Termux package manager. The app does not require the `ddgs` package or a browser automation runtime to collect HTML image URLs.

## Persistence and recovery

SQLite uses WAL and foreign keys. Each operation opens its own connection; connections are never shared between worker threads. Mutations that select and claim work acquire an immediate transaction. Image byte/pixel hashes have unique indexes, and job image caps are checked in the insertion transaction. A `job_images` association retains membership when another job encounters an already cataloged URL.

Task states are pending, active, done, failed and skipped. Jobs are queued, running, paused, completed, cancelled or error. A process obtains the data-directory lock before starting workers. On startup, orphaned active tasks become pending and running jobs become queued. Completed tasks remain completed. Retries have finite attempts and saved next-eligible times.

File writes use temporary files followed by atomic replacement. A process interruption between file replacement and catalog commit can leave an unreferenced managed file; a retry writes the same content-addressed destination. It does not overwrite a different catalog image. Individual downloads restart after interruption; partial-byte HTTP resumption is outside this release.

## Concurrency and limits

The collector has eight worker threads shared across jobs, with a per-job worker cap. Image decoding is separately bounded to avoid eight simultaneous large decodes. Inference is serialized to avoid unsafe concurrent reuse of mutable OpenCV networks and excessive CPU-thread multiplication. Resource collection runs in its own lightweight sampler. The web server accepts at most 32 simultaneous request threads.

Defaults favor a phone-sized personal collection: three workers, 200 newly saved images, 100 source pages, depth one and 20 MiB per download. Images are limited to 40 megapixels before full decoding. API validation bounds all adjustable quantities. A near-duplicate comparison and local ranking scan can become costly on very large catalogs; no distributed search/indexing claim is made.

## Recognition and relevance

YuNet yields face boxes/landmarks. SFace embeds a face aligned with those landmarks. Only manually enrolled or bulk-confirmed subject references participate in matching; pending candidates never do. Suggestions do not automatically assign an identity. Explicit rejected/confirmed decisions persist; withdrawing subject consent clears biometric references, cached enrollment candidates and face-match rows. Embeddings remain private to local database operations and are omitted from JSON export/browser payloads.

YOLOX-S detects objects from its fixed COCO vocabulary. Input normalization, stride-grid decoding, box clipping, confidence filtering and class-wise suppression are implemented. A different ONNX model must have compatible semantics, not merely a readable extension.

Text ranking uses word overlap, field weights, feedback, modest resolution preference and near-duplicate penalties. This is intentionally inspectable: the UI reports ranking reasons. It is not a semantic CLIP search model and does not infer arbitrary properties absent from text or detector labels.

## Boundary protections

The server binds loopback by default, requires owner login for all catalog/media/API operations, validates Host and mutation origin, and uses CSRF tokens. Static application assets and the minimal health/session endpoints are public. Sessions expire in 12 hours and are cleared on process restart. A scrypt password hash is stored in the local database. The data directory and launch process use private filesystem permissions.

The crawler resolves each host once, rejects nonpublic results, pins the selected socket address, verifies TLS against the original hostname, and repeats checks on redirects. Domain policy is also reapplied on redirects. Collected HTML is parsed as data and never executed. The UI escapes source strings and validates external link schemes. Downloads are bounded and image contents are decoded before storage. No API executes user-supplied shell commands.

## Acceptance evidence

The release test report maps the implementation to queue recovery, concurrency, image caps, duplicate races, decoded MIME handling, filtering, retry, network boundary checks, HTTP authentication/CRUD, ranking, logical tagging, process identity, real recognition inference, and the optional responsive browser workflow. Browser execution, external-site access and physical-device checks unavailable in the environment remain labeled as unverified.

## Derived tags and additive schema migration

Schema 2 adds automatic-tag lists, evidence and timestamps to images/models. Version 1 catalogs receive a verified database backup before additive migration. Manual tags remain untouched. The automatic tagging service serializes retagging per catalog across worker/server instances. It consumes detector results and explicit model associations, never previously generated tags. Model summaries use distinct associated image IDs and fresh object/category counts, preventing duplicate associations and circular tag amplification.

Rule conditions form a finite declarative schema, not executable expressions. Nonempty groups are ANDed, with an OR inside any-object and model-tag groups. Preview performs no writes. Bulk rebuild uses a bounded background worker with visible progress; large association edits request a follow-up rebuild if one is already running. New imports and completed recognition refresh tags automatically. Image edits and face review refresh current and previous model associations so stale derived tags can disappear.

## Model collections and enrollment review

Schema 3 links jobs to models and persists image/model membership separately from the manual identity field. Saved and duplicate images enter that linked collection. Model renaming changes the collection label and future query defaults while stable IDs preserve membership. Old jobs remain unlinked; existing assigned/confirmed/reference photos are included in collection views.

Analyzer records candidates against previously enrolled same-model references using its actual computed embeddings. Durable queue entries retain a crop fingerprint, source pixel hash, model file signature and approved anchor. Bulk confirmation uses cached vectors only after validating those records in one immediate transaction. This makes bulk review responsive while preventing changed face indexes or stale references from enrolling a different face. Accepted candidates add per-face identity links and references; collection membership alone never adds identity tags.

Manual enrollment scans the collection, and newly associated duplicates schedule analysis. A rescan arriving while an image is finishing analysis coalesces into a follow-up pass, so first-reference and duplicate-membership events are not missed. The queue exposes individual confirmed/rejected/stale outcomes and retains rejection through restart.

## Profile metadata and approved-photo uploads

Schema 4 adds JSON lists for phone numbers, email addresses, possible aliases and social accounts. Validation is atomic with profile edits; social rows store a platform/username pair and permit repeated platforms. Names and face identity remain linked by the existing primary model ID. Optional model-creation tokens map to committed model records in a separate table, so retries after an ambiguous HTTP response recover the same record.

Model-scoped photo uploads pass a captured model creation timestamp into ingestion and recheck it during assignment and enrollment-intent creation. This rejects deleted/replaced targets even when SQLite reuses an integer model ID. Explicitly approved single-face photos can create a first reference; group photos need an exact crop selection. Reference intents contain a private attempt token and persistent state. The final reference write and intent completion share one immediate transaction after fresh inference, consent, crop and conflicting-identity checks. Replaced or revoked tokens cannot complete. Startup resets interrupted requests and marks their images queued for both direct and CLI startup paths.

New approved references schedule ordinary collection images for matching. Existing upload requests and already enrolled reference images are excluded from this automatic scan to avoid processing loops. Files not yet sent remain browser-local; persisted enrollment recovery starts only after successful ingestion and request creation.

## Scheduled mention monitoring

Schema 5 stores per-model schedules, immutable run query/settings snapshots, durable query/engine tasks, deduplicated findings and source occurrences. One monitoring worker executes bounded provider requests independently from crawler and recognition workers. A partial unique index prevents concurrent active runs for one model. Per-attempt tokens, model creation stamps and active-state checks reject late cancelled/replaced results. Recovery resets interrupted attempts; successful tasks remain completed. Periodic pause cancels scheduled work while explicit Run now remains available.

Provider configuration is read afresh for each request and never placed in run snapshots. The eight adapters have explicit modes and availability states; missing credentials or parser/network errors are coverage gaps, not zero-result successes. URL canonicalization removes tracking but retains identity-bearing query parameters and fragments. Findings retain owner decisions across scans; recurrence of a resolved URL creates a visible flag rather than changing its status. Summary endpoints aggregate task counts and coverage in SQL to avoid repeatedly sending full task histories to phone clients.

The review workflow uses textual matches and user-selected flag terms as evidence for inspection. It makes no automatic claim that a result is unwanted or unlawful. Removal drafts contain the reviewed URL/name/reason and placeholder requester details; the application has no message-sending or takedown-submission operation. Original-host removal and search-result delisting remain distinct actions recorded by the owner.

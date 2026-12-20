# Image Detector 1.3.0

A private image collection and organization app for **Termux on Android** and **Ubuntu/Debian**. Search DuckDuckGo, collect images from source pages, resume interrupted jobs, organize subjects, review face suggestions, detect objects, and search your local image library from one responsive web interface.

This is a separate application and data directory. It does not modify People Organizer, Model Manager, HeartLink, DownloadHub, or their databases.

## Start here

### Install from GitHub

These commands apply after the source has been published to the repository. If the
repository is still empty, use the complete release ZIP below.

In Termux, first install Git with `pkg install -y git`. On Ubuntu/Debian, use
`sudo apt-get install -y git`. Then clone this repository:

```bash
git clone https://github.com/axxxlabs-create/Model-Detector.git
cd Model-Detector
bash install.sh
bash image-detector.sh start
```

Open **http://127.0.0.1:8787** and sign in with the password set during installation.
The repository is named **Model-Detector**; the application and its commands use
**Image Detector**.

To update an existing clean checkout while keeping its external data directory:

```bash
cd "$HOME/Model-Detector"
bash image-detector.sh stop
git pull --ff-only
bash install.sh
bash image-detector.sh start
```

If `git pull --ff-only` reports local changes or diverged history, keep that work
and resolve it before reinstalling. The service data defaults to
`~/.local/share/image-detector/`, outside the checkout.

### Install from the release ZIP

Extract the release ZIP in your home directory. From the extracted `ImageDetector-1.3.0` directory:

```bash
bash install.sh
bash image-detector.sh start
```

Open **http://127.0.0.1:8787** and sign in with the owner password you set during installation. The default installer includes the recognition runtime and downloads the three model files, totaling **74,786,944 bytes (71.3 MiB)**, with pinned SHA-256 verification. Model weights and third-party Python runtimes are not embedded in the source ZIP.

If you only want to install the collector and dashboard initially:

```bash
bash install.sh --minimal
```

Add recognition later by running `bash install.sh --with-recognition` in the same release directory. Existing passwords, jobs, images and models remain in the data directory.

### Upgrade from an earlier release

Stop the running application from its existing directory before opening the new version. Adjust this path if your current release is installed elsewhere:

```bash
cd "$HOME/ImageDetector-1.2.0"
bash image-detector.sh stop
bash image-detector.sh backup
```

Then extract and install 1.3.0 using the platform commands below. Keep the same data directory (default `~/.local/share/image-detector`). The new release creates a `before-schema-5-*.sqlite3` backup on first opening a schema 1, 2, 3 or 4 catalog. Model weights and credentials remain in that directory. If you use a custom data directory, keep `IMAGEDETECTOR_DATA_DIR` set to that same path for installation and service commands. The CLI also accepts `--data-dir`; the installer uses the environment variable. See `bash install.sh --help` for installer options.

Version 1.3.0 advances the catalog to schema 5 and adds persistent monitoring profiles, runs, tasks, findings and result provenance. Existing contact/social metadata, photo uploads and creation-retry records are preserved. Older catalogs receive any missing earlier fields as well. Older releases refuse a schema 5 catalog; keep the pre-upgrade backup if you need to return to the old release.

### Termux

Store the application and its catalog in Termux's private home directory. Use Android shared storage to receive the ZIP, then extract it into `$HOME`:

```bash
pkg install -y unzip
cd "$HOME"
unzip "$HOME/storage/downloads/ImageDetector-1.3.0-Complete.zip"
cd "$HOME/ImageDetector-1.3.0"
bash install.sh
bash image-detector.sh start
```

If `~/storage/downloads` is unavailable, run `termux-setup-storage` once and grant the Android file permission. If the file is in another download directory, replace only the ZIP path.

The Termux installer uses native `python-pillow`, `python-numpy`, and `python-psutil` packages. It enables the official X11 repository and installs `opencv` plus `opencv-python` for recognition. The virtual environment uses system packages; it does not compile NumPy or OpenCV with pip and does not upgrade Termux's system pip. Package names were checked against the official Termux package repository; physical-device installation was not executed in the build environment. See [verification](TEST-RESULTS.md).

Android can stop background apps. `termux-wake-lock` can help during long collection sessions, and you can exempt Termux from battery restrictions if appropriate. Release the lock with `termux-wake-unlock` when finished. If Android terminates the process, restarting the app recovers unfinished queue tasks. Already cataloged images remain available.

### Ubuntu / Debian

Run the installer as your regular account. It uses `sudo` only for the system package prerequisites:

```bash
sudo apt-get update
sudo apt-get install -y unzip
cd "$HOME"
unzip "$HOME/Downloads/ImageDetector-1.3.0-Complete.zip"
cd "$HOME/ImageDetector-1.3.0"
bash install.sh
bash image-detector.sh start
```

The installer creates a local `.venv` and installs the declared requirements there. No Node.js, MariaDB, GPU, external web service account, or API key is required. Python 3.10 or newer is required.

## What is implemented

| Area | Implemented behavior |
| --- | --- |
| DuckDuckGo image search | Query entry, SafeSearch choice, result pagination with saved offsets, visible upstream failures and retries |
| Recursive source collection | Search-result source pages, HTML images, lazy image attributes, `srcset`, social preview images, linked pages, relative URL resolution, configurable depth |
| Resume and job controls | Durable SQLite queue; restart recovery; pause, resume, cancel, clone, edit, delete and retry failed tasks |
| Concurrency | Eight shared worker threads; each job chooses 1–8 workers; hostname pacing and finite retries; bounded image decoding |
| Filters | Minimum dimensions, decoded formats, maximum download size, include/exclude text, allowed/blocked domains, depth, page/task/image caps |
| Deduplication | SHA-256 original-byte hash, normalized-pixel hash, perceptual dHash similarity; possible visual duplicates retained for review |
| Face analysis | YuNet face boxes and landmarks; SFace comparison with enrolled subject references; confirmed/rejected review decisions; face labels use current model names |
| Model collections | Model name supplies the collection label and default DuckDuckGo query; collected/uploaded images retain membership across deduplication and job deletion |
| Face enrollment queue | Matching collection faces enter a persistent review queue; face boxes, reference provenance, bulk confirmation/rejection, stale checks and pending counts |
| Object analysis | YOLOX-S ONNX inference, 80 COCO labels, confidence filtering and bounding boxes |
| Logical auto tagging | Object/category tags, confirmed-model and inherited profile tags, configurable AND/OR rules, previews, evidence, bulk rebuilding and model collection summaries |
| Relevance search | Local title/tag/object/model/source matches, explicit positive/negative feedback, size and near-duplicate adjustments; reasons shown with results |
| Model manager | Name, notes, tags, multiple phone numbers/emails, possible aliases, and multiple social accounts per platform |
| Model photo upload | Multi-file Add/Edit model uploader; explicit assignment, single-face reference enrollment, group-face selection, per-file retry and persistent processing state |
| Reputation monitoring | Scheduled model name/alias/phone/handle searches across eight adapters; per-engine coverage, deduplicated review queue, recurrence alerts and removal-request drafts/tracking |
| Resources | Live CPU, memory and disk chart, process memory, host network rates, stored sample history |
| Logs | Searchable/filterable live log view, job-specific errors, rotating log files, durable log records |
| Private operation | Password login, expiring sessions, CSRF checks, origin/Host validation, authenticated media, loopback binding by default |
| Data tools | Catalog JSON export, SQLite online backup, installation diagnostics and command-line lifecycle tools |

## Using the web interface

### 1. Create a collection

Choose **New collection**. Enter a DuckDuckGo query, source URLs, or both. Start with the defaults:

| Setting | Default | Purpose |
| --- | --- | --- |
| Workers | 3 | Concurrent collection tasks for that job |
| Maximum images | 200 | Newly saved unique images; duplicate encounters have their own counter |
| Maximum source pages | 100 | Limits page traversal |
| Maximum depth | 1 | Source pages are depth 0; linked pages are depth 1 |
| Maximum tasks | 3,000 | Upper bound for the durable frontier |
| Minimum dimensions | 200 × 200 | Excludes very small images |
| Maximum download | 20 MiB | Bounds a single image response |
| Per-host delay | 2 seconds | Spaces requests to the same origin |
| Near-duplicate distance | 4 | Candidate dHash Hamming distance; 0 disables near-duplicate annotation |
| SafeSearch | Moderate | Passed to the web search adapter |

The crawler extracts image URLs from HTML; it does not execute page JavaScript. Source image CDNs may have different hostnames. The same-domain page setting constrains linked-page traversal, while allowed/blocked domain filters apply to downloads and redirects. If you set an allowlist, include image CDN hosts that you want to collect from.

Include terms match any configured term. Exclude terms reject matching candidates. These filters inspect available titles, alt text and URLs; they do not inspect the meaning of the image pixels before download. Use object/model filters in the local library after analysis.

Search discovery uses DuckDuckGo's web image endpoint through an unofficial adapter. It can stop working when the site changes or challenges automated access. HTTP rate limits and network errors are reported; the app does not turn a challenge into a successful empty search. It uses finite retries with backoff and respects `Retry-After` up to the configured bound. Source-page and image downloads honor robots rules. No login bypass, CAPTCHA solver, or proxy rotation is included.

### 2. Control and resume jobs

Pause lets an active request finish and stops new task claims. Resume continues the saved frontier. Cancellation prevents new image saves; an already active request can take a short time to wind down. Delete a paused, completed, cancelled or failed job after active requests have finished. Deleting a job removes its queue and job records but preserves collected images.

The failed-task view shows the URL, attempts and error. **Retry failed** resets only failed tasks; successful downloads remain cataloged. To change a query or seed URLs, create a new job; clone copies the existing collection settings. To change limits, pause, wait for active tasks, then edit.

Resume works at the task level. If a download was interrupted before validation and catalog insertion, that individual file is downloaded again. The app does not advertise byte-range resumption of partial HTTP files. Atomic writes and unique hashes protect the saved catalog from duplicate races.

### 3. Search and review images

**Image library** searches images already collected or imported. Use **New collection** for a fresh DuckDuckGo search. Local results can be filtered by collection job, model collection, detected object, dimensions, detected faces and near duplicates, then sorted by relevance, date or size.

Relevance is an explainable ranking score, not an AI probability. Word matches in model names, object labels, manual and automatic tags, titles and source hostnames receive different weights. Positive/negative feedback adjusts ordering. Resolution adds a small preference; possible near duplicates receive a penalty. The score is not a CLIP embedding or a general natural-language visual understanding model. Editing titles/tags, assigning the right model and running recognition improves the information available to search. Generated category tags also let a query such as `animal` find images tagged from detected dogs, cats and other supported animals.

Open an image to see its metadata, source, bounding boxes, tags, face suggestions and analysis state. Use positive/negative feedback to move more useful results up or down. Import your own image files with **Import images**; the uploader handles them one at a time and reports individual outcomes.

Images are decoded to verify their actual format. Their first frame is oriented and saved as JPEG at quality 95 with 4:4:4 chroma, or PNG when transparency is present. EXIF and other source metadata are stripped. This normalizes misleading extensions and produces safe, consistent previews. It also means the stored image is a processed copy: original file bytes and animations are not retained. Source URLs and the original SHA-256 remain in the catalog.

### 4. Manage subjects and face references

Create a subject under **Model manager**. The word “model” here means a person or subject record; the Recognition page controls neural-network model files.

The Add/Edit model form includes **phone numbers**, **email addresses**, **possible aliases**, and **social accounts**. Enter contact values one per line. Social accounts use repeatable platform/username rows: choose a suggested platform or type a custom one, enter the username, and add another row for each account. Multiple accounts on the same platform remain separate. Edit or remove rows and save to update the profile. These fields appear on the model card and in authenticated catalog exports. The primary model name continues to supply the collection name, default DuckDuckGo query and confirmed face names.

The same form accepts up to **50 photos per batch**, each up to **50 MiB**. **Assign uploaded photos to this model** and **Enroll detected faces as approved references** are selected by default. With enrollment enabled, record consent before saving. Creating the model saves it once, then uploads files sequentially with individual status and retry controls. If a create response is lost, the form reuses a persistent creation token to recover that model instead of creating a second record.

A reference photo with exactly one freshly detected face is enrolled directly for that model, including its first reference. A group photo waits for you to select the correct outlined face. Photos with no detected face or an unavailable engine stay in the collection with a reason and a processing retry action. Reopen **Upload photos** on the model card to view saved outcomes, select faces or retry. Existing references and conflicting model assignments are preserved. See [docs/model-profiles.md](docs/model-profiles.md) for detailed behavior, limits and API examples.

Faces use the name of their associated model. An enrolled or confirmed face displays the exact model name; a queued/suggested match displays the name with its review status. Names appear in the image boxes, face selector, enrollment queue and reference views. Face numbers remain secondary locators for group photographs. Renaming a model updates the names on the next refresh without re-enrollment. A face with no face-level association is shown as **Unknown face**; collecting a photo does not name every person in it.

The model's name is its collection label. Choose **Collect images** on its card to open a DuckDuckGo job with both the collection job name and search query prefilled. Edit either field for a specific search such as `Example Model portrait`. The job retains its model link and files join that model's collection. Renaming a model updates the collection display name and future defaults; existing job names and queries remain as recorded.

Record permission for enrollment, import a suitable reference photo, open it, and choose the correct detected face to enroll. The first reference automatically schedules a scan of existing collection images. New collected/imported images are matched during analysis. A face meeting the threshold against an enrolled reference for that same model automatically enters **Face enrollment**.

Open **Review faces** on the model card. Each candidate shows the outlined face, cosine similarity, and the supporting reference. Select individual entries or **Select visible pending faces**, then **Confirm & enroll selected** or **Reject selected**. The page shows 48 entries at a time; the API accepts up to 100 selected entries per request. Approval adds only the selected face as a reference and confirms its model association. It does not replace the identity of the entire group photo.

Collection membership alone does not assert identity or generate a model identity tag. Pending candidates do not become references. Duplicate images can belong to multiple collections without being saved twice. **Scan collection** checks older images again when needed; each analysis request is serialized and overlapping requests coalesce into one follow-up run.

Rejected candidates stay rejected through restart and reanalysis. Confirmation rechecks consent, collection membership, face geometry, image identity, recognition model files, the supporting reference, competing enrolled identities and the current threshold. Stale entries are skipped with a reason. Rejecting a previously confirmed face match removes that face's corresponding reference so it cannot continue guiding recognition. You can also assign an image manually without face matching.

See [docs/collections-enrollment.md](docs/collections-enrollment.md) for the complete workflow and API.

Face similarity is sensitive to lighting, pose, occlusion, image quality and the threshold. The default matching threshold is 0.50; it is a similarity cutoff, not a percentage identity confidence. Raise it for fewer suggestions; lower it cautiously when reviewing missed candidates. The fixed 320×320 YuNet input can miss small faces in large group photos.

Removing consent clears that subject's enrolled embeddings, cached enrollment candidates and face-match records. Deleting the subject clears references and assignments through foreign-key rules while keeping the actual image files. Embeddings are stored locally in the catalog and are excluded from browser responses and JSON catalog exports. A full SQLite database backup contains the reference data and password hash, so keep backups with the same privacy as the data directory.

Full recognition details and model sources are in [docs/recognition.md](docs/recognition.md).

### 5. Recognition status and retry

The **Recognition** page displays the actual runtime/model availability, saved model paths and thresholds. It can retry images in pending, partial, unavailable or error states after you install or correct models. Individual image analysis can be rerun from its detail dialog.

- `done`: both detection engines completed.
- `partial`: a requested engine or matching step was unavailable or failed while another completed.
- `unavailable`: the necessary engines could not run.
- `error`: decoding or inference failed.
- `queued` / `pending`: waiting for analysis.
- `skipped`: the collection had analysis disabled.

The system preserves prior stored detections when an engine becomes unavailable and displays the state and error. An unavailable engine is not evidence of “no faces” or “no objects.” Manual reference enrollment automatically schedules the model collection for analysis. After bulk approval, use **Scan collection** to compare older images against the expanded reference set. New images use the currently enrolled references automatically.

### 6. Logical automatic tagging

The **Auto tags** page controls deterministic tagging for images and models. Manual tags and generated tags are stored separately. Each generated tag has evidence explaining the detection, model association or rule that produced it.

| Evidence | Example generated tags |
| --- | --- |
| Dog detected above the tagging confidence threshold | `object:dog`, `category:animal` |
| Car detected | `object:car`, `category:vehicle` |
| Qualifying detected face boxes | `content:face`; multiple qualifying faces also add `content:multiple-faces` |
| Image explicitly assigned to a subject or its face match confirmed | `model:alice` |
| That subject has the manual profile tag `outdoors` | `profile:outdoors` when inheritance is enabled |
| Person and bicycle both detected | `context:person-with-bicycle` from the built-in logical rule |
| Dining table and a supported food label both detected | `context:table-with-food` from the built-in logical rule |
| Dog appears often enough across a model's confirmed images | `collection:object:dog` and `collection:category:animal` on the model record |

Model collection tags describe the contents of associated images. They do not describe personal traits or assert ownership of objects. Suggested or rejected face matches do not contribute model associations. Multiple associations to the same image count once. Generated model collection tags are never inherited back into images, preventing circular evidence.

Defaults are a **0.50 tagging confidence threshold**, at least **two distinct images**, and at least **30% of a model's associated images** for collection tags. Detection and tagging thresholds are separate: an object can be visible in the recognition result but be below the threshold for generating a tag.

The rule editor supports these conditions:

- **All objects:** every listed object must be present above the threshold.
- **Any objects:** at least one listed object must be present.
- **Minimum faces:** at least this many qualifying faces must be detected.
- **Model tags:** at least one listed manual tag must belong to an assigned or confirmed subject.

Nonempty condition groups are combined with AND. Rules emit one or more tags and can be enabled, disabled, edited or removed. For example, require all objects `person, bicycle` and any manual model tag `outdoors, cycling`, then emit `collection:outdoor-bicycle-photo`. This is a metadata rule chosen by you; it does not assert that the person is actually riding the bicycle.

Preview a draft against an existing image ID to inspect its proposed tags and reasons without changing the image or saved settings. Save the configuration, then **Rebuild automatic tags** to apply it throughout the catalog. The page shows real background progress and errors. An interrupted rebuild can be safely started again. Disabling tagging and rebuilding clears generated tags and evidence while retaining every manual tag.

New imports, finished recognition, image assignments, model name/tag changes and face-match decisions trigger retagging. Renaming/removing models and clearing assignments removes stale inherited tags. A large model change schedules a background rebuild. An individual image also has a **Retag** action. Existing images need a rebuild after global rules or thresholds change.

Schema version 5 retains the automatic-tag fields, collections, reviewed enrollment queue, contact/social fields and upload requests, and adds periodic monitoring records. Schema 1, 2, 3 and 4 catalogs receive a consistent pre-migration backup before the additive upgrade. Images, assignments, references, jobs and manual tags are preserved. Older unlinked collection jobs remain unlinked; the app does not guess their intended model from the name.

See [docs/tagging.md](docs/tagging.md) for rule examples and precise semantics.

### 7. Resources and live logs

The resource chart and live log viewer refresh every three seconds while the relevant page is open. CPU, memory, disk and network rates describe the host environment; process memory is specific to Image Detector. Android may deny access to some `/proc` metrics; unavailable measurements appear as a dash rather than a fabricated zero.

The database retains 1,200 resource samples and 20,000 recent log rows. Log files rotate at 5 MiB, with four backup files. Pause scrolling or filter by severity/job to investigate a failure. Collection logs also include saved images and filtered files, so the viewer can show progress as well as errors.

### 8. Monitor mentions and prepare removal requests

Open **Monitoring**, select a model and review its search plan. The default cadence is **every 24 hours**, adjustable from 1 to 720 hours. Primary name, aliases, phone numbers and social usernames are included by default; email search is an optional checkbox. Enable the schedule for that model, or choose **Run now** for a manual check. The service must stay running; overdue checks resume after restart. A model has at most one active run.

Eight adapters are included: **Google, Bing, Yahoo, DuckDuckGo, Brave, Yandex, Baidu and Naver**. DuckDuckGo uses its public HTML search without a key. Google/Bing/Yahoo/Yandex/Baidu/Naver use a configured **SerpAPI** key; Brave uses its own **Brave Search API** key. Enter keys under Monitoring provider settings. Credentials are never returned by the API. Configured means a provider can be attempted; actual per-engine success appears in each run. Missing keys, challenges, upstream errors and query caps remain visible as coverage gaps.

Each unique identifier is searched as a quoted term, with a normalized phone-number variant where useful. The preview lists queries and planned engine requests so you can judge provider usage. The default result cap is 10 per query (adjustable 1–20) from the first result page, with up to 400 unique queries per run. This checks selected search results; it cannot cover private or unindexed posts or every result page. Queries are sent to the selected search providers.

Results become **possible mentions** in a review queue. Each item retains URL/title/snippet, matched identifiers, sources and first/last-seen dates. The same URL is deduplicated per model across queries, engines and later scans. Owner flag terms add review signals. Review decisions and notes persist; a previously resolved result found again receives a recurrence alert. You can also open manual engine-search links and add a URL you found yourself.

For a post you want reviewed for removal, record your reason and mark it **Approved for removal**. **Prepare request** creates a local editable/copyable draft and links to official reporting help. The app sends no removal request. After you submit through the relevant publisher or search engine, record **Submitted**, a request/reference number, and later **Resolved**. Source-site deletion and search-result delisting are separate actions; absence from a later search is not proof of source removal.

See [docs/monitoring.md](docs/monitoring.md) for configuration, state semantics, examples and API routes, and [docs/search-engine-coverage.md](docs/search-engine-coverage.md) for current provider documentation and verified/unverified boundaries.

## Commands

```bash
bash image-detector.sh setup       # Set/reset password while stopped
bash image-detector.sh start
bash image-detector.sh status
bash image-detector.sh health
bash image-detector.sh doctor
bash image-detector.sh logs --lines 100
bash image-detector.sh stop
bash image-detector.sh restart
bash image-detector.sh backup
```

Run in the foreground to see startup output:

```bash
bash image-detector.sh serve
```

Choose another port if 8787 is occupied:

```bash
bash image-detector.sh start --port 8788
```

The launcher only signals a verified Image Detector process for its data directory. It does not use `pkill`, kill whoever owns a port, or silently move a running app. A directory lock prevents multiple workers from operating the same catalog.

For another data directory, use the same environment variable for installation, model installation and all service commands:

```bash
export IMAGEDETECTOR_DATA_DIR="$HOME/ImageDetectorData"
bash install.sh
bash image-detector.sh start
```

The `--data-dir` option is also available on CLI service commands and model installation commands. Do not point Image Detector at an existing unrelated application's database.

### Model commands

Use the installed virtual-environment Python:

```bash
.venv/bin/python -m imagedetector.model_assets install
.venv/bin/python -m imagedetector.model_assets check
```

Install only selected models:

```bash
.venv/bin/python -m imagedetector.model_assets install --models yunet sface
.venv/bin/python -m imagedetector.model_assets install --models yolox
```

You can select existing compatible ONNX files on the Recognition page. The object adapter expects the documented YOLOX-S export; arbitrary ONNX object models are not interchangeable. HEIF decoding requires a compatible Pillow HEIF plugin if your native runtime does not support it. `doctor` reports registered codecs.

## Data and backups

Default data location:

```text
~/.local/share/image-detector/
  catalog.sqlite3
  media/
  thumbs/
  models/
  logs/
  backups/
  service.lock
  instance.json
```

The SQLite online backup command creates a consistent catalog copy while the app is running. It does not copy image files. For a complete portable backup, stop the app and archive the whole data directory:

```bash
bash image-detector.sh stop
tar -C "$HOME/.local/share" -czf "$HOME/image-detector-data-backup.tar.gz" image-detector
bash image-detector.sh start
```

For a custom data location, adapt both archive paths. JSON catalog export is useful for metadata exchange; it is not a full application backup. A release ZIP contains application source, documentation, install scripts and tests, never your owner password or image collection.

## Network and deployment

Default binding is `127.0.0.1`. For private LAN use:

```bash
bash image-detector.sh stop
bash image-detector.sh start --host 0.0.0.0 --port 8787
```

Open the host's private LAN IP and port from your other device. If using a hostname, explicitly add `--allowed-host your-hostname`. HTTP is unencrypted; use a trusted LAN or an HTTPS reverse proxy with a matching Host header. The included server is a bounded private utility, not an internet-scale multi-user service. It does not include account registration, public sharing or TLS certificate management.

Outbound collection accepts public HTTP(S) URLs on ports 80/443. It validates and pins public DNS addresses and revalidates redirects, preventing jobs from contacting loopback/private/reserved network endpoints. It ignores proxy environment variables for collection. This is intentional; a network that only permits proxy-based outbound traffic will need a compatible direct connection before collection works. Model downloads use the standard Python HTTPS client and can follow the environment's normal proxy configuration.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Port already in use | Check `status`, stop the existing instance or choose `--port 8788` |
| Wrong password | Stop the app, run `setup`, then start again |
| DuckDuckGo challenge or token error | Inspect the job error; pause and retry later. Source URL jobs/imports remain available |
| DNS or network error | Check network access to the reported host; use failed-task retry after connectivity returns |
| robots.txt denies collection | That source is skipped and logged; choose a source that permits collection |
| HTML or JSON saved behind an image URL | The file is rejected as an image and the task exposes the error |
| OpenCV unavailable | Run the full installer; on Termux use native OpenCV packages and inspect `doctor` output |
| Missing Qt/DBus shared library in Termux | Update native package dependencies and inspect `python -c 'import cv2'`; avoid mixing pip wheels with native Termux libraries |
| Recognition unavailable after installation | Restart the app, check model paths, then retry analysis |
| Too many small/irrelevant images | Tighten dimension, text, domain and depth filters; use object filters after analysis |
| Very large collections slow local search | Text ranking and near-duplicate comparison scan catalog candidates; this release targets personal collections rather than distributed indexing |

## Verification and development

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The default suite is offline. It exercises the real SQLite queue, image decoding, HTTP authentication and controls, ranking, model logic, and safe network boundaries. Optional browser and real-inference tests are documented in `TEST-RESULTS.md` and `docs/recognition.md`. Test fixture downloads are not part of normal test execution.

Project structure and acceptance decisions: [docs/architecture.md](docs/architecture.md). API contracts: [CONTRACT.md](CONTRACT.md). Third-party model sources and licenses: [THIRD-PARTY.md](THIRD-PARTY.md).

Live DuckDuckGo end-to-end success and execution on a physical Termux device have not been verified in this build environment. The test report distinguishes those limits from the executed Linux, API, queue and recognition checks.

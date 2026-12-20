# Changelog

## 1.3.0 — 2026-12-19

- Added per-model reputation-monitoring schedules with a daily default, editable cadence, pause/run-now controls, persistent retries and restart recovery.
- Search plans use model names, aliases, phone numbers and social usernames; email search is optional. Plans expose query/engine request counts and any cap omissions.
- Added eight explicit adapters: Google, Bing, Yahoo, Yandex, Baidu and Naver through SerpAPI; Brave through its official API; DuckDuckGo through an unofficial API-less HTML parser. Missing credentials, challenges and changed response formats remain visible coverage gaps.
- Added a deduplicated finding queue with source/query provenance, first/last seen, relevance signals, owner notes and bulk review. Resolved findings retain their decision and receive a recurrence flag when found again.
- Added manual-search links, manually entered findings, local removal-request drafts, official reporting help and submission/resolution tracking. No external takedown or message is sent automatically.
- Added masked provider configuration and credentialed HTTPS requests with redirects disabled. Search keys are excluded from public configuration, logs and catalog JSON export.
- Added schema 5 with preserved v1/v2/v3/v4 catalog migration and pre-upgrade backup, plus service/API/provider/network/CLI/UI verification.

## 1.2.0 — 2026-12-19

- Added multiple phone numbers, email addresses and possible aliases to Add/Edit model forms, model cards, authenticated APIs and catalog export.
- Added repeatable social-account rows with platform and username, custom platforms, multiple accounts on the same platform, and add/edit/remove controls.
- Added model-photo uploads directly to Add/Edit model, with previews, explicit assignment/enrollment choices, per-file progress, retries and saved processing outcomes.
- Fresh single-face uploads can establish the first approved reference. Group photos require an exact face selection; missing engines, no-face results, conflicting identities and changed detections remain visible and retryable.
- Persisted enrollment requests survive restart. Attempt tokens and transactional checks prevent revoked or replaced requests from enrolling after inference; model-generation checks prevent an in-flight upload from moving to a deleted model's replacement.
- Added durable model-creation tokens so an ambiguous network response can be retried without creating a duplicate model.
- Added schema 4 with pre-migration backups and preservation checks for schema 1/2/3 catalogs. Existing models receive empty new metadata lists.
- Extended real HTTP, recognition, migration and UI-handler verification; included a real OpenCV upload-to-reference workflow.

## 1.1.1 — 2026-12-19

- Face display names now resolve dynamically from their model IDs across image details, gallery API, catalog metadata export, references and enrollment queue.
- Confirmed/enrolled faces use the exact model name; pending/suggested faces retain a status qualifier. Unknown and conflicting faces remain explicit. Group-photo faces keep their independent model associations and detection indices.
- Renaming or deleting a model updates labels on refresh without rewriting detection data or re-enrolling faces. Unicode/spaces are preserved and names are escaped in the web UI.
- Added face-label API regression cases and expanded the JavaScript handler checks. No database schema change from 1.1.0.

## 1.1.0 — 2026-12-19

- Model names now label collections and supply the default collection job name and DuckDuckGo query. Model-specific collect, import and scan actions retain model IDs independently of display names.
- Added durable model membership for saved and duplicate images. Job deletion preserves membership; collection membership does not claim identity.
- Added a persistent face enrollment review queue with actual candidate face boxes, supporting references, similarity, filters, pending counts and selected-only bulk confirmation/rejection.
- Confirmation revalidates geometry, source image, consent, collection, recognition configuration, approved anchor and threshold; pending faces never become references. Group-photo face approval preserves primary manual assignment.
- Reanalysis deduplicates candidates and preserves rejections. Conflicting enrolled identities are excluded; stale candidates report reasons. Rejecting a previously approved identity also removes its corresponding reference.
- Manual enrollment scans existing model collection images. New-membership/first-reference requests during finishing analysis receive one coalesced follow-up run.
- Added schema 3 with automatic backup and preservation of schema 1/2 catalogs, plus migration, API, queue, concurrency, collection and UI-handler regression tests.
- Verified the new flow through real YuNet/SFace inference and HTTP bulk confirmation. Browser rendering, physical Termux installation and live DuckDuckGo remain unverified in this build environment.

## 1.0.0 — 2026-12-19

Initial standalone release: DuckDuckGo image discovery; recursive source pages; durable bounded worker queue; resumable jobs; byte/pixel deduplication and visual duplicate hints; actual image validation; local relevance search; model management; YuNet/SFace/YOLOX recognition; logical automatic tagging with object categories, confirmed-model inheritance, rule editor, evidence, preview, background rebuild and model collection summaries; resource charts; live logs; owner authentication; Termux/Ubuntu installers; process-aware lifecycle commands; catalog export and backup; executed integration tests.

The release is separate from existing People Organizer and Model Manager applications. No migration of their catalogs is attempted.

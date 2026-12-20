# Model profiles, social accounts and reference photo uploads

Image Detector 1.2.0 brings profile metadata and approved reference uploads into the Add/Edit model form. A model keeps one primary name, several optional contact/alias values, and any number of social-account rows within the documented limits.

## Contact details and aliases

Open **Model manager → Add model**, or use the edit button on an existing card. Enter the primary name, optional notes/tags, and the contact fields you want to keep. Contact values can be entered one per line; email addresses and aliases also accept comma-separated values in the interface. Phone formatting, country codes and extensions are preserved.

| Field | Saved representation | Limit and validation |
| --- | --- | --- |
| Phone numbers | List of strings | 50 values, 100 characters each; at least three digits; surrounding spaces trimmed |
| Email addresses | List of strings | 50 values, 254 characters each; basic address syntax; duplicates compared without case |
| Possible aliases | List of strings | 50 values, 200 characters each; Unicode supported; duplicates compared without case |
| Social accounts | List of platform/username objects | 100 rows; platform up to 80 characters, username up to 200 |

Control characters and invalid field types are rejected before any part of a profile update is saved. Empty lists clear the respective field. Omitting a field from a PATCH leaves the stored value unchanged. Old catalogs and old clients receive empty lists for newly introduced fields.

Possible aliases are profile notes about other names. The primary model name remains the collection label, default DuckDuckGo query and confirmed face label. Aliases and contacts do not create face associations or change recognition thresholds. The app validates the shape of entered contact details; it does not verify control of a phone number or mailbox.

## Social account management

Each account row contains two fields: **Platform** and **Username**. Use a suggested platform or enter a custom name. Usernames retain punctuation and spelling, including an initial `@` or a federated handle such as `@person@example.social`.

For example, one model can have:

| Platform | Username |
| --- | --- |
| Instagram | @example.main |
| Instagram | @example.work |
| TikTok | @example.video |
| Mastodon | @example@example.social |

Use the add-account button to create more rows. Edit either field to correct an account. Remove a row and save to delete its association with the model. Multiple different usernames on the same platform are retained. Repeated identical platform/username pairs collapse to one row; platform names are compared without case, while username spelling is retained.

Accounts are local profile metadata, stored as platform and username. They appear on the model card and in catalog export. No social password, session cookie or access token is required by these fields.

## Upload preassigned and approved reference photos

The Add/Edit form also includes a multi-file photo picker. Each batch accepts up to 50 files, with a 50 MiB transfer limit per file. Actual decoded image validation still applies, including the existing 40-megapixel limit. Supported decoding depends on the installed Pillow build; unavailable codecs produce a visible per-file error.

Two choices control what saving does:

| Choice | Effect |
| --- | --- |
| Assign uploaded photos to this model | Sets the photo's primary model association if unassigned or already assigned to this model. An assignment to a different model is retained and reported. |
| Enroll detected faces as approved references | Records a durable request to detect and enroll the correct face. The model's consent setting must be enabled. |

Every successfully saved or deduplicated photo joins the selected model's collection. Turning assignment off leaves the whole-photo identity field unchanged. Turning enrollment off uploads and analyzes the photo without creating a reference-upload request.

Save the form to create/update the model and transfer the selected files sequentially. Each file has its own result and retry control. A file failure does not discard the saved model or successful uploads. The form retains the model ID for retry. A persistent creation token also handles the case where model creation commits but the browser loses its response: the same form recovers that model, then applies any edits made before retrying.

Photos are normalized and deduplicated by the existing ingestion pipeline. Re-uploading an identical image returns the existing image record. It can join another model collection, but an existing conflicting whole-photo assignment is preserved. A face already approved as a reference for another model is not automatically enrolled again under a different identity.

## Face-processing outcomes

| State | Meaning and next action |
| --- | --- |
| Pending / processing | The photo has a persistent request waiting for or undergoing analysis. |
| Enrolled | The selected face is now an approved reference for this model and has a confirmed per-face association. |
| Needs selection | More than one face was detected, or previously selected detections changed. Choose the correct outlined face, or retry detection to refresh the choices. |
| No face | Fresh detection completed without a face. The photo stays in the collection; use another reference or retry after changing recognition setup. |
| Unavailable | Face detection or embedding could not run. Install or repair the recognition runtime/weights and retry processing. |
| Error | The attempt failed, was superseded, or conflicts with an already approved identity. Read the displayed reason before retrying. |

One freshly detected face can be enrolled automatically because the upload form explicitly approved this photo for that model. This can establish a model's first reference. Group photos require choosing a face by its current index and geometry fingerprint. The server detects it again and checks the selected crop before committing the reference.

For each successful reference upload, ordinary images already in the model's collection are scheduled for matching. Matching collected faces then enter the existing bulk-confirmation queue. Uploaded approved references and newly discovered review candidates therefore retain their respective approval workflows.

The reference-upload state persists in SQLite. Closing the dialog detaches its display while already submitted processing can continue. Reopen **Upload photos** to see outcomes or choose/retry a face. A server restart restores interrupted processing requests even if an image's earlier detection pass had finished. Browser reload cannot restore local files that were never sent; reselect those files. Already saved files deduplicate on retry.

Consent revocation clears that model's references, matches, queued candidate vectors and reference-upload intents. An in-flight attempt must still match its private request token at commit, so regranting consent does not resurrect a revoked attempt. Model creation timestamps are also checked through the upload writes, preventing an upload started for a deleted model from being assigned to a different model that later reuses its integer ID.

## API

All model data and media require the owner session. Mutations require the existing `X-CSRF-Token` header.

### Create or edit a profile

`POST /api/models` creates a model. `PATCH /api/models/ID` updates supplied fields. Example JSON:

```json
{
  "name": "Example Model",
  "notes": "Reference collection",
  "tags": ["portfolio"],
  "consent": true,
  "phone_numbers": ["+1 (555) 010-1234 ext. 9"],
  "email_addresses": ["model@example.com"],
  "aliases": ["Example Stage Name"],
  "social_accounts": [
    {"platform": "Instagram", "username": "@example.main"},
    {"platform": "Instagram", "username": "@example.work"},
    {"platform": "Mastodon", "username": "@example@example.social"}
  ]
}
```

`GET /api/models`, `GET /api/models/ID` and catalog export return decoded arrays. All fields are optional on creation except the existing required name. A browser create request includes an optional `creation_token` containing 20–128 letters, digits, hyphens or underscores. A first use returns HTTP 201 with `replayed: false`; replay returns HTTP 200 with the same model and `replayed: true`. Replaying a request for a subsequently deleted model returns HTTP 409. A replay retrieves the original record; update it with PATCH when applying newer form edits.

### Upload and process references

| Endpoint | Request and result |
| --- | --- |
| `POST /api/models/ID/photos?assign=1&enroll=1` | Raw image bytes and optional URL-encoded `X-Filename`; returns ingestion result, assignment outcome/message and public `reference_upload` state. Both flags accept only `0` or `1` and default to `1`. |
| `GET /api/models/ID/reference-uploads` | Returns durable `uploads` plus active `pending_count`. |
| `POST /api/models/ID/reference-uploads/UPLOAD/select` | JSON `{ "face_index": 1, "face_key": "..." }` from the current face list; returns upload and queued flag with HTTP 202. |
| `POST /api/models/ID/reference-uploads/UPLOAD/retry` | JSON `{}`; refreshes an unfinished/failed request, clears stale selection and queues analysis. Completed enrollment remains idempotent. |

Public upload rows include the model name, image ID, state/reason, detected face boxes, exact face keys, selected index, reference ID and authenticated image URLs. Private attempt tokens and embedding vectors are excluded. `pending_reference_upload_count` on model responses includes active processing and face-selection work. The separate `pending_enrollment_count` continues to count collected-photo candidates awaiting bulk review.

## Upgrade and verification

These contact/social columns, persistent reference-upload requests and model-creation retry records were introduced in schema 4. Version 1.3.0 uses schema 5 and adds periodic monitoring. First opening a schema 1, 2, 3 or 4 catalog creates a consistent `before-schema-5-*.sqlite3` backup before migration. Existing images, model names, tags, references, jobs, collection memberships and reviewed candidates are retained. Keep the same data directory when installing the new release.

See `TEST-RESULTS.md` for the exact integrated test results, real-model inference evidence and unverified deployment boundaries. The source package includes all tests, install/start scripts and this guide; runtime packages and recognition weights are installed separately by `install.sh`.

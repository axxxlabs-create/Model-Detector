# Model collections and reviewed face enrollment

Image Detector 1.1.0 adds a named collection for every model and a persistent queue for matching faces that can become new references after review.

## Use the model name as the default search

1. Open **Model manager** and create or choose a model.
2. Choose **Collect images**. The collection job name and DuckDuckGo query both start with the model's name.
3. Keep those values or add terms such as `portrait` to the query. Custom text is preserved when you change model selection; untouched default fields follow the newly selected model.
4. Create the job. Its saved and duplicate results join the selected model's collection.

The collection itself uses the model's current name. Renaming the model updates the collection label and future search defaults. Existing job names and search queries stay as recorded, so collection history remains understandable. Two models with identical display names still have independent collection IDs.

The image library's model filter opens the entire collection. Importing images while that filter is active attaches them to that collection. An image already in the catalog gains the new membership without another disk copy. Membership survives deleting its collection job. The stored files remain content-addressed under the managed media directory; model names are collection labels, not filesystem directory names.

Collection membership and confirmed identity are separate. A search result can contain another person or no people at all. Merely collecting it does not assign the model's identity, add it as a reference, or generate the `model:…` identity tag. Existing manual assignments, confirmed face associations and reference photos also appear in the corresponding model collection.

## Faces use their model names

Version 1.1.1 displays the current model name for each enrolled or confirmed face. Pending enrollment and ordinary suggestions show the proposed model name with the relevant status. Image boxes, face selection, queue cards and reference views use these names. In a group photo, each face retains its own association; the numbered face index remains a secondary locator.

Names are resolved by model ID when returning data. Renaming a model updates the labels on refresh without re-enrolling or changing stored detections. Unknown faces stay unknown, and conflicting approved model IDs show an explicit conflict. Collection membership and a whole-photo assignment never name every detected face.

## Enroll the first reference

Use the existing model permission checkbox, install the YuNet/SFace models if necessary, and open a suitable analyzed photograph. Choose the correct detected face and model in **Face reference**, then choose **Enroll reference**. For a group photograph, select the actual face you intend to use.

A model must already have an enrolled reference before automatic candidate generation can begin. The first manual enrollment schedules a scan of existing collection images. Later collected/imported photos are checked when analysis runs. Collection jobs must have analysis enabled for that automatic path.

Use **Scan collection** on the model card or the filtered face-enrollment page when you want to scan all existing collection images again. After bulk approval, this is how to compare older images against the expanded reference set. Background analysis remains serialized; requests arriving while a photo is finishing analysis coalesce into a follow-up run.

## What enters the queue

A candidate must satisfy every condition below:

| Condition | Meaning |
| --- | --- |
| Model collection membership | The photo belongs to this model's collection or has an explicit/confirmed model association. |
| Recorded permission | The model has permission recorded for face references. |
| Previously enrolled reference | A real reference in `face_refs` belongs to that same model. Pending candidates are never matching references. |
| Similarity cutoff | The face meets the current **Face similarity threshold** under Recognition; the default is 0.50. |
| Specific detected face | The exact face geometry and image identity are retained with the candidate. |
| No existing conflicting enrollment | A face already enrolled as a reference is not automatically queued for another model. |
| No prior rejection | A rejected face/model decision is retained through analysis and restart. |

Cosine similarity is a comparison score, not a probability that an identity is correct. No queue candidate is enrolled merely because it exceeds the threshold.

The queue is deduplicated by model, image and face geometry. Repeated downloads and repeated analysis do not multiply the same review item. Different faces in one group image remain separate candidates.

## Review and confirm in bulk

Choose **Review faces** from a model card, or **Face enrollment** in the navigation. Filter by model and review status. Pending entries show the matching face outlined on its photo, similarity, supporting reference and face number. Open either image to compare details.

Select individual entries or **Select visible pending faces**, then choose:

- **Confirm & enroll selected:** insert references and confirmed face associations for eligible selected faces. Identity tags are refreshed from those confirmed associations.
- **Reject selected:** keep a durable rejection and exclude the candidate from automatic enrollment on later scans.

The interface shows 48 entries per page; **Select visible** applies to the current page. The API accepts up to 100 selected IDs at a time. Changing page or filters clears the selection. Background polling preserves a selection while you review it. Only selected IDs are submitted, and repeated confirmation does not create duplicate references.

For a group photograph, approval applies to the reviewed face. It does not overwrite the photograph's primary/manual model assignment. Photos may retain confirmed faces for several different models.

## Stale or corrected candidates

Before approving each candidate, the server rechecks the image's pixel identity, selected face geometry, collection membership, recorded permission, recognition model file fingerprint, current threshold, supporting reference and conflicting enrollment. Review happens within one SQLite write transaction. Valid selected candidates can succeed while stale or already handled selections are reported individually.

Changed geometry, changed recognition models, a removed/replaced supporting reference, a raised threshold, withdrawn permission or conflicting face enrollment prevents automatic approval. Stale entries appear under **Needs a new scan**. Analyze again to generate fresh evidence; a new successful analysis can update a stale entry.

Withdrawing a model's permission removes its enrolled references, face matches and cached queue vectors. Deleting a model removes those records through foreign keys while retaining image files. Rejecting an already approved face match from image details also removes that face's reference, so it cannot keep influencing later matches. Removing a supporting reference makes dependent pending candidates stale. Automatic identity tags refresh after review or correction.

Queue embeddings stay in the local catalog. Browser responses and the JSON catalog export exclude them. A full database backup includes the private reference/candidate vectors and should stay with the rest of the application data.

## Existing catalogs

Version 1.3.0 uses schema 5, retaining collection/profile/upload behavior and adding monitoring records. Schema 1, 2, 3 and 4 are supported. A consistent `before-schema-5-*.sqlite3` backup is created before the additive migration. Jobs, images, manual tags, automatic tags, references and existing review decisions remain intact. Opening the upgraded database again does not repeat the migration backup.

Old jobs had no model relationship and remain unlinked. The app does not infer a person from a job name. Existing manual model assignments, confirmed face matches and references already appear in model collections. New model-linked jobs and model-scoped imports add durable collection memberships.

## API additions

All endpoints use the existing owner session. Mutations require `X-CSRF-Token`.

| Endpoint | Behavior |
| --- | --- |
| `POST /api/jobs` with `model_id` | Links a job to a model. Omitted/blank `name` and `query` default to its name. Custom values are preserved. |
| `POST /api/import?model_id=ID` | Saves or deduplicates a raw image and adds it to the selected collection. |
| `GET /api/images?model_id=ID` | Lists the model's collection, including membership without an identity claim. |
| `GET /api/models` or `/api/models/ID` | Adds `collection_name`, `default_query`, `collection_count`, `confirmed_image_count` and `pending_enrollment_count`. `image_count` equals collection count. |
| `GET /api/images/ID` | Adds `collections: [{id,name}]`, separate from identity matches/assignment. |
| `POST /api/models/ID/scan` | Queues background analysis of existing collection images; returns `queued`. |
| `GET /api/enrollment` | Paged queue; accepts `model_id`, `status`, `page`, `limit` and returns candidates plus total/pending counts. |
| `POST /api/enrollment/review` | Accepts `{ids:[…], action:"confirm"|"reject", model_id?:ID}`; reports confirmed/rejected/skipped counts and individual outcomes. |

`model_id` on a bulk review is an optional scope guard: a selected candidate from another model is rejected before review begins. Queue states are `pending`, `confirmed`, `rejected` and `stale`. The API also supports `status=all` for history. Candidate data contains face geometry, provenance and scores, never embedding vectors.

The job's model relationship and query are fixed after creation; create a new job to change them. Cloning preserves the existing model relationship and query.

## Verification

The release report includes actual YuNet/SFace inference through the HTTP workflow, deterministic group-face and stale-state tests, concurrency barriers for first-reference/duplicate races, schema 1/2/3/4 migration, and UI-handler checks. Those tests demonstrate the implemented workflow; they do not measure identification accuracy across an independent population. Browser rendering, physical Termux installation and live DuckDuckGo results remain separate unverified boundaries in this build environment. See `TEST-RESULTS.md` at the application root for exact commands and outcomes.

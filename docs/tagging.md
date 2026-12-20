# Logical automatic tagging

Image Detector generates explainable tags from object detections, detected faces,
confirmed model associations, manual model tags and your logical rules. Manual
tags stay in their own field; automatic tags and their evidence are rebuilt
separately. Open an image or model detail view to see why a tag was generated.

## Built-in image tags

| Tag family | Example | Evidence required |
| --- | --- | --- |
| Object | `object:dog` | Recognized COCO class with a valid box and confidence at or above the configured threshold |
| Object category | `category:animal` | At least one qualifying label mapped to that category |
| Face content | `content:face` | At least one qualifying detected face box |
| Multiple faces | `content:multiple-faces` | At least two qualifying detected face boxes |
| Model association | `model:alice` | Manual image assignment or a confirmed face association |
| Inherited manual model tag | `profile:portrait` | A manual `Portrait` tag on an associated model, when inheritance is enabled |
| Logical rule | `context:person-with-bicycle` | All configured rule conditions pass |

The default confidence threshold is **0.50**. It is separate from the detector's
own output threshold: tagging can discard a detection already stored in the
catalog, but cannot recover detections the detector did not retain.

Object tags use the 80 classes supported by the installed YOLOX-S adapter. A
label such as `dining table` becomes `object:dining-table`. Unknown labels,
invalid or nonpositive bounding boxes, nonnumeric/nonfinite confidence values,
and confidence values outside 0–1 are ignored. Face tags count only qualifying
face boxes. They do not identify a person.

The category mapping groups labels under `people`, `vehicle`, `street-fixture`,
`animal`, `accessory`, `sports-equipment`, `tableware`, `food`, `furniture`,
`plant`, `bathroom-fixture`, `electronics`, `appliance`, and `household-item`.
These are application-defined organizational groups, not new neural predictions.

Suggested or rejected face matches do not generate model-name tags. A manual
image-to-model assignment is an explicit association, so it does qualify. If the
same model is both assigned and confirmed by face review, it contributes once.

## Logical rules

Every rule has an ID, name, enabled switch, conditions and one or more emitted
tags. All nonempty condition groups must pass:

- **All objects:** every selected object class must be present above threshold.
- **Any objects:** at least one selected object class must be present above threshold.
- **Minimum faces:** at least this many qualifying face boxes; zero disables this condition.
- **Model tags:** at least one selected tag must match a manual tag of a confirmed
  associated model. Matching ignores case and repeated whitespace.

At least one condition is required. The built-in rules are editable:

| Rule | Conditions | Result |
| --- | --- | --- |
| Person with bicycle | Person **and** bicycle detected | `context:person-with-bicycle` |
| Table with food | Dining table **and** any of banana, apple, sandwich, orange, broccoli, carrot, hot dog, pizza, donut or cake | `context:table-with-food` |

Co-occurrence does not establish an activity. A person and a bicycle generate a
context tag; the system does not claim the person is cycling. Similarly, a table
and food do not establish that anyone is eating.

Example custom rule:

```json
{
  "id": "portrait-with-dog",
  "name": "Portrait collection with dog",
  "enabled": true,
  "all_objects": ["dog"],
  "any_objects": [],
  "min_faces": 1,
  "model_tags": ["portrait"],
  "emit_tags": ["context:portrait-with-dog"]
}
```

Use canonical detector labels with spaces in rule conditions, such as `dining
table` and `sports ball`. Emitted tags are normalized to lowercase slug segments
separated by optional colons. For example, `Context:Needs Review` becomes
`context:needs-review`. Control characters, empty segments and tags longer than
80 characters are rejected. Rule IDs are safe ASCII slugs up to 60 characters;
each rule may emit 1–20 tags, and at most 50 rules are stored.

## Model collection summaries

Model automatic tags summarize the contents of confirmed associated images.
Examples are `collection:object:dog` and `collection:category:animal`.
They describe the **image collection**, not attributes of the person.

A summary tag requires both:

1. At least **2 distinct associated images** containing that object/category.
2. At least **30% of all distinct associated images** containing it.

Both thresholds are configurable. For example, two dog images among six
confirmed associated images meet the defaults: 2 images and 33.3%. Two among ten
meet the count threshold but fail the 30% fraction threshold. The denominator
includes associated images with no qualifying detector result, so unanalysed
images do not silently inflate the fraction.

Manual assignment and multiple confirmed faces in the same image do not inflate
the count. Suggested/rejected associations are excluded. Evidence records the
matching count, total associated count, fraction and up to 100 supporting image
IDs. Model summaries are recomputed directly from stored detector results;
they do not depend on previously generated image tags.

Only **manual model tags** can flow back into image tags. Model summary tags are
never inherited, and automatic tags are never rule inputs. This prevents an
image-to-model-to-image feedback loop.

## Preview, rebuild and removal

Use **Preview** to inspect one image with temporary settings/rules. Preview does
not save settings, image tags, model tags, evidence or timestamps. Saving a
configuration updates the rules; use the background rebuild to update existing
images and model collections. Newly imported and subsequently analysed images
are refreshed by the application hooks.

Retagging computes the complete automatic tag set afresh. Tags and explanations
that no longer have supporting detections, associations or rules are removed.
Renaming a model replaces its old model-name tag; removing an association also
refreshes the old model's summary. Manual tags are preserved, even if a manual
tag has the same text as a generated tag that is removed.

Disabling automatic tagging makes subsequent retagging clear generated tags and
evidence. Run a rebuild to apply that change across the catalog. Manual tags,
detector results and confirmed model associations remain available.

Each image/model has at most **100 automatic tags**, sorted lexically. If rules
would generate more, the first 100 are retained along with their corresponding
evidence. Keep emitted tags focused when designing large rule sets.

Detection results can outlive a temporarily unavailable inference engine. Tags
are derived from the currently stored detection records; review the image's
analysis state/error alongside its tags. Retrying inference refreshes those
records when the engine is available again. No identity, demographic, emotion,
attractiveness or other sensitive personal trait is inferred by the tagging
engine.

## Storage and API

Manual `tags` remain unchanged. Generated fields on images and models are
`auto_tags`, `auto_tag_evidence`, and `auto_tagged_at`. Catalog schema version 2
adds these fields while preserving existing version-1 records.

The web application exposes:

- `GET/PATCH /api/tagging`: read or save configuration.
- `POST /api/tagging/preview`: inspect an image with optional settings/rules overrides.
- `POST /api/tagging/rebuild` and `GET /api/tagging/status`: background rebuild and progress.
- `POST /api/images/{id}/retag`: refresh one image and its relevant model summaries.

Application hooks refresh tags after image ingestion, analysis, manual edits,
model changes and reviewed associations. Generated tags are included in catalog
search while remaining visibly separate from manual tags.

"""Model collection membership, kept separate from confirmed face identity.

The explicit membership table survives a collection job's deletion. Existing
manual assignments, confirmed face matches, and enrolled references remain
visible in their model's collection without copying or relabelling media.
"""
from __future__ import annotations

import time


_MEMBERS_SQL = """
    SELECT model_id,image_id FROM model_images
    UNION SELECT model_id,id AS image_id FROM images WHERE model_id IS NOT NULL
    UNION SELECT model_id,image_id FROM face_matches WHERE status='confirmed'
    UNION SELECT model_id,image_id FROM face_refs
"""

# One model_id parameter. The selected name is deliberately stable for callers
# using this as an IN subquery, and UNION removes overlapping evidence.
COLLECTION_IDS_SQL = "SELECT image_id FROM (" + _MEMBERS_SQL + ") WHERE model_id=?"


def image_in_collection(db, model_id, image_id):
    """Whether this image belongs to the named model's collection."""
    return db.execute(COLLECTION_IDS_SQL + " AND image_id=? LIMIT 1",
                      (model_id, image_id)).fetchone() is not None


def collect_model_ids(db, image_id):
    """Return distinct model IDs whose collections contain an image."""
    return [row[0] for row in db.execute(
        "SELECT model_id FROM (" + _MEMBERS_SQL + ") WHERE image_id=? ORDER BY model_id",
        (image_id,),
    )]


def model_collection_ids(db, model_id):
    """Return distinct image IDs in a model collection, in stable order."""
    return [row[0] for row in db.execute(COLLECTION_IDS_SQL + " ORDER BY image_id", (model_id,))]


def add_to_collection(db, model_id, image_id, source="collection"):
    """Attach media once inside the caller's transaction; return True if added.

    This only records membership. It never assigns an identity, creates a face
    match/reference, or changes manual or generated tags.
    """
    inserted = db.execute(
        "INSERT OR IGNORE INTO model_images(model_id,image_id,created_at,source) VALUES(?,?,?,?)",
        (model_id, image_id, time.time(), str(source)[:80]),
    ).rowcount
    return bool(inserted)

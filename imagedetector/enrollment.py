"""Durable, explicitly reviewed face-reference candidates.

Candidates hold private cached embeddings so bulk confirmation does not repeat
inference. Every confirmation rechecks the immutable image, exact face geometry,
engine fingerprint, consent, collection membership and approved anchor reference.
Pending and rejected candidates are never inputs to face matching.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import time


QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS face_enrollment_queue(
 id INTEGER PRIMARY KEY,
 model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
 image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
 face_index INTEGER NOT NULL,
 face_key TEXT NOT NULL,
 face_json TEXT NOT NULL,
 image_pixel_hash TEXT NOT NULL,
 embedding TEXT NOT NULL,
 recognizer_key TEXT NOT NULL,
 score REAL NOT NULL,
 reference_id INTEGER REFERENCES face_refs(id) ON DELETE SET NULL,
 reference_embedding_hash TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending'
   CHECK(status IN ('pending','confirmed','rejected','stale')),
 reason TEXT NOT NULL DEFAULT '',
 created_at REAL NOT NULL,
 updated_at REAL NOT NULL,
 UNIQUE(model_id,image_id,face_key)
);
CREATE INDEX IF NOT EXISTS idx_enrollment_model_status
 ON face_enrollment_queue(model_id,status,id);
CREATE INDEX IF NOT EXISTS idx_enrollment_image
 ON face_enrollment_queue(image_id,status);
"""


def _json(value, default):
    try:
        return json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        return default


def face_key(face):
    """Geometry identifies the reviewed crop; score fluctuations do not."""
    if not isinstance(face, dict):
        raise ValueError("Invalid face geometry")
    box, points = face.get("bbox"), face.get("landmarks")
    if not isinstance(box, list) or len(box) != 4 or not isinstance(points, list) or len(points) != 5:
        raise ValueError("Invalid face geometry")
    values = list(box)
    for point in points:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("Invalid face landmarks")
        values.extend(point)
    values = [float(value) for value in values]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Non-finite face geometry")
    encoded = json.dumps([round(value, 4) for value in values], separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _embedding_hash(value):
    # Hash canonical numeric values rather than JSON whitespace.
    vector = _json(value, [])
    if not isinstance(vector, list):
        raise ValueError("Invalid face embedding")
    canonical = json.dumps([float(v) for v in vector], allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _setting(db, name, default=None):
    row = db.execute("SELECT value FROM settings WHERE key=?", (name,)).fetchone()
    return _json(row[0], default) if row else default


def recognizer_key(store, db=None):
    """Fingerprint the configured detector and embedding engine without loading."""
    from .recognition import DEFAULT_FILES

    if db is None:
        with store.connection() as connection:
            return recognizer_key(store, connection)
    paths = []
    for name in ("yunet_path", "sface_path"):
        path = Path(_setting(db, name) or store.root / "models" / DEFAULT_FILES[name]).expanduser().resolve()
        try:
            stat = path.stat()
            fingerprint = [stat.st_size, stat.st_mtime_ns, stat.st_ino]
        except OSError:
            fingerprint = None
        paths.append([name, str(path), fingerprint])
    return json.dumps(paths, separators=(",", ":"))


def _threshold(db):
    try:
        value = float(_setting(db, "face_threshold", .5))
    except (TypeError, ValueError):
        value = .5
    return max(0., min(1., value)) if math.isfinite(value) else .5


def mark_reference_enrolled(db, model_id, image_id, face_index, face):
    """Manual reference enrollment satisfies only the exact reviewed crop."""
    key = face_key(face)
    now = time.time()
    db.execute("UPDATE face_enrollment_queue SET status='confirmed',reason='Enrolled manually',updated_at=? "
               "WHERE model_id=? AND image_id=? AND face_key=? AND status='pending'",
               (now, model_id, image_id, key))
    db.execute("UPDATE face_enrollment_queue SET status='stale',reason='Face geometry changed',updated_at=? "
               "WHERE model_id=? AND image_id=? AND face_index=? AND face_key<>? AND status='pending'",
               (now, model_id, image_id, face_index, key))


class EnrollmentQueue:
    def __init__(self, store):
        self.store = store

    def _validate(self, db, row, engine_key, threshold):
        """Return (valid, reason, score, already_enrolled) inside the write lock."""
        from .collections import image_in_collection
        from .recognition import cosine_similarity

        model = db.execute("SELECT consent FROM models WHERE id=?", (row["model_id"],)).fetchone()
        if model is None or not model[0]:
            return False, "Model consent is no longer recorded", None, False
        image = db.execute("SELECT faces,pixel_hash FROM images WHERE id=?", (row["image_id"],)).fetchone()
        if image is None or image["pixel_hash"] != row["image_pixel_hash"]:
            return False, "The source image changed or was removed", None, False
        if not image_in_collection(db, row["model_id"], row["image_id"]):
            return False, "Image is no longer in this model's collection", None, False
        faces = _json(image["faces"], [])
        try:
            same_face = 0 <= row["face_index"] < len(faces) and face_key(faces[row["face_index"]]) == row["face_key"]
        except (TypeError, ValueError):
            same_face = False
        if not same_face:
            return False, "Face geometry changed; analyze the image again", None, False
        if row["recognizer_key"] != engine_key:
            return False, "Recognition models changed; analyze the image again", None, False
        competing_reference = db.execute(
            "SELECT 1 FROM face_refs WHERE image_id=? AND face_index=? AND model_id<>?",
            (row["image_id"], row["face_index"], row["model_id"])).fetchone()
        if competing_reference:
            return False, "This face is already enrolled for a different model", None, False
        already = db.execute("SELECT 1 FROM face_refs WHERE model_id=? AND image_id=? AND face_index=?",
                             (row["model_id"], row["image_id"], row["face_index"])).fetchone()
        if already:
            return True, "This face is already enrolled", row["score"], True
        rejected = db.execute("SELECT 1 FROM face_matches WHERE image_id=? AND face_index=? AND model_id=? AND status='rejected'",
                              (row["image_id"], row["face_index"], row["model_id"])).fetchone()
        if rejected:
            return False, "This face match was rejected", None, False
        competing = db.execute("SELECT 1 FROM face_matches WHERE image_id=? AND face_index=? AND model_id<>? AND status='confirmed'",
                               (row["image_id"], row["face_index"], row["model_id"])).fetchone()
        if competing:
            return False, "This face was confirmed for a different model", None, False
        reference = db.execute("SELECT model_id,embedding FROM face_refs WHERE id=?", (row["reference_id"],)).fetchone()
        if reference is None or reference["model_id"] != row["model_id"]:
            return False, "The matching enrolled reference was removed", None, False
        try:
            if _embedding_hash(reference["embedding"]) != row["reference_embedding_hash"]:
                return False, "The matching enrolled reference changed; analyze again", None, False
            score = cosine_similarity(_json(row["embedding"], []), _json(reference["embedding"], []))
        except (TypeError, ValueError):
            return False, "The stored face comparison is no longer valid", None, False
        if score < threshold:
            return False, "The match is below the current similarity threshold", score, False
        return True, "", score, False

    def _refresh(self, db, model_id=None, image_id=None):
        clauses, values = ["status='pending'"], []
        if model_id is not None:
            clauses.append("model_id=?")
            values.append(model_id)
        if image_id is not None:
            clauses.append("image_id=?")
            values.append(image_id)
        rows = db.execute("SELECT * FROM face_enrollment_queue WHERE " + " AND ".join(clauses), values).fetchall()
        key, threshold, now = recognizer_key(self.store, db), _threshold(db), time.time()
        updated = 0
        for row in rows:
            valid, reason, score, already = self._validate(db, row, key, threshold)
            if not valid or already:
                db.execute("UPDATE face_enrollment_queue SET status=?,reason=?,updated_at=? WHERE id=?",
                           ("confirmed" if already else "stale", reason, now, row["id"]))
                updated += 1
        return updated

    def refresh(self, model_id=None, image_id=None):
        """Resolve stale/already enrolled pending rows without fetching a page."""
        for name, value in (("model_id", model_id), ("image_id", image_id)):
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                raise ValueError(f"{name} must be a positive integer")
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._refresh(db, model_id=model_id, image_id=image_id)

    def record(self, image_id, faces, embeddings, engine_key=None):
        """Queue matched collection faces using vectors already produced by inference."""
        from .collections import collect_model_ids
        from .recognition import cosine_similarity

        added = 0
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._refresh(db, image_id=image_id)
            current_key = recognizer_key(self.store, db)
            if engine_key is not None and engine_key != current_key:
                return 0
            image = db.execute("SELECT pixel_hash,faces FROM images WHERE id=?", (image_id,)).fetchone()
            if image is None:
                return 0
            # A concurrent analysis must not swap the selected crop underneath us.
            stored_faces = _json(image["faces"], [])
            threshold = _threshold(db)
            now = time.time()
            for model_id in collect_model_ids(db, image_id):
                model = db.execute("SELECT consent FROM models WHERE id=?", (model_id,)).fetchone()
                if model is None or not model[0]:
                    continue
                refs = db.execute("SELECT * FROM face_refs WHERE model_id=? ORDER BY id", (model_id,)).fetchall()
                if not refs:
                    continue
                for face_index, embedding in embeddings.items():
                    try:
                        face = faces[face_index]
                        key = face_key(face)
                        if face_index >= len(stored_faces) or key != face_key(stored_faces[face_index]):
                            continue
                        cosine_similarity(embedding, embedding)
                    except (IndexError, TypeError, ValueError):
                        continue
                    # A manually enrolled reference is an explicit identity
                    # decision even when no confirmed face_match row exists.
                    # Neither this model nor a competing one may auto-enroll
                    # the same physical face again through the review queue.
                    if db.execute("SELECT 1 FROM face_refs WHERE image_id=? AND face_index=?",
                                  (image_id, face_index)).fetchone():
                        continue
                    if db.execute("SELECT 1 FROM face_matches WHERE image_id=? AND face_index=? AND "
                                  "((model_id=? AND status='rejected') OR (model_id<>? AND status='confirmed'))",
                                  (image_id, face_index, model_id, model_id)).fetchone():
                        continue
                    best = None
                    for reference in refs:
                        try:
                            score = cosine_similarity(embedding, _json(reference["embedding"], []))
                            reference_hash = _embedding_hash(reference["embedding"])
                        except (TypeError, ValueError):
                            continue
                        if score >= threshold and (best is None or score > best[0]):
                            best = (score, reference, reference_hash)
                    if best is None:
                        continue
                    score, reference, reference_hash = best
                    # Rejected/confirmed rows are durable user decisions; only a
                    # fresh analysis can reactivate a stale machine candidate.
                    cursor = db.execute(
                        "INSERT INTO face_enrollment_queue(model_id,image_id,face_index,face_key,face_json,image_pixel_hash,embedding,recognizer_key,score,reference_id,reference_embedding_hash,status,reason,created_at,updated_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,'pending','',?,?) "
                        "ON CONFLICT(model_id,image_id,face_key) DO UPDATE SET "
                        "face_index=excluded.face_index,face_json=excluded.face_json,image_pixel_hash=excluded.image_pixel_hash,embedding=excluded.embedding,recognizer_key=excluded.recognizer_key,score=excluded.score,reference_id=excluded.reference_id,reference_embedding_hash=excluded.reference_embedding_hash,status='pending',reason='',updated_at=excluded.updated_at "
                        "WHERE face_enrollment_queue.status IN ('pending','stale')",
                        (model_id, image_id, face_index, key, json.dumps(face), image["pixel_hash"],
                         json.dumps(embedding, allow_nan=False), current_key, score, reference["id"],
                         reference_hash, now, now))
                    added += cursor.rowcount
        return added

    def list(self, model_id=None, status="pending", limit=48, offset=0):
        if model_id is not None and (isinstance(model_id, bool) or not isinstance(model_id, int) or model_id < 1):
            raise ValueError("model_id must be a positive integer")
        if status not in ("pending", "confirmed", "rejected", "stale", "all"):
            raise ValueError("Unknown enrollment status")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError("offset must be a non-negative integer")
        clauses, values = [], []
        if model_id is not None:
            clauses.append("q.model_id=?")
            values.append(model_id)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._refresh(db, model_id=model_id)
            scoped = " AND ".join(clauses) or "1=1"
            pending = db.execute("SELECT COUNT(*) FROM face_enrollment_queue q WHERE " + scoped + " AND q.status='pending'", values).fetchone()[0]
            if status != "all":
                clauses.append("q.status=?")
                values.append(status)
            where = " AND ".join(clauses) or "1=1"
            total = db.execute("SELECT COUNT(*) FROM face_enrollment_queue q WHERE " + where, values).fetchone()[0]
            rows = db.execute(
                "SELECT q.id,q.model_id,m.name AS model_name,q.image_id,q.face_index,q.face_json,q.score,q.status,q.reference_id,r.image_id AS reference_image_id,r.face_index AS reference_face_index,q.created_at,q.updated_at,q.reason,i.width AS image_width,i.height AS image_height,i.title "
                "FROM face_enrollment_queue q JOIN models m ON m.id=q.model_id JOIN images i ON i.id=q.image_id "
                "LEFT JOIN face_refs r ON r.id=q.reference_id WHERE " + where +
                " ORDER BY q.created_at DESC,q.id DESC LIMIT ? OFFSET ?", (*values, limit, offset)).fetchall()
        candidates = []
        for row in rows:
            candidate = dict(row)
            candidate["face"] = _json(candidate.pop("face_json"), {})
            candidate["score"] = round(candidate["score"], 6)
            candidate["thumb_url"] = f"/thumb/{candidate['image_id']}"
            candidate["image_url"] = f"/media/{candidate['image_id']}"
            candidate["label"] = candidate["model_name"] if candidate["status"] == "confirmed" else f"{candidate['model_name']} ({candidate['status']})"
            candidates.append(candidate)
        return {"candidates": candidates, "total": total, "pending_count": pending,
                "limit": limit, "offset": offset}

    def review(self, ids, action):
        if action not in ("confirm", "reject"):
            raise ValueError("action must be confirm or reject")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
            raise ValueError("Select between 1 and 100 enrollment candidates")
        if any(isinstance(item, bool) or not isinstance(item, int) or item < 1 for item in ids):
            raise ValueError("Candidate IDs must be positive integers")
        ids = list(dict.fromkeys(ids))
        result = {"confirmed": 0, "rejected": 0, "skipped": 0, "results": [],
                  "image_ids": [], "model_ids": []}
        image_ids, model_ids = set(), set()
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            key, threshold, now = recognizer_key(self.store, db), _threshold(db), time.time()
            # All candidates refer to a reference that existed when they were
            # queued; no accepted item can supply a new anchor in this batch.
            for candidate_id in ids:
                row = db.execute("SELECT * FROM face_enrollment_queue WHERE id=?", (candidate_id,)).fetchone()
                if row is None or row["status"] != "pending":
                    result["skipped"] += 1
                    result["results"].append({"id": candidate_id, "status": row["status"] if row else "missing",
                                               "error": "Candidate is no longer pending" if row else "Candidate not found"})
                    continue
                if action == "reject":
                    db.execute("UPDATE face_enrollment_queue SET status='rejected',reason='Rejected during enrollment review',updated_at=? WHERE id=?", (now, candidate_id))
                    db.execute("UPDATE face_matches SET status='rejected' WHERE image_id=? AND face_index=? AND model_id=? AND status='suggested'", (row["image_id"], row["face_index"], row["model_id"]))
                    result["rejected"] += 1
                    result["results"].append({"id": candidate_id, "status": "rejected"})
                    continue
                valid, reason, score, already = self._validate(db, row, key, threshold)
                if not valid or already:
                    status = "confirmed" if already else "stale"
                    db.execute("UPDATE face_enrollment_queue SET status=?,reason=?,updated_at=? WHERE id=?", (status, reason, now, candidate_id))
                    result["skipped"] += 1
                    result["results"].append({"id": candidate_id, "status": status, "error": reason})
                    continue
                db.execute("INSERT INTO face_refs(model_id,image_id,face_index,embedding,created_at) VALUES(?,?,?,?,?)",
                           (row["model_id"], row["image_id"], row["face_index"], row["embedding"], now))
                db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,?,?,?,'confirmed') "
                           "ON CONFLICT(image_id,face_index,model_id) DO UPDATE SET score=excluded.score,status='confirmed'",
                           (row["image_id"], row["face_index"], row["model_id"], score))
                db.execute("UPDATE face_matches SET status='rejected' WHERE image_id=? AND face_index=? AND model_id<>? AND status='suggested'",
                           (row["image_id"], row["face_index"], row["model_id"]))
                db.execute("UPDATE face_enrollment_queue SET status='confirmed',score=?,reason='Confirmed during enrollment review',updated_at=? WHERE id=?", (score, now, candidate_id))
                db.execute("UPDATE face_enrollment_queue SET status='stale',reason='This face was confirmed for a different model',updated_at=? WHERE image_id=? AND face_key=? AND model_id<>? AND status='pending'",
                           (now, row["image_id"], row["face_key"], row["model_id"]))
                image_ids.add(row["image_id"])
                model_ids.add(row["model_id"])
                result["confirmed"] += 1
                result["results"].append({"id": candidate_id, "status": "confirmed"})
        result["image_ids"], result["model_ids"] = sorted(image_ids), sorted(model_ids)
        if result["confirmed"] or result["rejected"]:
            self.store.log("INFO", f"Face enrollment review: {result['confirmed']} confirmed, {result['rejected']} rejected, {result['skipped']} skipped")
        return result

    def invalidate_model(self, model_id, reason):
        with self.store.connection() as db:
            db.execute("UPDATE face_enrollment_queue SET status='stale',reason=?,updated_at=? WHERE model_id=? AND status='pending'", (str(reason)[:500], time.time(), model_id))

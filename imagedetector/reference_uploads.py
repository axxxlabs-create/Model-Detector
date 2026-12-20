"""Persistent enrollment intents for explicitly approved model-photo uploads."""

from __future__ import annotations

import json
import secrets
import time

from .enrollment import face_key as geometry_key


UPLOAD_SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_uploads(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
 image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
 status TEXT NOT NULL DEFAULT 'pending'
   CHECK(status IN ('pending','processing','enrolled','needs_selection','no_face','unavailable','error')),
 face_index INTEGER,
 face_key TEXT NOT NULL DEFAULT '',
 faces_json TEXT NOT NULL DEFAULT '[]',
 request_token TEXT NOT NULL,
 reference_id INTEGER REFERENCES face_refs(id) ON DELETE SET NULL,
 error TEXT NOT NULL DEFAULT '',
 created_at REAL NOT NULL,
 updated_at REAL NOT NULL,
 UNIQUE(model_id,image_id)
);
CREATE INDEX IF NOT EXISTS idx_reference_uploads_image_status
 ON reference_uploads(image_id,status);
CREATE INDEX IF NOT EXISTS idx_reference_uploads_model
 ON reference_uploads(model_id,status,id);
"""


def _json(value, default):
    try:
        return json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        return default


def _positive(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _faces(faces):
    """Expose only detector geometry, never arbitrary result fields or vectors."""
    result = []
    for index, face in enumerate(faces if isinstance(faces, list) else []):
        try:
            key = geometry_key(face)
        except (TypeError, ValueError):
            continue
        result.append({"face_index": index, "face_key": key, "bbox": face["bbox"],
                       "landmarks": face["landmarks"], "confidence": face.get("confidence", 0),
                       "label": f"Face {index + 1}"})
    return result


class ReferenceUploads:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def _model(db, model_id, consent=False):
        _positive(model_id, "model_id")
        model = db.execute("SELECT id,name,consent,created_at FROM models WHERE id=?", (model_id,)).fetchone()
        if model is None:
            raise ValueError("Model not found")
        if consent and not model["consent"]:
            raise ValueError("Record consent before enrolling uploaded face references")
        return model

    @staticmethod
    def _row(db, upload_id, model_id):
        _positive(upload_id, "upload_id")
        row = db.execute("SELECT * FROM reference_uploads WHERE id=? AND model_id=?", (upload_id, model_id)).fetchone()
        if row is None:
            raise ValueError("Reference upload not found for this model")
        return row

    @staticmethod
    def _public(db, upload_id):
        row = db.execute(
            "SELECT u.id,u.model_id,m.name AS model_name,u.image_id,u.status,u.face_index,u.faces_json,u.error,"
            "u.created_at,u.updated_at,u.reference_id,i.title,i.width AS image_width,i.height AS image_height "
            "FROM reference_uploads u JOIN models m ON m.id=u.model_id JOIN images i ON i.id=u.image_id WHERE u.id=?",
            (upload_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["faces"] = _faces(_json(result.pop("faces_json"), []))
        if result["status"] == "enrolled" and result["reference_id"] is None:
            result["status"] = "error"
            result["error"] = "The enrolled reference was removed. Retry only if you want to enroll this photo again."
        if result["status"] == "enrolled":
            for face in result["faces"]:
                if face["face_index"] == result["face_index"]:
                    face["label"] = result["model_name"]
        result["thumb_url"] = f"/thumb/{result['image_id']}"
        result["image_url"] = f"/media/{result['image_id']}"
        return result

    def request(self, model_id, image_id, *, expected_model_created_at=None):
        _positive(image_id, "image_id")
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            model = self._model(db, model_id, consent=True)
            if expected_model_created_at is not None and model["created_at"] != expected_model_created_at:
                raise ValueError("The selected model was replaced during upload; reopen the model form")
            image = db.execute("SELECT faces FROM images WHERE id=?", (image_id,)).fetchone()
            if image is None:
                raise ValueError("Image not found")
            row = db.execute("SELECT * FROM reference_uploads WHERE model_id=? AND image_id=?", (model_id, image_id)).fetchone()
            if row and (row["status"] in ("pending", "processing", "needs_selection") or
                        (row["status"] == "enrolled" and row["reference_id"] is not None)):
                return self._public(db, row["id"])
            existing = db.execute("SELECT id,face_index FROM face_refs WHERE model_id=? AND image_id=? ORDER BY id LIMIT 1",
                                  (model_id, image_id)).fetchone()
            now = time.time()
            status = "enrolled" if existing else "pending"
            db.execute(
                "INSERT INTO reference_uploads(model_id,image_id,status,face_index,faces_json,request_token,reference_id,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(model_id,image_id) DO UPDATE SET status=excluded.status,"
                "face_index=excluded.face_index,face_key='',faces_json=excluded.faces_json,request_token=excluded.request_token,"
                "reference_id=excluded.reference_id,error='',updated_at=excluded.updated_at",
                (model_id, image_id, status, existing["face_index"] if existing else None,
                 image["faces"] if existing else "[]", secrets.token_hex(24), existing["id"] if existing else None, now, now))
            upload_id = db.execute("SELECT id FROM reference_uploads WHERE model_id=? AND image_id=?", (model_id, image_id)).fetchone()[0]
            return self._public(db, upload_id)

    def list(self, model_id):
        with self.store.connection() as db:
            self._model(db, model_id)
            ids = [row[0] for row in db.execute("SELECT id FROM reference_uploads WHERE model_id=? ORDER BY id DESC", (model_id,))]
            uploads = [self._public(db, upload_id) for upload_id in ids]
        return {"uploads": uploads, "pending_count": sum(row["status"] in ("pending", "processing") for row in uploads)}

    def select(self, upload_id, model_id, face_index, face_key):
        if isinstance(face_index, bool) or not isinstance(face_index, int) or face_index < 0:
            raise ValueError("face_index must be a non-negative integer")
        if not isinstance(face_key, str) or len(face_key) != 64:
            raise ValueError("Choose a current detected face")
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._model(db, model_id, consent=True)
            row = self._row(db, upload_id, model_id)
            if row["status"] != "needs_selection":
                raise ValueError("This reference upload is not awaiting face selection")
            faces = _json(row["faces_json"], [])
            image = db.execute("SELECT faces FROM images WHERE id=?", (row["image_id"],)).fetchone()
            current = _json(image[0], []) if image else []
            try:
                valid = (face_index < len(faces) and face_index < len(current)
                         and geometry_key(faces[face_index]) == face_key
                         and geometry_key(current[face_index]) == face_key)
            except (TypeError, ValueError):
                valid = False
            if not valid:
                raise ValueError("Face selection changed; retry analysis before choosing a face")
            db.execute("UPDATE reference_uploads SET face_index=?,face_key=?,status='pending',error='',request_token=?,updated_at=? WHERE id=?",
                       (face_index, face_key, secrets.token_hex(24), time.time(), upload_id))
            return self._public(db, upload_id)

    def retry(self, upload_id, model_id):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._model(db, model_id, consent=True)
            row = self._row(db, upload_id, model_id)
            if row["status"] in ("pending", "processing") or (row["status"] == "enrolled" and row["reference_id"] is not None):
                return self._public(db, upload_id)
            db.execute("UPDATE reference_uploads SET status='pending',face_index=NULL,face_key='',faces_json='[]',reference_id=NULL,error='',request_token=?,updated_at=? WHERE id=?",
                       (secrets.token_hex(24), time.time(), upload_id))
            return self._public(db, upload_id)

    def recover(self):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            processing = [row[0] for row in db.execute("SELECT id FROM reference_uploads WHERE status='processing'")]
            for upload_id in processing:
                db.execute("UPDATE reference_uploads SET status='pending',request_token=?,updated_at=? WHERE id=?",
                           (secrets.token_hex(24), time.time(), upload_id))
            return [row[0] for row in db.execute("SELECT DISTINCT image_id FROM reference_uploads WHERE status='pending' ORDER BY image_id")]

    def _finish(self, row, status, faces, error="", clear_selection=False):
        with self.store.connection() as db:
            db.execute("UPDATE reference_uploads SET status=?,faces_json=?,error=?,updated_at=?,"
                       "face_index=CASE WHEN ? THEN NULL ELSE face_index END,"
                       "face_key=CASE WHEN ? THEN '' ELSE face_key END "
                       "WHERE id=? AND request_token=? AND status='processing'",
                       (status, json.dumps(faces), str(error)[:2000], time.time(), clear_selection, clear_selection,
                        row["id"], row["request_token"]))

    def process(self, image_id, analyzer, analysis_result):
        from .recognition import RecognitionUnavailable
        _positive(image_id, "image_id")
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = [dict(row) for row in db.execute("SELECT * FROM reference_uploads WHERE image_id=? AND status='pending' ORDER BY id", (image_id,))]
            for row in rows:
                db.execute("UPDATE reference_uploads SET status='processing',updated_at=? WHERE id=?", (time.time(), row["id"]))
        enrolled = set()
        faces = analysis_result.get("faces", [])
        face_state = analysis_result.get("engines", {}).get("faces")
        for row in rows:
            if face_state != "done":
                state = "error" if face_state == "error" or analysis_result.get("status") == "error" else "unavailable"
                self._finish(row, state, [], analysis_result.get("error") or "Fresh face detection is unavailable; install or repair recognition and retry.")
                continue
            if not isinstance(faces, list) or not faces:
                self._finish(row, "no_face", [], "No face was detected. The photo remains in the model collection.", clear_selection=True)
                continue
            if len(_faces(faces)) != len(faces):
                self._finish(row, "error", [], "Face detection returned invalid geometry; retry analysis.")
                continue
            face_index = row["face_index"]
            if face_index is None:
                if len(faces) != 1:
                    self._finish(row, "needs_selection", faces, "Choose the model's face in this group photo.", clear_selection=True)
                    continue
                face_index, expected = 0, geometry_key(faces[0])
            else:
                expected = row["face_key"]
                if face_index >= len(faces) or geometry_key(faces[face_index]) != expected:
                    self._finish(row, "needs_selection", faces, "The detected faces changed. Choose the correct face again.", clear_selection=True)
                    continue
            try:
                analyzer.enroll(row["model_id"], image_id, face_index,
                                expected_face_key=expected, require_single_face=row["face_index"] is None,
                                prevent_conflicting_reference=True, confirm_identity=True,
                                reference_upload=(row["id"], row["request_token"]))
                enrolled.add(row["model_id"])
            except RecognitionUnavailable as exc:
                self._finish(row, "unavailable", faces, str(exc))
            except Exception as exc:
                # A model/request may disappear during inference. Conditional
                # updates must never recreate it or overwrite a newer attempt.
                self._finish(row, "error", faces, str(exc))
        return {"enrolled_model_ids": sorted(enrolled), "processed": len(rows)}

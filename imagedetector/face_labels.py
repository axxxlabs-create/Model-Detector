"""Resolve current model names for individual faces without copying names to storage."""

from __future__ import annotations

import json
import math

from .enrollment import face_key


def named_faces(db, image, matches=None):
    """Return display metadata; photo/collection assignments never label faces."""
    faces = image.get("faces") or []
    image_id = image["id"]
    if matches is None:
        matches = [dict(row) for row in db.execute(
            "SELECT f.face_index,f.model_id,m.name AS model_name,f.score,f.status "
            "FROM face_matches f JOIN models m ON m.id=f.model_id WHERE f.image_id=?", (image_id,))]
    references = [dict(row) for row in db.execute(
        "SELECT r.face_index,r.model_id,m.name AS model_name FROM face_refs r "
        "JOIN models m ON m.id=r.model_id WHERE r.image_id=?", (image_id,))]
    pending = [dict(row) for row in db.execute(
        "SELECT q.face_index,q.face_key,q.image_pixel_hash,q.model_id,m.name AS model_name,q.score "
        "FROM face_enrollment_queue q JOIN models m ON m.id=q.model_id "
        "WHERE q.image_id=? AND q.status='pending' AND q.reference_id IS NOT NULL AND m.consent=1", (image_id,))]
    threshold = .5
    setting = db.execute("SELECT value FROM settings WHERE key='face_threshold'").fetchone()
    if setting:
        try:
            parsed = float(json.loads(setting[0]))
            if math.isfinite(parsed):
                threshold = max(0., min(1., parsed))
        except (ValueError, TypeError):
            pass

    def candidate(row, status):
        return {"model_id": row["model_id"], "model_name": row["model_name"],
                "status": status, **({"score": row["score"]} if "score" in row else {})}

    def qualifies(row):
        try:
            return math.isfinite(float(row["score"])) and float(row["score"]) >= threshold
        except (ValueError, TypeError, KeyError):
            return False

    result = []
    for index, face in enumerate(faces):
        if not isinstance(face, dict):
            result.append(face)
            continue
        approved = {row["model_id"]: candidate(row, "confirmed") for row in matches
                    if row["face_index"] == index and row["status"] == "confirmed"}
        for row in references:
            if row["face_index"] == index:
                approved[row["model_id"]] = candidate(row, "enrolled")
        label, status, model_id, model_name = "Unknown face", "unknown", None, None
        options = sorted(approved.values(), key=lambda row: row["model_id"])
        if len(options) > 1:
            label, status = "Conflicting model labels", "conflict"
        elif options:
            selected = options[0]
            label = model_name = selected["model_name"]
            model_id, status = selected["model_id"], selected["status"]
        else:
            rejected = {row["model_id"] for row in matches
                        if row["face_index"] == index and row["status"] == "rejected"}
            try:
                current_key = face_key(face)
            except (ValueError, TypeError):
                current_key = None
            candidates = {row["model_id"]: candidate(row, "pending") for row in pending
                          if row["face_index"] == index and row["face_key"] == current_key
                          and row["image_pixel_hash"] == image.get("pixel_hash")
                          and row["model_id"] not in rejected and qualifies(row)}
            options = sorted(candidates.values(), key=lambda row: (-row["score"], row["model_id"]))
            if not options:
                options = sorted((candidate(row, "suggested") for row in matches
                                  if row["face_index"] == index and row["status"] == "suggested" and qualifies(row)),
                                 key=lambda row: (-row["score"], row["model_id"]))
            if options:
                selected = options[0]
                model_id, model_name, status = selected["model_id"], selected["model_name"], selected["status"]
                label = f"{model_name} ({status})"
        result.append({**face, "face_index": index, "label": label, "model_id": model_id,
                       "model_name": model_name, "identity_status": status, "model_candidates": options})
    return result

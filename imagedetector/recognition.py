"""Optional, local face and object inference with explicit capability reporting.

The YuNet/SFace OpenCV APIs and YOLOX tensor contract are documented by
https://github.com/opencv/opencv_zoo. This module is an independent adapter;
it does not fetch weights, identify strangers, or assign a suggested identity.
"""

from __future__ import annotations

import importlib
import json
import math
from pathlib import Path
import threading
import time


COCO_LABELS = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
)

DEFAULT_FILES = {
    "yunet_path": "face_detection_yunet_2023mar.onnx",
    "sface_path": "face_recognition_sface_2021dec.onnx",
    "object_model_path": "object_detection_yolox_2022nov.onnx",
}


class RecognitionUnavailable(RuntimeError):
    """An inference dependency or configured model is unavailable."""


def _json(value, fallback):
    try:
        return json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError):
        return fallback


def cosine_similarity(a, b):
    """Cosine similarity of finite, equal-length embeddings, without NumPy."""
    if not a or len(a) != len(b):
        raise ValueError("Face embeddings have incompatible dimensions")
    left, right = [float(x) for x in a], [float(x) for x in b]
    if not all(math.isfinite(x) for x in left + right):
        raise ValueError("Face embeddings contain non-finite values")
    norm = math.sqrt(sum(x * x for x in left) * sum(x * x for x in right))
    if norm <= 1e-12:
        raise ValueError("Face embedding has zero magnitude")
    return max(-1.0, min(1.0, sum(x * y for x, y in zip(left, right)) / norm))


def _clipped_box(box, width, height):
    x, y, w, h = (float(v) for v in box)
    if not all(math.isfinite(v) for v in (x, y, w, h)):
        return None
    right, bottom = min(float(width), x + w), min(float(height), y + h)
    x, y = max(0.0, x), max(0.0, y)
    if right <= x or bottom <= y:
        return None
    return [round(x, 2), round(y, 2), round(right - x, 2), round(bottom - y, 2)]


def decode_yolox(output, scale, width, height, threshold=0.4, nms=0.45):
    """Decode the OpenCV Zoo YOLOX-S 640x640 raw head, then classwise NMS.

    Tensor shape is [1, 8400, 85]: xy offsets, log width/height, objectness,
    and 80 class probabilities. Coordinates are returned in original pixels.
    """
    import numpy as np

    rows = np.asarray(output, dtype=np.float32)
    if rows.ndim == 3 and rows.shape[0] == 1:
        rows = rows[0]
    if rows.shape != (8400, 85):
        raise ValueError(f"Unsupported YOLOX tensor shape {rows.shape}; expected (1, 8400, 85)")
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("Invalid object detector resize scale")
    classes = np.argmax(rows[:, 5:], axis=1)
    scores = rows[:, 4] * rows[np.arange(len(rows)), classes + 5]
    candidates = np.flatnonzero((scores >= threshold) & np.isfinite(scores))
    # Guard malformed/custom models from producing an expensive all-box NMS.
    candidates = candidates[np.argsort(scores[candidates])[::-1]][:2000]
    boxes = []
    for i in candidates:
        index = int(i)
        if index < 6400:
            stride, side, local = 8, 80, index
        elif index < 8000:
            stride, side, local = 16, 40, index - 6400
        else:
            stride, side, local = 32, 20, index - 8000
        row = rows[index]
        if not np.isfinite(row[:4]).all():
            continue
        center_x = (float(row[0]) + local % side) * stride
        center_y = (float(row[1]) + local // side) * stride
        box_w = math.exp(max(-15.0, min(15.0, float(row[2])))) * stride
        box_h = math.exp(max(-15.0, min(15.0, float(row[3])))) * stride
        bbox = _clipped_box(
            [(center_x - box_w / 2) / scale, (center_y - box_h / 2) / scale,
             box_w / scale, box_h / scale], width, height,
        )
        if bbox is not None:
            boxes.append({"label": COCO_LABELS[int(classes[index])],
                          "confidence": round(float(scores[index]), 6), "bbox": bbox})
    selected = []
    for candidate in boxes:
        x, y, w, h = candidate["bbox"]
        suppressed = False
        for kept in selected:
            if candidate["label"] != kept["label"]:
                continue
            a, b, c, d = kept["bbox"]
            intersection = max(0.0, min(x + w, a + c) - max(x, a)) * max(
                0.0, min(y + h, b + d) - max(y, b))
            union = w * h + c * d - intersection
            if union > 0 and intersection / union > nms:
                suppressed = True
                break
        if not suppressed:
            selected.append(candidate)
        if len(selected) >= 300:
            break
    return selected


class Analyzer:
    """Serialized inference keeps OpenCV mutable networks safe across workers."""

    def __init__(self, store):
        self.store = store
        self._lock = threading.RLock()
        self._cv = None
        self._np = None
        self._runtime_error = ""
        self._runtime_checked = False
        self._cache = {}
        self._load_errors = {}

    def _runtime(self):
        if not self._runtime_checked:
            self._runtime_checked = True
            try:
                self._np = importlib.import_module("numpy")
                self._cv = importlib.import_module("cv2")
                # Avoid multiplying the job pool by OpenCV's full CPU thread pool.
                if hasattr(self._cv, "setNumThreads"):
                    self._cv.setNumThreads(1)
            except Exception as exc:
                self._runtime_error = f"OpenCV/NumPy import failed: {type(exc).__name__}: {exc}"
                self._cv = None
                self._np = None
        return self._cv is not None and self._np is not None

    def _paths(self):
        return {
            key: str(Path(self.store.setting(key) or self.store.root / "models" / filename)
                     .expanduser().resolve())
            for key, filename in DEFAULT_FILES.items()
        }

    def _load(self, name, path):
        target = Path(path)
        if not target.is_file():
            raise RecognitionUnavailable(f"Model file not found: {target}")
        stat = target.stat()
        if stat.st_size < 1024:
            raise RecognitionUnavailable(f"Model is too small; it may be a Git LFS pointer: {target}")
        key = (name, str(target), stat.st_mtime_ns, stat.st_size)
        if key in self._cache:
            return self._cache[key]
        if key in self._load_errors:
            raise RecognitionUnavailable(self._load_errors[key])
        cv = self._cv
        try:
            if name == "faces":
                factory = getattr(cv, "FaceDetectorYN_create", None)
                if factory is None and hasattr(cv, "FaceDetectorYN"):
                    factory = cv.FaceDetectorYN.create
                if factory is None:
                    raise RuntimeError("OpenCV build lacks FaceDetectorYN")
                engine = factory(str(target), "", (320, 320), 0.8, 0.3, 5000)
            elif name == "face_matching":
                factory = getattr(cv, "FaceRecognizerSF_create", None)
                if factory is None and hasattr(cv, "FaceRecognizerSF"):
                    factory = cv.FaceRecognizerSF.create
                if factory is None:
                    raise RuntimeError("OpenCV build lacks FaceRecognizerSF")
                engine = factory(str(target), "")
            else:
                engine = cv.dnn.readNetFromONNX(str(target))
                engine.setPreferableBackend(cv.dnn.DNN_BACKEND_OPENCV)
                engine.setPreferableTarget(cv.dnn.DNN_TARGET_CPU)
            # Old networks are discarded after a path/mtime change.
            self._cache = {k: v for k, v in self._cache.items() if k[0] != name}
            self._cache[key] = engine
            return engine
        except Exception as exc:
            message = f"Cannot load {name} model: {type(exc).__name__}: {exc}"
            self._load_errors[key] = message
            raise RecognitionUnavailable(message) from exc

    def capabilities(self):
        with self._lock:
            available = self._runtime()
            paths = self._paths()
            result = {
                "opencv": {"available": available,
                           "version": getattr(self._cv, "__version__", None),
                           "error": self._runtime_error},
                "model_paths": paths,
                "object_labels": list(COCO_LABELS),
                "face_matching_policy": "Suggestions against consented enrolled references only",
            }
            for name, setting in (("faces", "yunet_path"), ("face_matching", "sface_path"),
                                  ("objects", "object_model_path")):
                entry = {"available": False, "error": "", "path": paths[setting]}
                if not available:
                    entry["error"] = self._runtime_error
                else:
                    try:
                        self._load(name, paths[setting])
                        entry["available"] = True
                    except (RecognitionUnavailable, OSError) as exc:
                        entry["error"] = str(exc)
                result[name] = entry
            if not result["faces"]["available"] and result["face_matching"]["available"]:
                result["face_matching"]["available"] = False
                result["face_matching"]["error"] = "Face matching also requires a working YuNet detector"
            return result

    def _image(self, image_id):
        with self.store.connection() as db:
            row = db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()
        if row is None:
            raise ValueError("Image not found")
        return dict(row)

    def _pixels(self, image):
        from PIL import Image, ImageOps
        path = self.store.image_path(image)
        with Image.open(path) as opened:
            opened.load()
            rgb = ImageOps.exif_transpose(opened).convert("RGB")
            return self._np.ascontiguousarray(self._np.asarray(rgb)[:, :, ::-1])

    def _detect_faces(self, pixels, engine):
        cv, np = self._cv, self._np
        height, width = pixels.shape[:2]
        ratio = min(320 / width, 320 / height)
        rw, rh = max(1, int(round(width * ratio))), max(1, int(round(height * ratio)))
        padded = np.zeros((320, 320, 3), dtype=np.uint8)
        padded[:rh, :rw] = cv.resize(pixels, (rw, rh), interpolation=cv.INTER_AREA)
        engine.setInputSize((320, 320))
        _, detections = engine.detect(padded)
        if detections is None:
            return []
        sx, sy = width / rw, height / rh
        faces = []
        for detection in detections:
            raw = np.asarray(detection, dtype=np.float32).reshape(-1)
            if len(raw) < 15 or not np.isfinite(raw).all():
                continue
            bbox = _clipped_box([raw[0] * sx, raw[1] * sy, raw[2] * sx, raw[3] * sy],
                                width, height)
            if bbox is None:
                continue
            landmarks = [[round(float(raw[i]) * sx, 3), round(float(raw[i + 1]) * sy, 3)]
                         for i in range(4, 14, 2)]
            faces.append({"bbox": bbox, "confidence": round(float(raw[14]), 6),
                          "landmarks": landmarks})
        # Stable spatial indexes make choosing a face in a group photo predictable.
        faces.sort(key=lambda face: (face["bbox"][0], face["bbox"][1]))
        return faces

    def _detect_objects(self, pixels, engine):
        cv, np = self._cv, self._np
        height, width = pixels.shape[:2]
        scale = min(640 / width, 640 / height)
        rw, rh = max(1, int(width * scale)), max(1, int(height * scale))
        padded = np.full((640, 640, 3), 114.0, dtype=np.float32)
        rgb = cv.cvtColor(pixels, cv.COLOR_BGR2RGB)
        padded[:rh, :rw] = cv.resize(rgb, (rw, rh), interpolation=cv.INTER_LINEAR)
        blob = np.ascontiguousarray(padded.transpose(2, 0, 1)[None, ...])
        engine.setInput(blob)
        output = engine.forward()
        threshold = max(0.01, min(0.99, float(self.store.setting("object_threshold", 0.4))))
        return decode_yolox(output, scale, width, height, threshold)

    def _embedding(self, pixels, face):
        recognizer = self._load("face_matching", self._paths()["sface_path"])
        landmarks = face.get("landmarks", [])
        if len(landmarks) != 5:
            raise ValueError("This face lacks the five landmarks required for SFace")
        row = self._np.array(face["bbox"] + [v for pair in landmarks for v in pair] +
                             [float(face.get("confidence", 1.0))], dtype=self._np.float32)
        aligned = recognizer.alignCrop(pixels, row)
        embedding = recognizer.feature(aligned).reshape(-1).astype(float).tolist()
        # Validate before persisting an embedding that all subsequent matches use.
        cosine_similarity(embedding, embedding)
        return embedding

    def analyze(self, image_id):
        with self._lock:
            image = self._image(image_id)
            capabilities = self.capabilities()
            errors, completed, failed = [], [], []
            faces = _json(image.get("faces"), [])
            objects = _json(image.get("objects"), [])
            pixels = None
            if any(capabilities[name]["available"] for name in ("faces", "objects")):
                try:
                    pixels = self._pixels(image)
                except Exception as exc:
                    message = f"Image decoding failed: {type(exc).__name__}: {exc}"
                    self._save_analysis(image_id, faces, objects, "error", message)
                    self.store.log("ERROR", message, image.get("job_id"))
                    return {"image_id": image_id, "status": "error", "error": message,
                            "faces": faces, "objects": objects, "engines": {}}
            for name, path_key in (("faces", "yunet_path"), ("objects", "object_model_path")):
                if not capabilities[name]["available"]:
                    errors.append(f"{name}: {capabilities[name]['error']}")
                    continue
                try:
                    engine = self._load(name, capabilities["model_paths"][path_key])
                    if name == "faces":
                        faces = self._detect_faces(pixels, engine)
                    else:
                        objects = self._detect_objects(pixels, engine)
                    completed.append(name)
                except Exception as exc:
                    failed.append(name)
                    errors.append(f"{name}: {type(exc).__name__}: {exc}")
            if len(completed) == 2:
                status = "done"
            elif completed:
                status = "partial"
            elif failed:
                status = "error"
            else:
                status = "unavailable"
            error = "; ".join(errors)
            self._save_analysis(image_id, faces, objects, status, error)
            matches = []
            matching_state = "unavailable" if not capabilities["face_matching"]["available"] else "not_needed"
            if "faces" in completed and capabilities["face_matching"]["available"]:
                try:
                    matches = self._match_locked(image_id, pixels, faces)
                    matching_state = "done"
                except Exception as exc:
                    error = "; ".join(filter(None, [error, f"face matching: {type(exc).__name__}: {exc}"]))
                    status = "partial"
                    matching_state = "error"
                    self._save_analysis(image_id, faces, objects, status, error)
            elif "faces" in completed:
                with self.store.connection() as db:
                    if not faces:
                        db.execute("DELETE FROM face_matches WHERE image_id=? AND status='suggested'", (image_id,))
                    has_refs = db.execute("SELECT 1 FROM face_refs r JOIN models m ON m.id=r.model_id "
                                          "WHERE m.consent=1 LIMIT 1").fetchone() is not None
                if faces and has_refs:
                    error = "; ".join(filter(None, [error, "face matching: " +
                                                   capabilities["face_matching"]["error"]]))
                    status = "partial"
                    self._save_analysis(image_id, faces, objects, status, error)
            level = "INFO" if status == "done" else ("ERROR" if status == "error" else "WARNING")
            self.store.log(level, f"Image {image_id} analysis {status}: {len(faces)} stored faces, "
                           f"{len(objects)} stored objects", image.get("job_id"), error or None)
            return {"image_id": image_id, "status": status, "error": error, "faces": faces,
                    "objects": objects, "matches": matches,
                    "engines": {**{name: "done" if name in completed else
                                   ("error" if name in failed else "unavailable")
                                   for name in ("faces", "objects")},
                                "face_matching": matching_state}}

    def _save_analysis(self, image_id, faces, objects, status, error):
        # Manual tags are deliberately untouched. Search also indexes object labels.
        with self.store.connection() as db:
            db.execute("UPDATE images SET faces=?,objects=?,analysis_status=?,analysis_error=? WHERE id=?",
                       (json.dumps(faces), json.dumps(objects), status, error[:4000], image_id))

    def enroll(self, model_id, image_id, face_index=0, *, expected_face_key=None,
               require_single_face=False, prevent_conflicting_reference=False,
               confirm_identity=False, reference_upload=None):
        """Enroll a fresh crop, optionally guarded by a durable upload intent.

        Ordinary manual enrollment retains its existing defaults. Trusted
        uploads provide an exact geometry key and a private attempt token so
        a revoked or superseded request cannot finish after inference.
        """
        from .enrollment import face_key, mark_reference_enrolled
        with self._lock:
            if isinstance(face_index, bool) or not isinstance(face_index, int) or face_index < 0:
                raise ValueError("face_index must be a non-negative integer")
            if expected_face_key is not None and (not isinstance(expected_face_key, str) or len(expected_face_key) != 64):
                raise ValueError("A current face geometry key is required")
            if reference_upload is not None:
                if (not isinstance(reference_upload, tuple) or len(reference_upload) != 2 or
                        isinstance(reference_upload[0], bool) or not isinstance(reference_upload[0], int) or
                        reference_upload[0] < 1 or not isinstance(reference_upload[1], str) or
                        not reference_upload[1] or expected_face_key is None):
                    raise ValueError("A current reference-upload attempt is required")
            with self.store.connection() as db:
                model = db.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
            if model is None:
                raise ValueError("Model not found")
            if not model["consent"]:
                raise ValueError("Record consent before enrolling a face reference")
            caps = self.capabilities()
            if not caps["face_matching"]["available"]:
                raise RecognitionUnavailable(caps["face_matching"]["error"])
            image = self._image(image_id)
            pixels = self._pixels(image)
            faces = self._detect_faces(pixels, self._load("faces", caps["model_paths"]["yunet_path"]))
            if require_single_face and len(faces) != 1:
                raise ValueError("The photo no longer has exactly one face; retry and select the model's face")
            if face_index >= len(faces):
                raise ValueError(f"Face {face_index} does not exist; detected {len(faces)} faces")
            if expected_face_key is not None and face_key(faces[face_index]) != expected_face_key:
                raise ValueError("The selected face changed; retry analysis before enrolling it")
            embedding = self._embedding(pixels, faces[face_index])
            with self.store.connection() as db:
                # Recheck inside the write transaction in case consent changed during inference.
                db.execute("BEGIN IMMEDIATE")
                model = db.execute("SELECT consent FROM models WHERE id=?", (model_id,)).fetchone()
                if model is None or not model["consent"]:
                    raise ValueError("Consent is required for this reference")
                if expected_face_key is not None:
                    current_image = db.execute("SELECT pixel_hash FROM images WHERE id=?", (image_id,)).fetchone()
                    if current_image is None or current_image["pixel_hash"] != image["pixel_hash"]:
                        raise ValueError("The source photo changed or was removed; upload it again")
                if reference_upload is not None:
                    intent = db.execute(
                        "SELECT id FROM reference_uploads WHERE id=? AND request_token=? AND model_id=? "
                        "AND image_id=? AND status='processing'", (*reference_upload, model_id, image_id)).fetchone()
                    if intent is None:
                        raise ValueError("The reference-upload request was revoked or replaced")
                if prevent_conflicting_reference:
                    competing = db.execute(
                        "SELECT 1 FROM face_refs WHERE image_id=? AND face_index=? AND model_id<>? "
                        "UNION ALL SELECT 1 FROM face_matches WHERE image_id=? AND face_index=? "
                        "AND model_id<>? AND status='confirmed' LIMIT 1",
                        (image_id, face_index, model_id, image_id, face_index, model_id)).fetchone()
                    if competing:
                        raise ValueError("This face is already approved for a different model")
                now = time.time()
                db.execute("INSERT INTO face_refs(model_id,image_id,face_index,embedding,created_at) "
                           "VALUES(?,?,?,?,?) ON CONFLICT(model_id,image_id,face_index) DO UPDATE SET "
                           "embedding=excluded.embedding,created_at=excluded.created_at",
                           (model_id, image_id, face_index, json.dumps(embedding), now))
                db.execute("UPDATE images SET faces=? WHERE id=?", (json.dumps(faces), image_id))
                row = db.execute("SELECT id FROM face_refs WHERE model_id=? AND image_id=? AND face_index=?",
                                 (model_id, image_id, face_index)).fetchone()
                if confirm_identity:
                    db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) VALUES(?,?,?,1.0,'confirmed') "
                               "ON CONFLICT(image_id,face_index,model_id) DO UPDATE SET score=excluded.score,status='confirmed'",
                               (image_id, face_index, model_id))
                    db.execute("UPDATE face_matches SET status='rejected' WHERE image_id=? AND face_index=? "
                               "AND model_id<>? AND status='suggested'", (image_id, face_index, model_id))
                if reference_upload is not None:
                    db.execute("UPDATE reference_uploads SET status='enrolled',face_index=?,face_key=?,faces_json=?,"
                               "reference_id=?,error='',updated_at=? WHERE id=? AND request_token=? AND status='processing'",
                               (face_index, expected_face_key, json.dumps(faces), row["id"], now, *reference_upload))
                mark_reference_enrolled(db, model_id, image_id, face_index, faces[face_index])
            self.store.log("INFO", f"Enrolled face reference {row['id']} for model {model_id}")
            return {"id": row["id"], "model_id": model_id, "image_id": image_id,
                    "face_index": face_index, "faces": faces}

    def _match_locked(self, image_id, pixels, faces):
        from .enrollment import EnrollmentQueue, recognizer_key
        engine_key = recognizer_key(self.store)
        with self.store.connection() as db:
            refs = [dict(row) for row in db.execute(
                "SELECT r.*,m.name FROM face_refs r JOIN models m ON m.id=r.model_id "
                "WHERE m.consent=1 ORDER BY r.id")]
        threshold = max(-1.0, min(1.0, float(self.store.setting("face_threshold", 0.5))))
        suggestions, embeddings = [], {}
        for face_index, face in enumerate(faces):
            if not refs:
                break
            embedding = self._embedding(pixels, face)
            embeddings[face_index] = embedding
            scores = {}
            for ref in refs:
                try:
                    score = cosine_similarity(embedding, _json(ref["embedding"], []))
                except (TypeError, ValueError):
                    continue
                if score >= threshold and (ref["model_id"] not in scores or score > scores[ref["model_id"]][0]):
                    scores[ref["model_id"]] = (score, ref["name"])
            for model_id, (score, name) in sorted(scores.items(), key=lambda item: item[1][0], reverse=True):
                suggestions.append({"image_id": image_id, "face_index": face_index,
                                    "model_id": model_id, "model_name": name,
                                    "score": round(score, 6), "status": "suggested"})
        with self.store.connection() as db:
            # Recompute machine suggestions while retaining all explicit user decisions.
            db.execute("DELETE FROM face_matches WHERE image_id=? AND status='suggested'", (image_id,))
            for suggestion in suggestions:
                consent = db.execute("SELECT consent FROM models WHERE id=?", (suggestion["model_id"],)).fetchone()
                if consent is None or not consent["consent"]:
                    continue
                db.execute("INSERT INTO face_matches(image_id,face_index,model_id,score,status) "
                           "VALUES(?,?,?,?, 'suggested') ON CONFLICT(image_id,face_index,model_id) "
                           "DO NOTHING", (image_id, suggestion["face_index"], suggestion["model_id"],
                                          suggestion["score"]))
            matches = [dict(row) for row in db.execute(
                "SELECT fm.*,m.name AS model_name FROM face_matches fm JOIN models m ON m.id=fm.model_id "
                "WHERE fm.image_id=? AND m.consent=1 ORDER BY fm.face_index,fm.score DESC", (image_id,))]
        EnrollmentQueue(self.store).record(image_id, faces, embeddings, engine_key)
        return matches

    def match(self, image_id):
        with self._lock:
            caps = self.capabilities()
            if not caps["face_matching"]["available"]:
                raise RecognitionUnavailable(caps["face_matching"]["error"])
            image = self._image(image_id)
            pixels = self._pixels(image)
            faces = self._detect_faces(pixels, self._load("faces", caps["model_paths"]["yunet_path"]))
            with self.store.connection() as db:
                db.execute("UPDATE images SET faces=? WHERE id=?", (json.dumps(faces), image_id))
            return self._match_locked(image_id, pixels, faces)

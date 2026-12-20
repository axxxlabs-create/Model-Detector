"""Decode, filter, normalize and atomically catalog downloaded image bytes."""
from __future__ import annotations

from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import struct
import time
import threading
import uuid
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

from .collections import add_to_collection

MAX_PIXELS = 40_000_000
_DECODE_GATE = threading.BoundedSemaphore(2)


class MediaError(ValueError):
    """A download could not be decoded as a safe supported image."""


def _enable_optional_codecs():
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except (ImportError, OSError):
        pass


def _counter(db, job_id, name):
    if job_id is not None:
        # name is selected by internal callers, never a user-supplied identifier.
        assert name in ("downloaded", "duplicates", "filtered")
        db.execute("UPDATE jobs SET " + name + "=" + name + "+1, updated_at=? WHERE id=?", (time.time(), job_id))


def _filtered(store, reason, job_id):
    if job_id is not None:
        with store.connection() as db:
            _counter(db, job_id, "filtered")
    return {"status": "filtered", "image_id": None, "reason": reason}


def _dhash(image):
    resized = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = resized.tobytes()
    value = 0
    for y in range(8):
        for x in range(8):
            value = (value << 1) | int(pixels[y * 9 + x] > pixels[y * 9 + x + 1])
    return f"{value:016x}"


def _atomic_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".part")
    try:
        with open(temporary, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def looks_like_image(data):
    """Probe a header only; full decoding and limits remain in ingest_bytes."""
    _enable_optional_codecs()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)):
                return True
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return True  # Recognized image; ingest will reject it with a useful reason.
    except (UnidentifiedImageError, OSError, ValueError):
        return False


def ingest_bytes(store, data, title="", source_url="", page_url="", job_id=None, config=None, model_id=None, *, expected_model_created_at=None):
    """Decode and catalog media, optionally attaching it to a model collection.

    Saved/duplicate results include collection_added and collection_model_id.
    Tags are generated after the transaction commits, and collection membership
    alone never asserts a face identity.
    """
    if model_id is not None and (isinstance(model_id, bool) or not isinstance(model_id, int) or not 1 <= model_id < 2**63):
        raise MediaError("model_id must be a positive integer")
    with _DECODE_GATE:
        result = _ingest_bytes(store, data, title, source_url, page_url, job_id, config, model_id, expected_model_created_at=expected_model_created_at)
    if result["status"] == "saved":
        try:
            # Lazy import keeps storage/recognition dependencies acyclic. The
            # image transaction has committed before tagging opens its own one.
            from .tagging import Tagger
            Tagger(store).retag_image(result["image_id"])
        except Exception as exc:
            result["tagging_error"] = str(exc)[:500]
            try:
                store.log("WARNING", f"Auto-tagging failed for image {result['image_id']}; image remains saved",
                          job_id=job_id, details=str(exc))
            except Exception:
                pass  # A secondary logging failure cannot undo a saved image.
    return result


def _ingest_bytes(store, data, title="", source_url="", page_url="", job_id=None, config=None, model_id=None, *, expected_model_created_at=None):
    """Save a validated image; return saved/duplicate/filtered and its catalog ID.

    The input's extension and HTTP Content-Type are not trusted. The decoded
    first frame is oriented, stripped of metadata, and saved as JPEG or PNG.
    Exact original-byte and normalized-pixel duplicates share a single image.
    Near duplicates are retained and marked for review, never deleted.
    """
    config = config or {}
    metadata = " ".join((str(title), str(source_url), str(page_url))).casefold()
    included = [str(term).strip().casefold() for term in config.get("include_terms", []) if str(term).strip()]
    excluded = [str(term).strip().casefold() for term in config.get("exclude_terms", []) if str(term).strip()]
    if (included and not any(term in metadata for term in included)) or any(term in metadata for term in excluded):
        return _filtered(store, "Image metadata does not match include/exclude terms", job_id)
    max_bytes = min(int(config.get("max_bytes", 20 * 1024 * 1024)), 50 * 1024 * 1024)
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise MediaError("Empty image download")
    if len(data) > max_bytes:
        return _filtered(store, "Image exceeds configured byte limit", job_id)
    signature = bytes(data[:256]).lstrip().lower()
    if signature.startswith((b"<!doctype html", b"<html", b"<?xml", b"<svg", b"{", b"[")):
        raise MediaError("Download is HTML, JSON, XML or SVG rather than a supported raster image")
    original_sha = hashlib.sha256(data).hexdigest()
    _enable_optional_codecs()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                original_format = (source.format or "").upper()
                width, height = source.size
                if width < 1 or height < 1 or width * height > MAX_PIXELS:
                    return _filtered(store, "Image exceeds 40 megapixel decode limit", job_id)
                allowed = {str(x).upper() for x in config.get("formats", ["JPEG", "PNG", "WEBP", "GIF", "AVIF", "HEIF", "BMP", "TIFF"])}
                if original_format == "HEIC":
                    original_format = "HEIF"
                if original_format not in allowed:
                    return _filtered(store, "Decoded image format " + original_format + " is excluded", job_id)
                source.seek(0)
                source.load()
                image = ImageOps.exif_transpose(source).convert("RGBA")
                # convert() may carry source info including EXIF/ICC. Pixels alone
                # are used for output, so source metadata cannot leak into files.
                image.info.clear()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise MediaError("Cannot decode downloaded image (unsupported codec, corrupt or oversized data): " + str(exc)) from exc
    width, height = image.size
    if width < int(config.get("min_width", 0)) or height < int(config.get("min_height", 0)):
        return _filtered(store, "Image is smaller than the minimum dimensions", job_id)
    pixel_digest = hashlib.sha256(struct.pack(">II", width, height))
    pixel_digest.update(image.tobytes())
    pixel_hash = pixel_digest.hexdigest()
    dhash = _dhash(image)
    output = BytesIO()
    alpha = image.getchannel("A")
    if alpha.getextrema() != (255, 255):
        image.save(output, format="PNG", optimize=True)
        extension, mime = ".png", "image/png"
    else:
        image.convert("RGB").save(output, format="JPEG", quality=95, subsampling=0)
        extension, mime = ".jpg", "image/jpeg"
    content = output.getvalue()
    del alpha
    thumb = image
    thumb.thumbnail((420, 420), Image.Resampling.LANCZOS)
    background = Image.new("RGB", thumb.size, (32, 32, 38))
    background.paste(thumb, mask=thumb.getchannel("A"))
    thumb_data = BytesIO()
    background.save(thumb_data, format="JPEG", quality=85, optimize=True)
    rel_path = "media/" + pixel_hash[:2] + "/" + pixel_hash + extension
    rel_thumb = "thumbs/" + pixel_hash[:2] + "/" + pixel_hash + ".jpg"
    now = time.time()
    with store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        job = None
        if job_id is not None:
            job = db.execute("SELECT downloaded,status,model_id FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not job:
                return {"status": "filtered", "image_id": None, "reason": "Job no longer exists"}
        collection_model_id = model_id if model_id is not None else (job["model_id"] if job else None)
        if model_id is not None and job and job["model_id"] is not None and job["model_id"] != model_id:
            raise MediaError("The job is linked to a different model collection")
        if collection_model_id is not None:
            model = db.execute("SELECT created_at FROM models WHERE id=?", (collection_model_id,)).fetchone()
            if model is None:
                raise MediaError("Model not found")
            if expected_model_created_at is not None and model["created_at"] != expected_model_created_at:
                raise MediaError("The selected model was replaced during upload; reopen the model form")
        collection_source = "job" if job_id is not None else "upload"
        existing = db.execute("SELECT id FROM images WHERE sha256=? OR pixel_hash=? LIMIT 1", (original_sha, pixel_hash)).fetchone()
        if existing:
            image_id = existing["id"]
            if job_id is not None:
                db.execute("INSERT OR IGNORE INTO job_images(job_id,image_id) VALUES(?,?)", (job_id, image_id))
            if source_url:
                db.execute("INSERT OR IGNORE INTO image_sources(image_id,job_id,url,page_url,title) VALUES(?,?,?,?,?)",
                           (image_id, job_id, str(source_url)[:8192], str(page_url)[:8192], str(title)[:2000]))
            collection_added = (add_to_collection(db, collection_model_id, image_id, collection_source)
                                if collection_model_id is not None else False)
            _counter(db, job_id, "duplicates")
            return {"status": "duplicate", "image_id": image_id, "reason": "Identical bytes or decoded pixels already cataloged",
                    "collection_added": collection_added, "collection_model_id": collection_model_id}
        if job_id is not None:
            if job["status"] == "cancelled":
                return {"status": "filtered", "image_id": None, "reason": "Job cancelled"}
            if job["downloaded"] >= int(config.get("max_images", 200)):
                _counter(db, job_id, "filtered")
                return {"status": "filtered", "image_id": None, "reason": "Job image limit reached"}
        distance = max(0, min(16, int(config.get("near_duplicate_distance", 4))))
        duplicate_of = None
        # Same-aspect images are compared to reduce solid-color false positives.
        # Distance zero disables near-duplicate annotation (exact dedupe remains).
        if distance:
            best = distance + 1
            for old in db.execute("SELECT id,dhash,width,height FROM images WHERE dhash IS NOT NULL ORDER BY id"):
                if not old["width"] or not old["height"]:
                    continue
                if abs((width / height) / (old["width"] / old["height"]) - 1) > 0.08:
                    continue
                delta = (int(dhash, 16) ^ int(old["dhash"], 16)).bit_count()
                if delta < best:
                    best, duplicate_of = delta, old["id"]
        _atomic_bytes(store.root / rel_path, content)
        _atomic_bytes(store.root / rel_thumb, thumb_data.getvalue())
        cursor = db.execute("""INSERT INTO images(sha256,pixel_hash,dhash,path,thumb_path,title,source_url,page_url,mime,width,height,bytes,created_at,job_id,duplicate_of)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (original_sha, pixel_hash, dhash, rel_path, rel_thumb, str(title)[:2000],
                             str(source_url)[:8192], str(page_url)[:8192], mime, width, height,
                             len(content), now, job_id, duplicate_of))
        image_id = cursor.lastrowid
        if job_id is not None:
            db.execute("INSERT OR IGNORE INTO job_images(job_id,image_id) VALUES(?,?)", (job_id, image_id))
        if source_url:
            db.execute("INSERT OR IGNORE INTO image_sources(image_id,job_id,url,page_url,title) VALUES(?,?,?,?,?)",
                       (image_id, job_id, str(source_url)[:8192], str(page_url)[:8192], str(title)[:2000]))
        collection_added = (add_to_collection(db, collection_model_id, image_id, collection_source)
                            if collection_model_id is not None else False)
        _counter(db, job_id, "downloaded")
    return {"status": "saved", "image_id": image_id, "reason": "Image validated and saved", "mime": mime,
            "width": width, "height": height, "duplicate_of": duplicate_of,
            "collection_added": collection_added, "collection_model_id": collection_model_id}

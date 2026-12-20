"""Deterministic, explainable tags derived from detections and confirmed links.

Manual tags, detector output, and model association records are inputs. Generated
tags are never inputs, preventing a model/image feedback loop. No traits of a
person are inferred from faces, filenames, or objects in the same photograph.
"""

from __future__ import annotations

from collections import Counter
import copy
import json
import math
import re
import threading
import time
import unicodedata

from .recognition import COCO_LABELS


DEFAULT_SETTINGS = {
    "enabled": True,
    "min_confidence": 0.5,
    "model_min_images": 2,
    "model_min_fraction": 0.3,
    "inherit_model_tags": True,
}

_FOOD = ["banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake"]
DEFAULT_RULES = [
    {"id": "person-with-bicycle", "name": "Person with bicycle", "enabled": True,
     "all_objects": ["person", "bicycle"], "any_objects": [], "min_faces": 0,
     "model_tags": [], "emit_tags": ["context:person-with-bicycle"]},
    {"id": "table-with-food", "name": "Table with food", "enabled": True,
     "all_objects": ["dining table"], "any_objects": _FOOD, "min_faces": 0,
     "model_tags": [], "emit_tags": ["context:table-with-food"]},
]

_GROUPS = {
    "people": ["person"],
    "vehicle": ["bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat"],
    "street-fixture": ["traffic light", "fire hydrant", "stop sign", "parking meter"],
    "animal": ["bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe"],
    "accessory": ["backpack", "umbrella", "handbag", "tie", "suitcase"],
    "sports-equipment": ["frisbee", "skis", "snowboard", "sports ball", "kite", "baseball bat",
                         "baseball glove", "skateboard", "surfboard", "tennis racket"],
    "tableware": ["bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl"],
    "food": _FOOD,
    "furniture": ["bench", "chair", "couch", "bed", "dining table"],
    "plant": ["potted plant"],
    "bathroom-fixture": ["toilet", "sink"],
    "electronics": ["tv", "laptop", "mouse", "remote", "keyboard", "cell phone"],
    "appliance": ["microwave", "oven", "toaster", "refrigerator", "hair drier"],
    "household-item": ["book", "clock", "vase", "scissors", "teddy bear", "toothbrush"],
}
OBJECT_CATEGORIES = {label: category for category, labels in _GROUPS.items() for label in labels}
_KNOWN_LABELS = frozenset(COCO_LABELS)
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()
MAX_TAGS = 100


def _decoded(value, default):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return copy.deepcopy(default)
    return value if value is not None else copy.deepcopy(default)


def _manual_tags(value):
    values = _decoded(value, [])
    return [tag for tag in values if isinstance(tag, str)] if isinstance(values, list) else []


def _match_text(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def slug(value):
    value = _match_text(value)
    result = "".join(character if character.isalnum() else "-" for character in value)
    return re.sub(r"-+", "-", result).strip("-")


def _emit_tag(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 80:
        raise ValueError("Emitted tags must be nonempty strings of at most 80 characters")
    if any(unicodedata.category(ch).startswith("C") for ch in value):
        raise ValueError("Emitted tags must not contain control characters")
    parts = [slug(part) for part in value.split(":")]
    if not all(parts) or len(parts) > 3:
        raise ValueError("Emitted tags must have nonempty tag/namespace segments")
    normalized = ":".join(parts)
    if len(normalized) > 80:
        raise ValueError("Emitted tags must be at most 80 characters after normalization")
    return normalized


def _number(value, low, high, label, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    if not math.isfinite(value) or not low <= value <= high or (integer and not isinstance(value, int)):
        raise ValueError(f"{label} must be {'an integer' if integer else 'a number'} from {low} to {high}")
    return int(value) if integer else float(value)


def _settings(update, base=None):
    if not isinstance(update, dict):
        raise ValueError("Tagging settings must be an object")
    unknown = set(update) - set(DEFAULT_SETTINGS)
    if unknown:
        raise ValueError("Unknown tagging settings: " + ", ".join(sorted(unknown)))
    result = dict(DEFAULT_SETTINGS if base is None else base)
    for key, value in update.items():
        if key in ("enabled", "inherit_model_tags"):
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be true or false")
            result[key] = value
        elif key == "model_min_images":
            result[key] = _number(value, 1, 100000, key, integer=True)
        else:
            result[key] = _number(value, 0, 1, key)
    return result


def _rules(values):
    if not isinstance(values, list) or len(values) > 50:
        raise ValueError("Rules must be an array containing at most 50 rules")
    allowed = {"id", "name", "enabled", "all_objects", "any_objects", "min_faces", "model_tags", "emit_tags"}
    result, ids = [], set()
    for value in values:
        if not isinstance(value, dict) or set(value) - allowed:
            raise ValueError("Every rule must be an object containing only supported fields")
        identifier = value.get("id", "")
        if not isinstance(identifier, str):
            raise ValueError("Rule ID must be a safe slug")
        identifier = identifier.strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,59}", identifier):
            raise ValueError("Rule ID must be a safe slug of 1–60 characters")
        if identifier in ids:
            raise ValueError("Rule IDs must be unique")
        ids.add(identifier)
        name = value.get("name", identifier)
        if not isinstance(name, str) or not name.strip() or len(name) > 120 or any(
                unicodedata.category(ch).startswith("C") for ch in name):
            raise ValueError("Rule name must be a nonempty string of at most 120 characters")
        enabled = value.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError("Rule enabled must be true or false")
        rule = {"id": identifier, "name": name.strip(), "enabled": enabled}
        for key in ("all_objects", "any_objects"):
            labels = value.get(key, [])
            if not isinstance(labels, list) or len(labels) > 80 or not all(isinstance(label, str) for label in labels):
                raise ValueError(f"{key} must be an array of up to 80 object labels")
            labels = sorted({_match_text(label) for label in labels})
            unknown = set(labels) - _KNOWN_LABELS
            if unknown:
                raise ValueError("Unknown detector labels: " + ", ".join(sorted(unknown)))
            rule[key] = labels
        rule["min_faces"] = _number(value.get("min_faces", 0), 0, 1000, "min_faces", integer=True)
        model_tags = value.get("model_tags", [])
        if not isinstance(model_tags, list) or len(model_tags) > 50 or any(
                not isinstance(tag, str) or not tag.strip() or len(tag) > 80 or
                any(unicodedata.category(ch).startswith("C") for ch in tag) for tag in model_tags):
            raise ValueError("model_tags must contain up to 50 nonempty manual tag strings of at most 80 characters")
        rule["model_tags"] = sorted({_match_text(tag) for tag in model_tags})
        emits = value.get("emit_tags", [])
        if not isinstance(emits, list) or not 1 <= len(emits) <= 20:
            raise ValueError("Each rule needs 1–20 emitted tags")
        rule["emit_tags"] = sorted({_emit_tag(tag) for tag in emits})
        if not (rule["all_objects"] or rule["any_objects"] or rule["min_faces"] or rule["model_tags"]):
            raise ValueError("Each rule needs at least one condition")
        result.append(rule)
    return sorted(result, key=lambda rule: rule["id"])


def _bbox_valid(value):
    return (isinstance(value, (list, tuple)) and len(value) == 4 and
            all(isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(number)
                for number in value) and value[2] > 0 and value[3] > 0)


def _qualified(detections, minimum, objects=False):
    detections = _decoded(detections, [])
    if not isinstance(detections, list):
        return []
    results = []
    for item in detections:
        if not isinstance(item, dict) or not _bbox_valid(item.get("bbox")):
            continue
        confidence = item.get("confidence")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(confidence):
            continue
        if not minimum <= confidence <= 1:
            continue
        if objects:
            label = item.get("label")
            if not isinstance(label, str):
                continue
            label = _match_text(label)
            if label not in _KNOWN_LABELS:
                continue
            results.append({"label": label, "confidence": float(confidence)})
        else:
            results.append({"confidence": float(confidence)})
    return results


def _object_evidence(image, minimum):
    objects = _qualified(image.get("objects"), minimum, objects=True)
    scores, counts = {}, Counter()
    for item in objects:
        label = item["label"]
        counts[label] += 1
        scores[label] = max(scores.get(label, 0), item["confidence"])
    evidence = {}
    for label in sorted(scores):
        evidence["object:" + slug(label)] = [{
            "kind": "object", "label": label, "confidence": round(scores[label], 6),
            "count": counts[label], "min_confidence": minimum,
            "reason": f"Detector labeled {label} at {scores[label]:.0%} confidence.",
        }]
    for category in sorted({OBJECT_CATEGORIES[label] for label in scores if label in OBJECT_CATEGORIES}):
        sources = sorted(label for label in scores if OBJECT_CATEGORIES.get(label) == category)
        evidence["category:" + category] = [{
            "kind": "category", "category": category, "objects": sources,
            "confidence": round(max(scores[label] for label in sources), 6),
            "reason": f"{', '.join(sources)} {'belongs' if len(sources) == 1 else 'belong'} to the {category} category.",
        }]
    return evidence, scores


class Tagger:
    def __init__(self, store):
        self.store = store
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(str(store.root.resolve()), threading.RLock())

    def configuration(self):
        with self._lock:
            settings = self.store.setting("tagging_settings", {})
            rules = self.store.setting("tagging_rules", copy.deepcopy(DEFAULT_RULES))
            return {"settings": _settings(settings), "rules": _rules(rules)}

    def _configuration(self, override=None):
        config = self.configuration()
        if override is None:
            return config
        if not isinstance(override, dict) or set(override) - {"settings", "rules"}:
            raise ValueError("Tagging configuration accepts only settings and rules")
        if "settings" in override:
            config["settings"] = _settings(override["settings"], config["settings"])
        if "rules" in override:
            config["rules"] = _rules(override["rules"])
        return config

    def configure(self, data):
        with self._lock:
            config = self._configuration(data)
            with self.store.connection() as db:
                for key, value in (("tagging_settings", config["settings"]), ("tagging_rules", config["rules"])):
                    db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                               (key, json.dumps(value, ensure_ascii=False, sort_keys=True)))
            return config

    def _associations(self, db, image):
        ids = {}
        if image.get("model_id") is not None:
            ids[image["model_id"]] = {"assigned"}
        for row in db.execute("SELECT DISTINCT model_id FROM face_matches WHERE image_id=? AND status='confirmed'",
                              (image["id"],)):
            ids.setdefault(row["model_id"], set()).add("confirmed")
        models = []
        for model_id in sorted(ids):
            row = db.execute("SELECT id,name,tags FROM models WHERE id=?", (model_id,)).fetchone()
            if row is not None:
                models.append({"id": row["id"], "name": row["name"], "tags": _manual_tags(row["tags"]),
                               "association": "+".join(sorted(ids[model_id]))})
        return models

    def _preview(self, image_id, config):
        with self.store.connection() as db:
            row = db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()
            if row is None:
                raise ValueError("Image not found")
            image = dict(row)
            models = self._associations(db, image)
        result = {"image_id": image_id, "manual_tags": _manual_tags(image.get("tags")),
                  "auto_tags": [], "evidence": {}}
        settings = config["settings"]
        if not settings["enabled"]:
            return result
        evidence, objects = _object_evidence(image, settings["min_confidence"])
        faces = _qualified(image.get("faces"), settings["min_confidence"])
        if faces:
            reason = {"kind": "faces", "count": len(faces), "min_confidence": settings["min_confidence"],
                      "reason": f"{len(faces)} detected {'face passed' if len(faces) == 1 else 'faces passed'} the confidence threshold."}
            evidence["content:face"] = [reason]
            if len(faces) > 1:
                evidence["content:multiple-faces"] = [dict(reason)]
        model_tags = set()
        for model in models:
            name_slug = slug(model["name"]) or f"model-{model['id']}"
            tag = "model:" + name_slug[:74]
            evidence.setdefault(tag, []).append({
                "kind": "model", "model_id": model["id"], "model_name": model["name"],
                "association": model["association"],
                "reason": f"Confirmed model {model['name']} is linked by {model['association']} association.",
            })
            model_tags.update(_match_text(tag) for tag in model["tags"])
            if settings["inherit_model_tags"]:
                for manual_tag in model["tags"]:
                    normalized = slug(manual_tag)
                    if not normalized:
                        continue
                    tag = "profile:" + normalized[:72]
                    evidence.setdefault(tag, []).append({
                        "kind": "model_tag", "model_id": model["id"], "model_name": model["name"],
                        "manual_tag": manual_tag,
                        "reason": f"Inherited manual tag {manual_tag} from confirmed model {model['name']}.",
                    })
        labels = set(objects)
        for rule in config["rules"]:
            if not rule["enabled"] or not set(rule["all_objects"]) <= labels:
                continue
            any_objects = set(rule["any_objects"]) & labels
            matched_model_tags = set(rule["model_tags"]) & model_tags
            if rule["any_objects"] and not any_objects:
                continue
            if rule["model_tags"] and not matched_model_tags:
                continue
            if rule["min_faces"] and len(faces) < rule["min_faces"]:
                continue
            matched_objects = sorted(set(rule["all_objects"]) | any_objects)
            descriptions = []
            if matched_objects:
                descriptions.append("objects " + ", ".join(matched_objects))
            if rule["min_faces"]:
                descriptions.append(f"{len(faces)} qualifying faces")
            if matched_model_tags:
                descriptions.append("manual model tags " + ", ".join(sorted(matched_model_tags)))
            reason = {"kind": "rule", "rule_id": rule["id"], "rule_name": rule["name"],
                      "objects": matched_objects, "face_count": len(faces),
                      "model_tags": sorted(matched_model_tags),
                      "reason": f"Rule {rule['name']} matched " + "; ".join(descriptions) + "."}
            for tag in rule["emit_tags"]:
                evidence.setdefault(tag, []).append(dict(reason))
        tags = sorted(evidence)[:MAX_TAGS]
        result["auto_tags"] = tags
        result["evidence"] = {tag: evidence[tag] for tag in tags}
        return result

    def preview(self, image_id, configuration=None):
        with self._lock:
            return self._preview(image_id, self._configuration(configuration))

    def retag_image(self, image_id, refresh_models=True):
        with self._lock:
            config = self.configuration()
            # Remember previous associations so removal also refreshes the old summary.
            old_ids = set()
            with self.store.connection() as db:
                row = db.execute("SELECT auto_tag_evidence FROM images WHERE id=?", (image_id,)).fetchone()
                if row:
                    previous = _decoded(row["auto_tag_evidence"], {})
                    if isinstance(previous, dict):
                        for reasons in previous.values():
                            if isinstance(reasons, list):
                                old_ids.update(reason["model_id"] for reason in reasons if isinstance(reason, dict) and
                                               isinstance(reason.get("model_id"), int))
            result = self._preview(image_id, config)
            with self.store.connection() as db:
                db.execute("UPDATE images SET auto_tags=?,auto_tag_evidence=?,auto_tagged_at=? WHERE id=?",
                           (json.dumps(result["auto_tags"], ensure_ascii=False),
                            json.dumps(result["evidence"], ensure_ascii=False, sort_keys=True), time.time(), image_id))
                row = db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()
                current_ids = {model["id"] for model in self._associations(db, dict(row))} if row else set()
            if refresh_models:
                self.retag_models(sorted(old_ids | current_ids))
            return result

    def retag_models(self, model_ids=None):
        with self._lock:
            config = self.configuration()
            settings = config["settings"]
            if model_ids is not None:
                if not isinstance(model_ids, (list, tuple, set)) or any(
                        type(model_id) is not int or model_id <= 0 for model_id in model_ids):
                    raise ValueError("model_ids must be a sequence of positive integers")
                ids = sorted(set(model_ids))
            else:
                with self.store.connection() as db:
                    ids = [row[0] for row in db.execute("SELECT id FROM models ORDER BY id")]
            reports = []
            for model_id in ids:
                with self.store.connection() as db:
                    model = db.execute("SELECT id,tags FROM models WHERE id=?", (model_id,)).fetchone()
                    if model is None:
                        continue
                    images = [dict(row) for row in db.execute(
                        "SELECT DISTINCT i.id,i.objects FROM images i WHERE i.model_id=? OR i.id IN "
                        "(SELECT image_id FROM face_matches WHERE model_id=? AND status='confirmed') ORDER BY i.id",
                        (model_id, model_id))]
                counts, sources = Counter(), {}
                if settings["enabled"]:
                    for image in images:
                        object_evidence, _ = _object_evidence(image, settings["min_confidence"])
                        for tag in object_evidence:
                            counts[tag] += 1
                            sources.setdefault(tag, []).append(image["id"])
                evidence = {}
                for tag in sorted(counts):
                    fraction = counts[tag] / len(images) if images else 0
                    if counts[tag] < settings["model_min_images"] or fraction + 1e-12 < settings["model_min_fraction"]:
                        continue
                    collection_tag = "collection:" + tag
                    label = tag.split(":", 1)[1].replace("-", " ")
                    evidence[collection_tag] = [{
                        "kind": "collection", "source_tag": tag, "image_count": counts[tag],
                        "total_images": len(images), "fraction": round(fraction, 6),
                        "image_ids": sources[tag][:100], "image_ids_truncated": len(sources[tag]) > 100,
                        "reason": f"{label} appears in {counts[tag]} of {len(images)} confirmed associated images ({fraction:.0%}).",
                    }]
                tags = sorted(evidence)[:MAX_TAGS]
                evidence = {tag: evidence[tag] for tag in tags}
                with self.store.connection() as db:
                    db.execute("UPDATE models SET auto_tags=?,auto_tag_evidence=?,auto_tagged_at=? WHERE id=?",
                               (json.dumps(tags), json.dumps(evidence, sort_keys=True), time.time(), model_id))
                reports.append({"model_id": model_id, "manual_tags": _manual_tags(model["tags"]),
                                "auto_tags": tags, "evidence": evidence, "total_images": len(images)})
            return {"models": reports, "processed": len(reports)}

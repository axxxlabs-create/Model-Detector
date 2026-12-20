"""Transparent relevance scoring over the local, decoded image catalog."""

import json
import math
import re
from urllib.parse import urlsplit


def tokens(text):
    return re.findall(r"[^\W_]+", str(text).casefold(), flags=re.UNICODE)


def decode(row):
    image = dict(row)
    fields = ["tags", "objects", "faces", "auto_tags"]
    fields.extend(field for field in ("phone_numbers", "email_addresses", "aliases", "social_accounts") if field in image)
    for field in fields:
        try:
            image[field] = json.loads(image.get(field) or "[]")
        except (ValueError, TypeError):
            image[field] = []
    try:
        image["auto_tag_evidence"] = json.loads(image.get("auto_tag_evidence") or "{}")
    except (ValueError, TypeError):
        image["auto_tag_evidence"] = {}
    return image


def relevance(image, query):
    """Return score, reasons, has_query_match; scores are ranking points, not probabilities."""
    wanted = set(tokens(query))
    title = set(tokens(image.get("title", "")))
    tags = set(tokens(" ".join(image.get("tags") or [])))
    auto_tags = set(tokens(" ".join(image.get("auto_tags") or [])))
    objects = {t for obj in image.get("objects", []) for t in tokens(obj.get("label", ""))}
    person = set(tokens(image.get("model_name", "")))
    source = set(tokens(urlsplit(image.get("page_url") or image.get("source_url") or "").hostname or ""))
    reasons, score, matches = [], 0.0, set()
    for label, words, weight in (("Title", title, 8), ("Tags", tags, 10),
                                  ("Automatic tags", auto_tags, 9),
                                  ("Objects", objects, 12), ("Model", person, 14),
                                  ("Source", source, 2)):
        overlap = wanted & words
        if overlap:
            score += len(overlap) * weight
            matches.update(overlap)
            reasons.append(f"{label}: {', '.join(sorted(overlap))}")
    if wanted:
        score += 20 * len(matches) / len(wanted)
        if str(query).strip().casefold() in str(image.get("title", "")).casefold():
            score += 10
    feedback = int(image.get("feedback", 0))
    score += 6 * feedback
    if feedback:
        reasons.append("Marked relevant" if feedback > 0 else "Marked less relevant")
    pixels = max(1, image.get("width", 0) * image.get("height", 0))
    score += min(3.0, math.log2(pixels) / 8)
    if image.get("duplicate_of"):
        score -= 4
        reasons.append("Possible visual duplicate")
    return round(score, 3), reasons, not wanted or bool(matches)

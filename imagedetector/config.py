"""Input validation shared by HTTP handlers and job creation."""

import math
import re
from urllib.parse import urlsplit


DEFAULT_JOB = {
    "workers": 3, "max_images": 200, "max_pages": 100, "max_depth": 1,
    "max_tasks": 3000, "min_width": 200, "min_height": 200,
    "max_bytes": 20 * 1024 * 1024, "formats": ["JPEG", "PNG", "WEBP", "GIF"],
    "include_terms": [], "exclude_terms": [], "allowed_domains": [], "blocked_domains": [],
    "per_host_delay": 2.0, "near_duplicate_distance": 4,
    "safesearch": "moderate", "follow_pages": True, "same_domain": True,
    "analyze": True, "seed_urls": [],
}


def text(value, name, limit=1000, required=False):
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")
    value = value.strip()
    if len(value) > limit or (required and not value):
        raise ValueError(f"{name} must contain {'1' if required else '0'}–{limit} characters")
    return value


def integer(value, name, low, high):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{name} must be an integer") from None
    if str(value) != str(parsed) and not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not low <= parsed <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return parsed


def number(value, name, low, high):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number")
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number") from None
    if not math.isfinite(parsed) or not low <= parsed <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return parsed


def string_list(value, name, count=100, length=200):
    if not isinstance(value, list) or len(value) > count:
        raise ValueError(f"{name} must be a list of at most {count} values")
    return list(dict.fromkeys(text(x, name, length, True) for x in value))


def boolean(value, name):
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be true or false")
    return value


def model_contacts(data, previous=None):
    """Validate optional profile metadata without changing names or identities."""
    previous = previous or {}
    result = {}
    for field, maximum in (("phone_numbers", 100), ("email_addresses", 254), ("aliases", 200)):
        raw = data.get(field, previous.get(field, []))
        values = string_list(raw, field, count=50, length=maximum)
        if any(any(ord(char) < 32 or ord(char) == 127 for char in value) for value in raw):
            raise ValueError(f"{field} cannot contain control characters")
        unique, seen = [], set()
        for value in values:
            if field == "phone_numbers" and sum(char.isdigit() for char in value) < 3:
                raise ValueError("Each phone number must contain at least three digits")
            if field == "email_addresses" and not re.fullmatch(r"[^\s@<>;,]+@[^\s@<>;,]+", value):
                raise ValueError("Enter each email address in name@example.com format")
            key = value if field == "phone_numbers" else value.casefold()
            if key not in seen:
                seen.add(key)
                unique.append(value)
        result[field] = unique
    accounts = data.get("social_accounts", previous.get("social_accounts", []))
    if not isinstance(accounts, list) or len(accounts) > 100:
        raise ValueError("social_accounts must be a list of at most 100 accounts")
    result["social_accounts"], seen = [], set()
    for account in accounts:
        if not isinstance(account, dict) or set(account) != {"platform", "username"}:
            raise ValueError("Each social account must contain platform and username")
        platform = text(account["platform"], "platform", 80, True)
        username = text(account["username"], "username", 200, True)
        if any(any(ord(char) < 32 or ord(char) == 127 for char in value) for value in account.values()):
            raise ValueError("Social accounts cannot contain control characters")
        key = (platform.casefold(), username)
        if key not in seen:
            seen.add(key)
            result["social_accounts"].append({"platform": platform, "username": username})
    return result


def job_config(raw, previous=None):
    if not isinstance(raw, dict):
        raise ValueError("Job settings must be an object")
    result = dict(previous or DEFAULT_JOB)
    unknown = set(raw) - set(DEFAULT_JOB) - {"name", "query", "config"}
    if unknown:
        raise ValueError("Unknown job setting: " + sorted(unknown)[0])
    for key, low, high in (
        ("workers", 1, 8), ("max_images", 1, 10000), ("max_pages", 1, 2000),
        ("max_depth", 0, 5), ("max_tasks", 100, 30000), ("min_width", 0, 10000),
        ("min_height", 0, 10000), ("max_bytes", 1024, 52428800),
        ("near_duplicate_distance", 0, 16),
    ):
        if key in raw:
            result[key] = integer(raw[key], key, low, high)
    if "per_host_delay" in raw:
        result["per_host_delay"] = number(raw["per_host_delay"], "per_host_delay", .5, 60)
    for key in ("follow_pages", "same_domain", "analyze"):
        if key in raw:
            result[key] = boolean(raw[key], key)
    for key in ("formats", "include_terms", "exclude_terms", "allowed_domains", "blocked_domains", "seed_urls"):
        if key in raw:
            result[key] = string_list(raw[key], key, length=2048 if key == "seed_urls" else 200)
    result["formats"] = [x.upper() for x in result["formats"]]
    if not result["formats"] or set(result["formats"]) - {"JPEG", "PNG", "WEBP", "GIF", "AVIF", "HEIF", "BMP", "TIFF"}:
        raise ValueError("Choose supported image formats: JPEG, PNG, WEBP, GIF, AVIF, HEIF, BMP, TIFF")
    for key in ("allowed_domains", "blocked_domains"):
        domains = []
        for item in result[key]:
            domain = item.lower().strip().rstrip(".")
            if "://" in domain or "/" in domain or "@" in domain or ":" in domain or "*" in domain:
                raise ValueError(f"{key} expects hostnames, such as example.org")
            domains.append(domain.encode("idna").decode("ascii"))
        result[key] = domains
    for url in result["seed_urls"]:
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError
            _ = parsed.port
        except ValueError:
            raise ValueError("Seed URLs must be HTTP(S) addresses without embedded credentials") from None
    if "safesearch" in raw:
        if raw["safesearch"] not in ("on", "moderate", "off"):
            raise ValueError("safesearch must be on, moderate or off")
        result["safesearch"] = raw["safesearch"]
    return result

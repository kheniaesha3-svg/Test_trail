"""
Customer reviews from the OpenWeb Ninja "Local Business Data" API (Google Maps data).

OpenStreetMap stays the source of truth for WHICH restaurants exist. This module adds
what OSM cannot: the Google Maps customer rating, the review count and the written
reviews, so users can read what diners say and see which restaurant is rated well.

How it works (two API calls, both with the `x-api-key` header):
  1. GET /search               -> finds the restaurant on Google Maps (business_id, rating,
                                  review_count). The match is verified by NAME and, when we
                                  know the coordinates, by DISTANCE, so a different branch or
                                  an unrelated place is never shown as this restaurant.
  2. GET /business-reviews-v2  -> the written reviews for that business_id.

Quota protection: the API bills one "credit" per business or review returned (the free plan
has 500 credits a month). Nothing here runs automatically; every call is triggered by a user
click, results are cached, and a monthly credit cap (persisted on disk) stops the app before
the plan runs out.

Everything is optional: with no OPENWEBNINJA_API_KEY the rest of the app works unchanged.
"""
import json
import logging
import os
import re
import threading
import time
from datetime import date
from pathlib import Path

import requests

from app import config
from app.config import CACHE_DIR
from app.services.ai_enrichment import name_matches, significant_tokens
from app.services.google_places import haversine_km
from app.services.osm_places import looks_non_food_name

BASE_URL = "https://api.openwebninja.com/local-business-data"
SORT_OPTIONS = ("most_relevant", "newest", "highest_ranking", "lowest_ranking")

BUSINESS_CACHE_TTL = 24 * 60 * 60      # a restaurant's Google listing rarely changes
REVIEWS_CACHE_TTL = 6 * 60 * 60
MAX_MATCH_KM = 1.0                     # a Google result further than this is another place
NAMELESS_MATCH_KM = 0.3                # names with no latin letters: only trust a very close hit
MIN_REVIEWS, MAX_REVIEWS = 3, 5          # written reviews fetched per restaurant (1 credit each)
LOW_REVIEW_COUNT = 10                  # fewer reviews than this -> "few reviews" warning
PRIOR_RATING, PRIOR_WEIGHT = 4.0, 25   # for the ranking score (see weighted_score)

DEFAULT_USAGE_FILE = CACHE_DIR / "review_usage.json"


class ReviewsError(RuntimeError):
    """An API problem. `reason` is a short code the frontend turns into a friendly message."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


class LimitReached(RuntimeError):
    pass


# ---- pure helpers ---------------------------------------------------------------
def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def valid_rating(value) -> float | None:
    number = _number(value)
    return number if number is not None and 0 < number <= 5 else None


def rating_label(rating: float | None) -> str | None:
    """Plain-English verdict for a 5-star rating."""
    if rating is None:
        return None
    if rating >= 4.5:
        return "Excellent"
    if rating >= 4.0:
        return "Very good"
    if rating >= 3.5:
        return "Good"
    if rating >= 3.0:
        return "Mixed"
    return "Poor"


def weighted_score(rating: float | None, count: int | None) -> float | None:
    """
    Ranking score that does not let 3 reviews beat 3,000. It is a Bayesian average: the rating
    is pulled toward 4.0 when there are few reviews and approaches the real rating as the
    count grows (a 5.0 from 2 reviews scores ~4.07; a 4.6 from 1,000 reviews scores ~4.6).
    """
    if rating is None:
        return None
    votes = count if isinstance(count, int) and count > 0 else 0
    return round((votes * rating + PRIOR_WEIGHT * PRIOR_RATING) / (votes + PRIOR_WEIGHT), 3)


def rating_distribution(reviews: list[dict]) -> dict:
    """Star counts of the reviews we actually fetched (a sample, not the whole history)."""
    counts = {str(star): 0 for star in range(5, 0, -1)}
    for review in reviews:
        rating = review.get("rating")
        if isinstance(rating, (int, float)) and 1 <= round(rating) <= 5:
            counts[str(round(rating))] += 1
    return counts


def maps_link(name: str, place_id: str | None = None) -> str:
    from urllib.parse import urlencode
    params = {"api": 1, "query": name}
    if place_id:
        params["query_place_id"] = place_id
    return "https://www.google.com/maps/search/?" + urlencode(params)


_FOOD_CATEGORY = re.compile(
    r"restaurant|caf[eé]|coffee|food|bakery|bake|sweet|mithai|dhaba|eatery|diner|take[\s-]*away"
    r"|meal|snack|\btea\b|juice|ice[\s-]*cream|pizza|burger|biryani|thali|\bbar\b|\bpub\b"
    r"|bistro|grill|cater|canteen|confection|dessert|dairy|kitchen|chaat|lassi|dosa|momo|sandwich",
    re.I)


def listing_categories(item: dict) -> list[str]:
    """Every category text Google gave for a listing (type, subtypes, ...)."""
    found = []
    for key in ("type", "types", "subtypes", "category", "categories"):
        value = item.get(key)
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, (list, tuple)):
            found += [v for v in value if isinstance(v, str)]
    return [f for f in found if f.strip()]


def is_food_listing(item: dict) -> bool:
    """False for a Google listing that is clearly not a food place (clothes shop, salon ...).
    When Google gives no category at all we cannot tell, so the listing is not rejected."""
    if looks_non_food_name(str(item.get("name") or "")):
        return False
    categories = listing_categories(item)
    return not categories or any(_FOOD_CATEGORY.search(c) for c in categories)


_PERMANENTLY_CLOSED = re.compile(
    r"permanent(?:ly)?[\s_-]*clos|clos(?:ed|ure)[\s_-]*permanent|clos(?:ed|ure)[\s_-]*for[\s_-]*good",
    re.I)


def is_permanently_closed_listing(item: dict) -> bool:
    """True when the Google listing itself says the business is permanently closed.

    OpenStreetMap rarely records closures, but Google Maps does. The API's field name and
    wording vary (business_status=CLOSED_PERMANENTLY, "Permanently closed", a boolean ...), so
    every short status-like value of the listing is checked, not just one field. Free text
    (name, address, reviews) is skipped. A temporary closure is NOT treated as permanent.
    """
    if not isinstance(item, dict):
        return False
    skip = {"name", "full_address", "address", "review_count", "about", "description", "reviews",
            "review_text", "place_link", "website", "phone_number", "types", "subtypes", "type"}
    for key, value in item.items():
        key_text = str(key).casefold()
        if isinstance(value, bool):
            if value and "permanent" in key_text and "clos" in key_text:
                return True
        elif isinstance(value, str) and key not in skip and len(value) <= 60:
            if _PERMANENTLY_CLOSED.search(value):
                return True
        elif isinstance(value, dict) and key_text in {"opening_status", "status", "working_hours_status"}:
            if any(isinstance(v, str) and _PERMANENTLY_CLOSED.search(v) for v in value.values()):
                return True
    return False


def normalize_review(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    rating = _number(raw.get("rating"))
    text = (raw.get("review_text") or "").strip()
    link = raw.get("review_link")
    reply = (raw.get("owner_response_text") or "").strip()
    return {
        "id": raw.get("review_id"),
        "author": (raw.get("author_name") or "Google user").strip() or "Google user",
        "rating": rating if rating is not None and 1 <= rating <= 5 else None,
        "text": text,
        "date": str(raw.get("review_datetime_utc") or "")[:10] or None,
        "likes": raw.get("like_count") if isinstance(raw.get("like_count"), int) else 0,
        "owner_reply": reply or None,
        "link": link if isinstance(link, str) and link.startswith("https://") else None,
    }


class ReviewsService:
    def __init__(self, api_key: str | None = None, session=None, monthly_limit: int = 450,
                 match_candidates: int = 3, reviews_per_call: int = 5, translate: bool = False,
                 usage_file: Path | str | None = DEFAULT_USAGE_FILE, timeout: int = 20):
        self.api_key = (api_key or "").strip() or None
        self._session = session or requests.Session()
        self.monthly_limit = max(0, monthly_limit)
        self.match_candidates = min(max(1, match_candidates), 10)
        self.reviews_per_call = min(max(MIN_REVIEWS, reviews_per_call), MAX_REVIEWS)   # 3-5 saves credits
        self.translate = translate
        self.timeout = timeout
        self._usage_file = Path(usage_file) if usage_file else None
        self._lock = threading.Lock()
        self._cache: dict[tuple, tuple[float, object]] = {}
        self._usage = self._load_usage()

    @property
    def enabled(self) -> bool:
        return self.api_key is not None

    # ---- credit budget (persisted, so a server restart cannot reset it) -----------
    @staticmethod
    def _this_month() -> str:
        return date.today().strftime("%Y-%m")

    def _load_usage(self) -> dict:
        usage = {"month": self._this_month(), "used": 0}
        if self._usage_file and self._usage_file.exists():
            try:
                saved = json.loads(self._usage_file.read_text(encoding="utf-8"))
                if saved.get("month") == usage["month"] and isinstance(saved.get("used"), int):
                    usage["used"] = max(0, saved["used"])
            except (OSError, ValueError):
                logging.warning("Could not read %s; starting the credit count at 0", self._usage_file)
        return usage

    def _save_usage(self) -> None:
        if not self._usage_file:
            return
        try:
            self._usage_file.parent.mkdir(parents=True, exist_ok=True)
            self._usage_file.write_text(json.dumps(self._usage), encoding="utf-8")
        except OSError:
            logging.warning("Could not save the review credit count", exc_info=True)

    def _roll_month(self) -> None:
        if self._usage["month"] != self._this_month():
            self._usage = {"month": self._this_month(), "used": 0}

    @property
    def credits_used(self) -> int:
        with self._lock:
            self._roll_month()
            return self._usage["used"]

    def _check_budget(self, needed: int) -> None:
        with self._lock:
            self._roll_month()
            if self._usage["used"] + needed > self.monthly_limit:
                raise LimitReached("Monthly review credit limit reached.")

    def _charge(self, amount: int) -> None:
        if amount <= 0:
            return
        with self._lock:
            self._roll_month()
            self._usage["used"] += amount
            self._save_usage()

    # ---- tiny TTL cache --------------------------------------------------------------
    def _cache_get(self, key):
        with self._lock:
            hit = self._cache.get(key)
            if hit and time.monotonic() < hit[0]:
                return hit[1]
            self._cache.pop(key, None)
        return None

    def _cache_set(self, key, value, ttl):
        with self._lock:
            if len(self._cache) >= 500:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = (time.monotonic() + ttl, value)

    # ---- HTTP -------------------------------------------------------------------------
    def _request(self, path: str, params: dict):
        try:
            response = self._session.get(
                f"{BASE_URL}{path}", params=params, headers={"x-api-key": self.api_key},
                timeout=self.timeout)
        except requests.RequestException as exc:
            raise ReviewsError("api_unreachable", str(exc)[:200]) from exc

        if response.status_code in (401, 403):
            raise ReviewsError("invalid_key", response.text[:200])
        if response.status_code == 429:
            raise ReviewsError("rate_limited", response.text[:200])
        if response.status_code != 200:
            logging.error("OpenWeb Ninja %s returned %s: %s", path, response.status_code, response.text[:300])
            raise ReviewsError("api_error", f"HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ReviewsError("api_error", "The API did not return JSON.") from exc
        if not isinstance(payload, dict) or str(payload.get("status", "OK")).upper() == "ERROR":
            raise ReviewsError("api_error", json.dumps(payload.get("error", ""))[:200]
                               if isinstance(payload, dict) else "Unexpected response.")
        return payload.get("data")

    # ---- step 1: find the restaurant on Google Maps ---------------------------------
    def _pick_match(self, name: str, candidates: list, lat, lng) -> dict | None:
        nameless = not [t for t in significant_tokens(name) if t.isascii()]
        scored = []
        for index, item in enumerate(candidates):
            if not isinstance(item, dict):
                continue
            business_id = item.get("business_id") or item.get("place_id")
            rating = valid_rating(item.get("rating"))
            if not business_id:
                continue
            if not is_food_listing(item):
                continue                                      # a shop with a similar name
            distance = None
            c_lat, c_lng = _number(item.get("latitude")), _number(item.get("longitude"))
            if lat is not None and lng is not None and c_lat is not None and c_lng is not None:
                distance = haversine_km((lat, lng), (c_lat, c_lng))
                if distance > MAX_MATCH_KM:
                    continue                                  # same name, different place
            if nameless:
                if distance is None or distance > NAMELESS_MATCH_KM:
                    continue
            elif not name_matches(name, str(item.get("name") or "")):
                continue
            count = item.get("review_count")
            scored.append(((distance is None, distance or 0.0, index), {
                "business_id": business_id,
                "matched_name": item.get("name") or name,
                "address": item.get("address") or item.get("full_address"),
                "rating": rating,
                "review_count": count if isinstance(count, int) and count >= 0 else None,
                "place_link": item.get("place_link") if str(item.get("place_link", "")).startswith("https://")
                else maps_link(item.get("name") or name, item.get("place_id")),
                "distance_km": round(distance, 2) if distance is not None else None,
                "permanently_closed": is_permanently_closed_listing(item),
            }))
        return min(scored, key=lambda s: s[0])[1] if scored else None

    def find_business(self, name: str, location: str, lat=None, lng=None) -> dict | None:
        """-> verified match, or None when Google has no matching restaurant. Raises on API errors."""
        key = ("biz", name.casefold().strip(),
               (round(lat, 3), round(lng, 3)) if lat is not None and lng is not None
               else location.casefold().strip())
        hit = self._cache_get(key)
        if hit is not None:
            return dict(hit["value"]) if hit["value"] else None

        self._check_budget(self.match_candidates)
        params = {"query": f"{name}, {location}", "limit": self.match_candidates,
                  "region": "in", "language": "en"}
        if lat is not None and lng is not None:
            params.update(lat=f"{lat:.6f}", lng=f"{lng:.6f}", zoom=14)
        data = self._request("/search", params)
        candidates = data if isinstance(data, list) else []
        self._charge(len(candidates))

        match = self._pick_match(name, candidates, lat, lng)
        logging.info("Google lookup %r: %d candidate(s); matched=%s closed=%s; statuses=%s", name, len(candidates),
                     match["matched_name"] if match else None, match["permanently_closed"] if match else None,
                     [{k: c.get(k) for k in c if "status" in str(k).casefold() or "clos" in str(k).casefold()}
                      for c in candidates if isinstance(c, dict)])
        self._cache_set(key, {"value": match}, BUSINESS_CACHE_TTL)   # misses are cached too (they cost credits)
        return dict(match) if match else None

    # ---- step 2: the written reviews --------------------------------------------------
    def fetch_reviews(self, business_id: str, sort_by: str = "most_relevant") -> list[dict]:
        sort_by = sort_by if sort_by in SORT_OPTIONS else "most_relevant"
        key = ("rev", business_id, sort_by, self.reviews_per_call)
        hit = self._cache_get(key)
        if hit is not None:
            return [dict(r) for r in hit["value"]]

        self._check_budget(self.reviews_per_call)
        params = {"business_id": business_id, "limit": self.reviews_per_call, "sort_by": sort_by,
                  "region": "in", "language": "en"}
        if self.translate:
            params["translate_reviews"] = "true"
        data = self._request("/business-reviews-v2", params)
        raw = data.get("reviews") if isinstance(data, dict) else data
        raw = raw if isinstance(raw, list) else []
        self._charge(len(raw))

        reviews = [r for r in (normalize_review(item) for item in raw) if r]
        self._cache_set(key, {"value": reviews}, REVIEWS_CACHE_TTL)
        return [dict(r) for r in reviews]

    # ---- what the API endpoints return ------------------------------------------------
    @staticmethod
    def _business_summary(match: dict) -> dict:
        rating, count = match["rating"], match["review_count"]
        return {
            "matched_name": match["matched_name"],
            "address": match["address"],
            "rating": rating,
            "review_count": count,
            "label": rating_label(rating),
            "score": weighted_score(rating, count),
            "few_reviews": count is None or count < LOW_REVIEW_COUNT,
            "place_link": match["place_link"],
            "distance_km": match["distance_km"],
            "permanently_closed": bool(match.get("permanently_closed")),
        }

    def _guarded(self, work) -> dict:
        if not self.enabled:
            return {"found": False, "reason": "not_configured"}
        try:
            return work()
        except LimitReached:
            return {"found": False, "reason": "limit_reached"}
        except ReviewsError as exc:
            logging.warning("Reviews lookup failed: %s", exc)
            return {"found": False, "reason": exc.reason}

    def _closed_result(self, match: dict) -> dict:
        """Google says this restaurant is permanently closed: the frontend removes its card."""
        return {"found": False, "reason": "permanently_closed", "permanently_closed": True,
                "matched_name": match.get("matched_name"), **self._status()}

    def _status(self) -> dict:
        return {"credits_used": self.credits_used, "credit_limit": self.monthly_limit}

    def rating_summary(self, name: str, location: str, lat=None, lng=None) -> dict:
        """Cheap call used for ranking: just the Google rating and review count."""
        def work():
            match = self.find_business(name, location, lat, lng)
            if match is None:
                return {"found": False, "reason": "no_match", **self._status()}
            if match.get("permanently_closed"):
                return self._closed_result(match)
            if match["rating"] is None:
                return {"found": False, "reason": "no_rating", **self._status()}
            return {"found": True, **self._business_summary(match), **self._status()}
        return self._guarded(work)

    def reviews_for(self, name: str, location: str, lat=None, lng=None,
                    sort_by: str = "most_relevant") -> dict:
        """The summary plus the written reviews."""
        def work():
            match = self.find_business(name, location, lat, lng)
            if match is None:
                return {"found": False, "reason": "no_match", **self._status()}
            if match.get("permanently_closed"):
                return self._closed_result(match)      # no point spending credits on reviews
            if match["rating"] is None and not match["review_count"]:
                # Listed on Google but nobody has rated it: do not spend credits on reviews.
                return {"found": False, "reason": "no_rating", **self._status()}
            reviews = self.fetch_reviews(match["business_id"], sort_by)
            return {
                "found": True,
                **self._business_summary(match),
                "sort": sort_by if sort_by in SORT_OPTIONS else "most_relevant",
                "reviews": reviews,
                "distribution": rating_distribution(reviews),
                "sample_size": len(reviews),
                **self._status(),
            }
        return self._guarded(work)


def build_service() -> ReviewsService:
    """Create the service from environment variables; a missing key just disables the feature."""
    return ReviewsService(
        api_key=config.env_str("OPENWEBNINJA_API_KEY") or None,
        monthly_limit=config.env_int("MAX_REVIEW_CREDITS_PER_MONTH", 450),
        match_candidates=config.env_int("REVIEW_MATCH_CANDIDATES", 3),
        reviews_per_call=config.env_int("REVIEWS_PER_RESTAURANT", 5),
        translate=config.env_str("REVIEWS_TRANSLATE", "false").lower() in {"1", "true", "yes"},
    )

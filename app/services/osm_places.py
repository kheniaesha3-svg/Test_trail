"""
Free restaurant search: OpenStreetMap (Nominatim + Overpass). No API key, no cost.

Limits (be honest in your report): OSM has no ratings/reviews, and coverage of
small Indian cities is incomplete, so some listings lack address/cuisine.
"""
import hashlib
import json
import logging
import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

import requests

from app import config

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
# Public Overpass servers are shared and often overloaded, so several are listed.
# They are tried one after another (each starts only if the previous is slow/failing).
# More: https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.osm.jp/api/interpreter",
]
HEDGE_DELAY_S = 10         # start the next server if the current one hasn't answered by then
CACHE_DIR = config.CACHE_DIR
CACHE_FRESH_S = 6 * 60 * 60            # reuse area data for 6 hours without asking Overpass
CACHE_STALE_OK_S = 14 * 24 * 60 * 60   # if every server is down, old data is still useful
_mem_cache: dict[str, tuple[float, list]] = {}
_cache_lock = threading.Lock()
HEADERS = {"User-Agent": "TasteTrail-student-project/1.0"}  # Nominatim requires one
AMENITIES = "restaurant|cafe|fast_food|bakery|food_court|ice_cream"


def _env_number(name: str, default: int, low: int, high: int) -> int:
    """Read a whole number from .env, falling back to the default when it is missing or silly."""
    try:
        value = int(os.getenv(name, default))
    except ValueError:
        return default
    return min(max(value, low), high)


# How far from the centre of a city/area we look. Bigger = more restaurants but a slower query.
MAX_RADIUS_M = _env_number("OSM_MAX_RADIUS_M", 10000, 1500, 20000)
# When the visitor shares their location (and is inside the chosen area) we search around them.
NEARBY_RADIUS_M = _env_number("OSM_NEARBY_RADIUS_M", 4000, 500, 15000)
# How many restaurants one search may return.
MAX_RESULTS = _env_number("OSM_MAX_RESULTS", 100, 10, 300)
# "Near the area" = the visitor is no further than half the area's width plus this margin.
NEAR_AREA_MARGIN_KM = 3.0


# What the user types -> terms to look for in the OSM "cuisine" tag and the place name.
# Multi-word phrases are matched first so "south indian" is not treated as "indian".
PHRASES = {
    "north indian": ["north_indian", "punjabi", "mughlai", "dhaba"],
    "south indian": ["south_indian", "dosa", "idli", "udupi", "uttapam"],
    "fast food": ["burger", "sandwich", "fries", "pizza", "fast_food", "wrap", "hot dog"],
    "street food": ["street_food", "chaat", "pani_puri", "panipuri", "vada_pav", "pav_bhaji", "dabeli", "bhel", "golgappa"],
    "ice cream": ["ice_cream", "ice cream", "icecream", "gelato", "kulfi"],
    "indo chinese": ["indo-chinese", "indochinese", "chinese"],
    "non veg": ["non_veg", "non-veg", "nonveg", "chicken", "mutton", "kebab", "tandoor"],
}
SINGLE = {
    "indian": ["indian", "north_indian", "south_indian", "gujarati", "punjabi", "mughlai", "rajasthani", "regional", "thali"],
    "gujarati": ["gujarati", "thali", "kathiyawadi", "kathiawadi", "farsan", "dhokla", "regional"],
    "punjabi": ["punjabi", "north_indian", "dhaba"],
    "rajasthani": ["rajasthani", "dal_baati", "thali"],
    "mughlai": ["mughlai", "biryani", "kebab"],
    "biryani": ["biryani"],
    "chinese": ["chinese", "indo-chinese", "indochinese", "noodle", "manchurian", "asian"],
    "italian": ["italian", "pizza", "pasta", "pizzeria"],
    "pizza": ["pizza", "pizzeria", "italian"],
    "burger": ["burger"],
    "sandwich": ["sandwich", "sub"],
    "pasta": ["pasta", "italian"],
    "thai": ["thai"], 
    "japanese": ["japanese", "sushi", "ramen"], "sushi": ["sushi", "japanese"],
    "korean": ["korean"], "mexican": ["mexican", "taco", "burrito"],
    "continental": ["continental", "european", "american"],
    "seafood": ["seafood", "fish"], "bbq": ["bbq", "barbecue", "grill"],
    "barbecue": ["bbq", "barbecue", "grill"], "grill": ["grill", "bbq", "barbecue"],
    "momos": ["momo", "tibetan", "dumpling"], "tibetan": ["tibetan", "momo"],
    "dosa": ["dosa", "south_indian"], "thali": ["thali"],
    "sweets": ["sweet", "mithai", "confectionery", "dessert"], "mithai": ["mithai", "sweet", "confectionery"],
    "dessert": ["dessert", "ice_cream", "cake", "sweet", "bakery"],
    "juice": ["juice", "smoothie"], "tea": ["tea", "chai"], "chai": ["chai", "tea"],
    "coffee": ["coffee", "coffee_shop", "cafe"],
    "vegetarian": ["__diet_vegetarian__", "vegetarian", "pure_veg", "pure veg", "veg"],
    "veg": ["__diet_vegetarian__", "vegetarian", "pure_veg", "pure veg", "veg"],
    "vegan": ["__diet_vegan__", "vegan"], "jain": ["jain", "__diet_vegetarian__"],
    "cafe": ["__amenity_cafe__", "coffee_shop", "cafe"],
    "cafes": ["__amenity_cafe__", "coffee_shop", "cafe"],
    "bakery": ["__amenity_bakery__", "bakery", "cake", "bake"],
    "bakeries": ["__amenity_bakery__", "bakery", "cake", "bake"],
}
STOPWORDS = {"food", "foods", "restaurant", "restaurants", "and", "&", "the", "in", "near",
             "best", "good", "place", "places", "a", "of", "for", "me", "to", "eat", "style", "cuisine"}
NO_FILTER = {"", "any", "any cuisine", "anything", "all", "everything"}


def _parse(food: str):
    """-> (terms or None, unknown_words)."""
    text = re.sub(r"[^a-z0-9&\- ]", " ", (food or "").casefold()).strip()
    if text in NO_FILTER:
        return None, []
    words = text.split()
    terms, unknown, i = [], [], 0
    while i < len(words):
        # Phrases first, before stop-words are dropped ("fast food" must stay a phrase).
        if i + 1 < len(words) and f"{words[i]} {words[i + 1]}" in PHRASES:
            terms += PHRASES[f"{words[i]} {words[i + 1]}"]
            i += 2
            continue
        w = words[i]
        i += 1
        if w in STOPWORDS:
            continue
        known = SINGLE.get(w) or SINGLE.get(w.rstrip("s"))
        if not known:
            unknown.append(w)
        terms += known or [w.rstrip("s") if len(w) > 3 else w]
    if not terms:
        return None, []
    return list(dict.fromkeys(terms)), unknown


def parse_food_terms(food: str) -> list[str] | None:
    """User text -> list of search terms, or None when no filtering is wanted."""
    return _parse(food)[0] 


def food_is_known(food: str) -> bool:
    """False when the text has words our keyword list doesn't know (AI can help)."""
    return not _parse(food)[1]


def _word_in(term: str, text: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(term)}(?:s|es)?(?![a-z])", text) is not None


def food_score(terms, tags: dict) -> int:
    """0 = no match. 2 = cuisine/type/diet tag matched. 1 = matched in the name."""
    if not terms:
        return 0
    cuisine = (tags.get("cuisine") or "").casefold()
    cuisine_forms = {cuisine, cuisine.replace("_", " ")}
    name = f"{tags.get('name') or ''} {tags.get('name:en') or ''}".casefold()
    amenity = tags.get("amenity", "")
    for t in terms:
        if t == "__amenity_cafe__" and amenity == "cafe":
            return 2
        if t == "__amenity_bakery__" and (amenity == "bakery" or tags.get("shop") == "bakery"):
            return 2
        if t == "__diet_vegetarian__" and tags.get("diet:vegetarian") in {"yes", "only"}:
            return 2
        if t == "__diet_vegan__" and tags.get("diet:vegan") in {"yes", "only"}:
            return 2
        if t.startswith("__"):
            continue
        if cuisine and any(t in form for form in cuisine_forms):
            return 2
        if t == "fast_food" and amenity == "fast_food":
            return 2
        if t == "ice_cream" and amenity == "ice_cream":
            return 2
    for t in terms:
        if not t.startswith("__") and _word_in(t.replace("_", " "), name):
            return 1
    return 0


# ---- "is this really a place to eat?" ----------------------------------------------------
# OpenStreetMap is edited by volunteers, so a clothes shop can be wrongly tagged as a
# restaurant (or come back from the Nominatim fallback as shop=clothes). We therefore check
# the place TYPE and the NAME, not just the cuisine tag.
FOOD_AMENITIES = frozenset(AMENITIES.split("|"))
FOOD_SHOPS = frozenset({"bakery", "confectionery", "pastry", "deli", "ice_cream",
                        "coffee", "tea", "chocolate", "dairy", "cheese", "juice"})

# Words that show a place sells something other than food.
_NON_FOOD_NAME = re.compile(
    r"\b(?:collections?|boutiques?|fashions?|garments?|clothing|clothes|cloth|apparels?"
    r"|sarees?|saris?|textiles?|readymade|ready[\s-]*made|jewell?(?:ers?|ery)|jewels?"
    r"|footwear|menswear|womenswear|ethnic[\s-]*wear|bridal[\s-]*wear"
    r"|salon|parlou?r|pharmacy|medical|hospital|clinic|opticals?|mobiles?|electronics?"
    r"|furniture|hardware|stationers?|stationery|opticians?)\b", re.I)
# A food word in the NAME ("Fashion Cafe", "Sweet Collection") protects the place.
# Only the name counts: a wrong cuisine tag on a clothes shop must not save it.
_FOOD_NAME = re.compile(
    r"restaurant|resto\b|caf[eé]|kitchen|food|bakery|bake|sweets?|mithai|dhaba|rasoi|bhojanalay"
    r"|eatery|diner|biryani|pizza|burger|thali|chai|tea\b|coffee|juice|ice[\s-]*cream|"
    r"snacks?|tiffin|canteen|bistro|grill|bbq|dosa|momos?|chaat|lassi|farsan|dairy|bar\b",
    re.I)


PLACE_FILTER_VERSION = 3              # shown in /health so you can check the new code is running
# Tags that say "this is another kind of business" (an office, a workshop, a clinic ...).
OTHER_BUSINESS_KEYS = ("office", "craft", "healthcare")


def looks_non_food_name(name: str) -> bool:
    """True when the name has shop/clothing/medical words and no food word."""
    return bool(_NON_FOOD_NAME.search(name or "")) and not _FOOD_NAME.search(name or "")


def hidden_names() -> list[str]:
    """Names you never want to see. Set HIDE_PLACE_NAMES in .env, comma separated,
    e.g. HIDE_PLACE_NAMES=Zibrata,Some Shop Name  (case-insensitive, part of a name is enough)."""
    raw = os.getenv("HIDE_PLACE_NAMES", "")
    return [p.strip().casefold() for p in raw.split(",") if p.strip()]


def is_permanently_closed(tags: dict) -> bool:
    """True only when OSM tags explicitly mark the business as permanently closed.

    OSM is volunteer-maintained and many listings have no lifecycle/status tags. Missing
    status is therefore treated as unknown (not as proof that the business is open).
    """
    closed_values = {"yes", "true", "1", "closed", "permanently_closed", "permanently closed"}
    for key in ("closed", "permanently_closed", "permanently-closed", "disused", "abandoned"):
        value = str(tags.get(key, "")).strip().casefold()
        if value in closed_values:
            return True
    # OpenStreetMap lifecycle-prefix tagging: disused:amenity=restaurant, etc.
    for key in ("disused:amenity", "abandoned:amenity", "demolished:amenity",
                "was:amenity", "disused:shop", "abandoned:shop", "demolished:shop"):
        if str(tags.get(key, "")).strip():
            return True
    lifecycle = str(tags.get("lifecycle", "")).strip().casefold()
    return lifecycle in {"closed", "permanently_closed", "permanently closed", "abandoned", "disused"}


def is_food_place(tags: dict) -> bool:
    """True only for food businesses that are not explicitly marked permanently closed."""
    if is_permanently_closed(tags):
        return False
    amenity, shop = tags.get("amenity"), tags.get("shop")
    if amenity not in FOOD_AMENITIES and shop not in FOOD_SHOPS:
        return False                      # e.g. shop=clothes, or no food type at all
    name = f"{tags.get('name') or ''} {tags.get('name:en') or ''}"
    if any(h in name.casefold() for h in hidden_names()):
        return False                      # on the user's own block list
    food_in_name = bool(_FOOD_NAME.search(name))
    if shop and shop not in FOOD_SHOPS and not food_in_name:
        return False                      # also tagged as another kind of shop
    if any(tags.get(k) for k in OTHER_BUSINESS_KEYS) and not food_in_name:
        return False                      # also tagged as an office / craft / clinic
    if _NON_FOOD_NAME.search(name) and not food_in_name:
        return False                      # "Zibrata Collection", "Raj Boutique", ...
    return True


def may_serve_unlisted(tags: dict) -> bool:
    """A restaurant whose cuisine is simply not recorded on the map. It might serve what the
    visitor wants, so it is offered after the confirmed matches instead of being thrown away.
    Cafes, bakeries and ice-cream shops are not offered this way: their type is already clear."""
    return tags.get("amenity") in {"restaurant", "fast_food", "food_court"} and not tags.get("cuisine")


AUTO_TERMS = object()


class OSMError(RuntimeError):
    pass


def haversine_km(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(h))


@lru_cache(maxsize=200)
def geocode(location: str):
    """Place name -> (lat, lon, bounding-box diagonal in km) or None."""
    try:
        r = requests.get(
            NOMINATIM_URL,
            params={"q": location, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
            headers=HEADERS, timeout=15,
        )
        r.raise_for_status()
        data = r.json()
    except (requests.RequestException, ValueError) as exc:
        raise OSMError("Could not look up that location.") from exc
    if not data:
        return None
    item = data[0]
    lat, lon = float(item["lat"]), float(item["lon"])
    size = 0.0
    if item.get("boundingbox"):
        s, n, w, e = map(float, item["boundingbox"])
        size = haversine_km((s, w), (n, e))
    return lat, lon, size


def choose_radius_m(bbox_diagonal_km: float) -> int:
    # Neighbourhood -> small radius, whole city -> bigger. Capped (OSM_MAX_RADIUS_M) so the
    # query stays light enough for the free public servers.
    return int(min(max(bbox_diagonal_km * 400, 1500), MAX_RADIUS_M))


def _overpass_query(lat, lon, radius) -> str:
    return f"""
    [out:json][timeout:30];
    (
      nwr["amenity"~"^({AMENITIES})$"]["name"](around:{radius},{lat},{lon});
      nwr["shop"~"^(bakery|confectionery)$"]["name"](around:{radius},{lat},{lon});
    );
    out center tags 3000;
    """


def _overpass_live(lat, lon, radius) -> list:
    """Ask the public servers one by one; the next one starts only if the previous is slow."""
    query = _overpass_query(lat, lon, radius)
    done = threading.Event()

    def attempt(url, delay):
        if delay and done.wait(delay):
            return None                                   # another server already answered
        try:
            r = requests.post(url, data={"data": query}, headers=HEADERS, timeout=(5, 45))
            if r.status_code != 200:
                raise OSMError(f"HTTP {r.status_code}")
            payload = r.json()
            elements = payload.get("elements")
            if elements is None or (not elements and payload.get("remark")):
                raise OSMError(str(payload.get("remark") or "empty answer")[:120])
            return elements
        except (requests.RequestException, ValueError, OSMError) as exc:
            logging.warning("Overpass %s failed: %s", url, exc)
            return None

    pool = ThreadPoolExecutor(max_workers=len(OVERPASS_URLS))
    try:
        futures = [pool.submit(attempt, u, i * HEDGE_DELAY_S) for i, u in enumerate(OVERPASS_URLS)]
        for future in as_completed(futures):
            result = future.result()
            if result is not None:
                done.set()
                return result
    finally:
        done.set()
        pool.shutdown(wait=False, cancel_futures=True)   # do not wait for slow servers
    raise OSMError("The free map servers are busy.")


# ---- cache: the cuisine filter runs locally, so one area download serves every cuisine ----
def _cache_key(lat, lon, radius) -> str:
    return hashlib.md5(f"{round(lat, 3)}|{round(lon, 3)}|{radius}".encode()).hexdigest()


def _cache_load(key: str, max_age: float):
    now = time.time()
    with _cache_lock:
        hit = _mem_cache.get(key)
    if hit and now - hit[0] < max_age:
        return hit[1]
    try:
        data = json.loads((CACHE_DIR / f"{key}.json").read_text(encoding="utf-8"))
        if now - data["ts"] < max_age:
            with _cache_lock:
                _mem_cache[key] = (data["ts"], data["elements"])
            return data["elements"]
    except (OSError, ValueError, KeyError):
        pass
    return None


def _cache_save(key: str, elements: list) -> None:
    ts = time.time()
    with _cache_lock:
        _mem_cache[key] = (ts, elements)
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        (CACHE_DIR / f"{key}.json").write_text(
            json.dumps({"ts": ts, "elements": elements}), encoding="utf-8")
    except OSError:
        logging.warning("Could not write the Overpass cache file.")


def _nominatim_fallback(location: str) -> list:
    """Last resort when every Overpass server is down: Nominatim place search (fewer results)."""
    elements, seen = [], set()
    for i, kind in enumerate(("restaurant", "cafe", "fast food", "bakery")):
        if i:
            time.sleep(1.1)                       # Nominatim allows 1 request per second
        try:
            r = requests.get(
                NOMINATIM_URL,
                params={"q": f"{kind} in {location}", "format": "jsonv2", "limit": 40,
                        "extratags": 1, "addressdetails": 1, "countrycodes": "in"},
                headers=HEADERS, timeout=15,
            )
            r.raise_for_status()
            items = r.json()
        except (requests.RequestException, ValueError):
            continue
        for item in items:
            name = item.get("name")
            if not name or (item.get("osm_type"), item.get("osm_id")) in seen:
                continue
            seen.add((item.get("osm_type"), item.get("osm_id")))
            tags = dict(item.get("extratags") or {})
            tags["name"] = name
            if item.get("category") in ("amenity", "shop"):
                tags[item["category"]] = item.get("type")
            addr = item.get("address") or {}
            for src, dst in (("house_number", "addr:housenumber"), ("road", "addr:street"),
                             ("suburb", "addr:suburb"), ("city", "addr:city"),
                             ("postcode", "addr:postcode")):
                if addr.get(src):
                    tags[dst] = addr[src]
            elements.append({"type": "node", "osm_type": item.get("osm_type", "node"),
                             "id": item.get("osm_id"), "lat": float(item["lat"]),
                             "lon": float(item["lon"]), "tags": tags})
    return elements


def fetch_elements(location, lat, lon, radius):
    """-> (elements, mode). mode: live | cache | stale_cache | limited."""
    key = _cache_key(lat, lon, radius)
    fresh = _cache_load(key, CACHE_FRESH_S)
    if fresh is not None:
        return fresh, "cache"
    try:
        elements = _overpass_live(lat, lon, radius)
        _cache_save(key, elements)
        return elements, "live"
    except OSMError:
        stale = _cache_load(key, CACHE_STALE_OK_S)
        if stale is not None:
            return stale, "stale_cache"
        limited = _nominatim_fallback(location)
        if limited:
            return limited, "limited"
        raise OSMError(
            "The free map servers are busy right now. Please try again in a minute.")


# ---- veg / non-veg sign ---------------------------------------------------------------
# Two confidence levels: "confirmed" (map tag or an explicit word in the name) and
# "likely" (typical for this kind of food, e.g. dosa / ice cream -> veg; tandoori -> non-veg).
# When nothing supports a claim the answer is "unknown" - never a guess.
_NONVEG_NAME = re.compile(
    r"non[\s-]*veg|\bchicken\b|\bmutton\b|\bkebabs?\b|\bfish\b|\bseafood\b|\bprawns?\b"
    r"|\bbeef\b|\bpork\b|\bsteak\b|\bshawarma\b", re.I)
_PUREVEG_NAME = re.compile(
    r"pure[\s-]*veg|\bshudh\b|\bshuddh\b|\bjain\b|\bveg(?:etarian)?\b(?!\s*(?:&|and|/|\+)\s*non)", re.I)
_VEG_AND_NONVEG_NAME = re.compile(r"\bveg(?:etarian)?\b\s*(?:&|and|/|\+|or)\s*non[\s-]*veg", re.I)
_NONVEG_CUISINES = {"chicken", "seafood", "steak_house", "kebab", "fish", "mutton"}

_LIKELY_VEG = re.compile(
    r"\bdosa\b|\bidli\b|\budupi\b|\buttapam\b|\bthali\b|\bchaat\b|pani[\s-]*puri|vada[\s-]*pav"
    r"|\bdabeli\b|\bbhel\b|\bsweets?\b|\bmithai\b|\bfarsan\b|\bdairy\b|ice[\s-]*cream"
    r"|\bjuices?\b|\blassi\b|\bkulfi\b|\bfalooda\b|\bdhokla\b|\bkhaman\b|\bjalebi\b"
    r"|\bsamosa\b|\bkachori\b|\bgathiya\b", re.I)
_LIKELY_VEG_CUISINES = {"ice_cream", "juice", "dessert", "sweets", "frozen_yogurt", "south_indian"}
_LIKELY_NONVEG = re.compile(r"\btandoor(?:i)?\b|\bbbq\b|\bbarbecue\b|\bgrill\b|\bmughlai\b", re.I)
_LIKELY_NONVEG_CUISINES = {"barbecue", "bbq", "grill", "mughlai", "steak_house"}


def diet_label(tags: dict) -> dict:
    """-> {"Food Type": veg|nonveg|both|vegopt|unknown,
           "Food Type Source": map|name|type|None,
           "Food Type Confidence": confirmed|likely|None}

    "both" is only claimed when there is positive evidence of non-veg food. The map tag
    diet:vegetarian=yes alone means "has vegetarian dishes" (many pure-veg places are tagged
    that way), so it becomes "vegopt" (veg options) and never "both"."""
    name = f"{tags.get('name') or ''} {tags.get('name:en') or ''}"
    cuisines = {c.strip().casefold() for c in (tags.get("cuisine") or "").replace(",", ";").split(";")}
    diet_veg = (tags.get("diet:vegetarian") or "").casefold()
    diet_vegan = (tags.get("diet:vegan") or "").casefold()
    amenity, shop = tags.get("amenity"), tags.get("shop")

    nonveg_map = bool(cuisines & _NONVEG_CUISINES)
    nonveg_name = bool(_NONVEG_NAME.search(name))
    both_name = bool(_VEG_AND_NONVEG_NAME.search(name))
    pure_name = bool(_PUREVEG_NAME.search(name)) and not nonveg_name and not both_name
    veg_only_map = diet_veg == "only" or diet_vegan == "only" or bool(cuisines & {"vegetarian", "vegan"})
    likely_veg = (amenity == "ice_cream" or shop == "confectionery"
                  or bool(cuisines & _LIKELY_VEG_CUISINES) or bool(_LIKELY_VEG.search(name)))
    likely_nonveg = bool(cuisines & _LIKELY_NONVEG_CUISINES) or bool(_LIKELY_NONVEG.search(name))

    def out(kind, source=None, confidence=None):
        return {"Food Type": kind, "Food Type Source": source, "Food Type Confidence": confidence}

    # 1) structured map tags
    if veg_only_map:
        return out("unknown") if (nonveg_map or nonveg_name) else out("veg", "map", "confirmed")
    if diet_veg == "no":
        return out("nonveg", "map", "confirmed")
    if diet_veg == "limited":                        # only a few veg dishes -> mainly non-veg menu
        return out("both", "map", "likely")
    if diet_veg == "yes":                            # serves veg dishes; pure-veg or mixed? check more
        if nonveg_map or nonveg_name or both_name:
            return out("both", "map", "confirmed")
        if pure_name:
            return out("veg", "name", "confirmed")
        if likely_nonveg and not likely_veg:
            return out("both", "type", "likely")
        if likely_veg and not likely_nonveg:
            return out("veg", "type", "likely")
        return out("vegopt", "map", "confirmed")
    if nonveg_map:
        return out("nonveg", "map", "confirmed")
    # 2) explicit words in the restaurant's name
    if both_name:
        return out("both", "name", "confirmed")
    if pure_name:
        return out("veg", "name", "confirmed")
    if nonveg_name:
        return out("nonveg", "name", "confirmed")
    # 3) typical for this kind of place
    if likely_veg and not likely_nonveg:
        return out("veg", "type", "likely")
    if likely_nonveg and not likely_veg:
        return out("nonveg", "type", "likely")
    return out("unknown")


def build_address(tags: dict) -> str:
    if tags.get("addr:full"):
        return tags["addr:full"]
    street_line = " ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street")]))
    parts = [
        tags.get("addr:housename"), street_line,
        tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
        tags.get("addr:city"), tags.get("addr:postcode"),
    ]
    text = ", ".join(p for p in parts if p)
    return text or "Not found"


def pretty_cuisine(tags: dict) -> str:
    raw = tags.get("cuisine")
    if raw:
        return ", ".join(p.strip().replace("_", " ").title() for p in raw.split(";") if p.strip())
    return {"cafe": "Cafe", "bakery": "Bakery", "fast_food": "Fast food",
            "restaurant": "Restaurant", "food_court": "Food court",
            "ice_cream": "Ice cream"}.get(tags.get("amenity"), "Not found")


def _normalise_place_name(value: str) -> str:
    """Normalise punctuation/spacing so names like Domino's and Dominos match."""
    return re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()


def _name_match_score(query: str, candidate: str) -> float:
    """Return a 0..1 name similarity score; exact/contained names rank highest."""
    q = _normalise_place_name(query)
    c = _normalise_place_name(candidate)
    if not q or not c:
        return 0.0
    if q == c:
        return 1.0
    if q in c:
        return 0.97
    if c in q:
        return 0.90

    q_tokens, c_tokens = set(q.split()), set(c.split())
    overlap = len(q_tokens & c_tokens) / max(len(q_tokens), 1)
    ratio = SequenceMatcher(None, q, c).ratio()
    if overlap == 1:
        return max(0.82, ratio)
    if overlap > 0:
        return max(ratio, 0.72 * overlap)
    return ratio


def search_places_by_name(location, name, user_coordinates=None, max_results=None):
    """Search food businesses by their mapped name, without applying cuisine filters.

    Uses the same geocoding, Overpass and cached map data as the regular restaurant
    search. Returns the regular restaurant-card schema so the frontend can reuse it.
    """
    query = (name or "").strip()
    if len(query) < 2:
        raise ValueError("Enter at least two characters of the restaurant name.")

    geo = geocode(location)
    if geo is None:
        return [], {"scanned": 0, "notice": None, "area_note": None}

    lat, lon, size = geo
    radius = choose_radius_m(size)
    area_note = None
    if user_coordinates:
        reach_km = max(size / 2, 2.0) + NEAR_AREA_MARGIN_KM
        if haversine_km(user_coordinates, (lat, lon)) <= reach_km:
            lat, lon = user_coordinates
            radius = NEARBY_RADIUS_M
            area_note = f"Showing places within {radius / 1000:g} km of your location."
        else:
            area_note = ("Your location is outside the chosen area, so results cover the chosen "
                         "area and distances are measured from you.")

    elements, mode = fetch_elements(location, lat, lon, radius)
    rows, seen = [], set()
    for el in elements:
        tags = el.get("tags") or {}
        place_name = tags.get("name") or tags.get("name:en")
        if not place_name or not is_food_place(tags):
            continue

        score = _name_match_score(query, place_name)
        # Exact, partial and close spelling matches are supported. A conservative
        # threshold avoids returning unrelated restaurants for short queries.
        if score < 0.58:
            continue

        if el.get("type") == "node":
            coords = (el.get("lat"), el.get("lon"))
        else:
            center = el.get("center") or {}
            coords = (center.get("lat"), center.get("lon"))
        if coords[0] is None or coords[1] is None:
            continue

        key = (place_name.casefold(), round(float(coords[0]), 5), round(float(coords[1]), 5))
        if key in seen:
            continue
        seen.add(key)
        origin = user_coordinates or (lat, lon)
        rows.append({
            "_name_score": score,
            "_distance": haversine_km(origin, coords),
            "Restaurant Name": place_name,
            "Restaurant Address": build_address(tags),
            "Restaurant Rating": "Not found",
            "Type of Cuisine": pretty_cuisine(tags),
            **diet_label(tags),
            "Opening Hours": tags.get("opening_hours"),
            "Phone": tags.get("phone") or tags.get("contact:phone"),
            "Source URL": tags.get("website") or tags.get("contact:website")
                          or f"https://www.openstreetmap.org/{el.get('osm_type', el.get('type', 'node'))}/{el.get('id')}",
            "Distance km": round(haversine_km(user_coordinates, coords), 1) if user_coordinates else None,
            "Latitude": float(coords[0]),
            "Longitude": float(coords[1]),
        })

    # Name relevance is the primary sort; distance breaks ties when location is shared.
    rows.sort(key=lambda row: (-row["_name_score"], row["_distance"]))
    for row in rows:
        row.pop("_name_score", None)
        row.pop("_distance", None)

    notice = {
        "stale_cache": "The map servers are busy, so these results use saved map data.",
        "limited": "The detailed map servers are busy, so only a limited list is shown.",
    }.get(mode)
    return rows[:(max_results or MAX_RESULTS)], {
        "scanned": len(seen), "notice": notice, "area_note": area_note,
    }


def search_places(location, food, user_coordinates=None, max_results=None):
    """Return only restaurants that match the requested food."""
    return search_places_with_stats(location, food, user_coordinates, max_results)[0]


# Map tags the occasion finder looks at. They are kept off normal rows (only sent when keep_tags=True)
# and are removed again before anything is sent to the browser.
OCCASION_TAG_KEYS = ("amenity", "cuisine", "outdoor_seating", "indoor_seating", "reservation", "capacity",
                     "wheelchair", "internet_access", "air_conditioning", "live_music", "smoking",
                     "brand", "stars", "diet:vegetarian", "diet:vegan", "takeaway", "delivery")


def search_places_with_stats(location, food, user_coordinates=None, max_results=None, terms=AUTO_TERMS,
                             include_possible=False, near_user=True, keep_tags=False):
    """-> (restaurants, stats).

    stats = {"scanned": n, "hidden": places that did not match, "possible": unlisted-cuisine
    places that were added, "notice": ..., "area_note": ...}.

    include_possible: also return restaurants whose cuisine is not recorded on the map, marked
        Match="possible" and placed after the confirmed matches (only when a cuisine was asked for).
    near_user: when the visitor's location is inside the chosen area, search around them.
    keep_tags: add a small "Tags" dict to each row (used by the occasion finder).
    stats["location_found"] is False when the place name could not be found on the map at all.
    """
    geo = geocode(location)
    if geo is None:
        return [], {"scanned": 0, "hidden": 0, "possible": 0, "location_found": False}
    lat, lon, size = geo
    radius = choose_radius_m(size)
    area_note = None
    if user_coordinates:
        reach_km = max(size / 2, 2.0) + NEAR_AREA_MARGIN_KM
        if near_user and haversine_km(user_coordinates, (lat, lon)) <= reach_km:
            lat, lon = user_coordinates              # look around the visitor, not the area's centre
            radius = NEARBY_RADIUS_M
            area_note = f"Showing places within {radius / 1000:g} km of your location."
        else:
            area_note = ("Your location is outside the chosen area, so the results cover the chosen "
                         "area and distances are measured from you.")
    limit = max_results or MAX_RESULTS

    elements, mode = fetch_elements(location, lat, lon, radius)
    if terms is AUTO_TERMS:
        terms = parse_food_terms(food)   # pass terms=[...] to override (e.g. from Groq)

    rows, seen, hidden, possible = [], set(), 0, 0
    for el in elements:
        tags = el.get("tags") or {}
        name = tags.get("name") or tags.get("name:en")
        if not name:
            continue
        if not is_food_place(tags):       # clothes shops, boutiques, etc. are never restaurants
            logging.info("Skipped non-food place: %r (amenity=%s shop=%s)",
                         name, tags.get("amenity"), tags.get("shop"))
            continue
        c = (el.get("lat"), el.get("lon")) if el["type"] == "node" else (
            (el.get("center") or {}).get("lat"), (el.get("center") or {}).get("lon"))
        if c[0] is None or c[1] is None:
            continue
        key = (name.casefold(), round(c[0], 3), round(c[1], 3))
        if key in seen:
            continue
        seen.add(key)

        score = food_score(terms, tags)
        match = "match"
        if terms and score == 0:
            # A specific food was requested and the map data does not say this place serves it.
            if include_possible and may_serve_unlisted(tags):
                match = "possible"        # cuisine not recorded at all: offer it, clearly labelled
                possible += 1
            else:
                hidden += 1               # its cuisine is recorded and it is a different one
                continue

        origin = user_coordinates or (lat, lon)
        row = {
            "_score": score,
            "_complete": sum(bool(tags.get(k)) for k in
                             ("cuisine", "addr:street", "opening_hours", "phone", "website")),
            "_dist": haversine_km(origin, c),
            "Match": match,
            "Restaurant Name": name,
            "Restaurant Address": build_address(tags),
            "Restaurant Rating": "Not found",          # OSM has no ratings
            "Type of Cuisine": pretty_cuisine(tags),
            **diet_label(tags),
            "Opening Hours": tags.get("opening_hours"),
            "Phone": tags.get("phone") or tags.get("contact:phone"),
            "Source URL": tags.get("website") or tags.get("contact:website")
                          or f"https://www.openstreetmap.org/{el.get('osm_type', el['type'])}/{el['id']}",
            "Distance km": round(haversine_km(user_coordinates, c), 1) if user_coordinates else None,
            "Latitude": c[0],
            "Longitude": c[1],
        }
        if keep_tags:
            row["Tags"] = {k: tags[k] for k in OCCASION_TAG_KEYS if tags.get(k)}
        rows.append(row)

    # Confirmed matches always come before "possible" ones.
    if user_coordinates:      # distance requested -> nearest first
        rows.sort(key=lambda r: (r["Match"] != "match", r["_dist"]))
    else:                     # best match, then most complete listing, then closest to area centre
        rows.sort(key=lambda r: (r["Match"] != "match", -r["_score"], -r["_complete"], r["_dist"]))
    for r in rows:
        for k in ("_score", "_complete", "_dist"):
            r.pop(k)
    notice = {
        "stale_cache": "The map servers are busy, so this is saved data from an earlier search.",
        "limited": "The detailed map servers are busy, so only a limited list is shown. Try again in a minute for full results.",
    }.get(mode)
    return rows[:limit], {"scanned": len(seen), "hidden": hidden, "possible": possible,
                          "notice": notice, "area_note": area_note}


# ---- strict name matching (0-100), used to match web recommendations to map restaurants ----------
_FILLER_WORDS = {"the", "and", "restaurant", "restaurants", "resto", "hotel", "pvt", "ltd", "of"}


def _norm_name(text) -> str:
    """'Domino's  Pizza!' -> 'dominos pizza' (case, apostrophes and punctuation do not matter)."""
    t = (text or "").casefold().replace("&", " and ")
    t = re.sub(r"[\u2019'`]", "", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def name_match_score(query: str, name: str) -> int:
    """How well one restaurant name fits another: 0 (no) .. 100 (same name).

    100 same name | 90-95 the words appear as whole words in the name | 85 the listed name appears
    inside the query | 70-85 every word matches a word (start of it, or a small typo) | otherwise
    only a close spelling counts. Stricter than the search-by-name scorer on purpose: a wrong match
    here would credit the wrong restaurant with a web recommendation.
    """
    q, n = _norm_name(query), _norm_name(name)
    if len(q) < 2 or not n:
        return 0
    if q == n:
        return 100
    q_words = [w for w in q.split() if w not in _FILLER_WORDS] or q.split()
    core = " ".join(q_words)
    if re.search(rf"(?<![a-z0-9]){re.escape(core)}(?![a-z0-9])", n):
        return 95 if n.startswith(core) else 90
    if len(n) >= 4 and re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", q):
        return 85
    n_words = n.split()

    def word_fits(t):
        return any(w == t or (len(t) >= 3 and w.startswith(t))
                   or (len(t) >= 4 and SequenceMatcher(None, t, w).ratio() >= 0.82)
                   for w in n_words)

    coverage = sum(1 for t in q_words if word_fits(t)) / len(q_words)
    if coverage == 1.0:
        return 85 if len(n_words) == len(q_words) else 80
    if coverage >= 0.6 and len(q_words) >= 2:
        return int(60 + 20 * coverage)
    ratio = SequenceMatcher(None, core, n).ratio()
    return int(ratio * 85) if ratio >= 0.8 else 0

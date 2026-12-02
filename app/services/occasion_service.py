"""
Occasion finder: restaurants that suit an occasion (birthday, date night, business meeting ...).

How it works
------------
1. The restaurants come from the same free OpenStreetMap search as the normal search, so every
   result is a real place with an address, a map link and a veg / non-veg sign.
2. Each restaurant gets "occasion points" from what the map says about it: the kind of place
   (restaurant, cafe, fast food ...), words in its name (rooftop, banquet, lounge ...) and tags such
   as outdoor seating, reservations, capacity, Wi-Fi. The group size and the budget per person
   adjust the points too (a big group needs seats; a small budget suits casual places). Every point
   has a plain-English reason that is shown on the card.
3. When Tavily + Groq are configured, web pages that recommend places for the occasion are read too.
   A restaurant they name that is also on the map gets a big bonus and a link to the page. Names
   that are not on the map are listed separately ("also suggested on the web").

OpenStreetMap does not describe ambience, so the fit is an ESTIMATE. The page says so.
"""
import logging
import re

from app.services import osm_places

OCCASIONS = [
    "Birthday party", "Romantic date", "Anniversary", "Family dinner",
    "Friends gathering", "Business meeting", "Graduation party", "Casual outing",
]

WEB_BONUS = 6               # points for a restaurant that web pages recommend for the occasion
MAX_REASONS = 4
CANDIDATES = 300            # how many map restaurants are scored before the best are kept
MAX_WEB_ONLY = 8

# Shared name patterns --------------------------------------------------------------------------
_PARTY = r"party|banquet|celebrat|\bhall\b|buffet"
_GARDEN = r"garden|lawn|terrace|roof[\s-]*top|open[\s-]*air|\bsky\b|farm"
_GROUP = r"multi[\s-]*cuisine|family|dining|\bthali\b|rasoi|bhojanalay"
_LOUNGE = r"lounge|bistro|brew|\bpub\b|caf[eé]|hangout|junction|\bcorner\b"
_UPSCALE = r"fine[\s-]*dining?|\bgrand\b|palace|royal|heritage|\bclub\b|resort|\bsuites?\b"
_ROMANTIC = r"candle|romantic|couple|\bwine\b|heaven|\blove\b|\bsky\b"
_QUICK = (r"dhaba|canteen|chaat|juice|\btea\b|chai|vada|\bpav\b|sandwich|snacks?|tiffin|thela|"
          r"stall|paratha|samosa|kachori|pani[\s-]*puri")
_DATE_CUISINES = {"italian", "french", "continental", "mediterranean", "european", "thai",
                  "japanese", "lebanese", "greek", "spanish", "fine_dining"}
_YES = {"yes", "true", "1"}
_RESERVE = {"yes", "required", "recommended"}


def _w(pattern: str, points: int, reason: str | None):
    return re.compile(pattern, re.I), points, reason


PROFILES = {
    "birthday party": {
        "hint": "birthday party celebration group dining",
        "amenity": {"restaurant": (2, "Sit-down restaurant"), "cafe": (1, "Cafe"),
                    "fast_food": (-2, None), "food_court": (-2, None), "bakery": (-2, None), "ice_cream": (-2, None)},
        "words": [_w(_PARTY, 3, "Name suggests a party, banquet or buffet space"),
                  _w(_GARDEN, 2, "Garden, terrace or rooftop setting"),
                  _w(_GROUP, 2, "Family or multi-cuisine dining suits a group"),
                  _w(_LOUNGE, 1, "Lounge-style place for a get-together"),
                  _w(_QUICK, -2, None)],
        "tags": [("outdoor_seating", _YES, 1, "Outdoor seating"),
                 ("reservation", _RESERVE, 2, "Takes reservations"),
                 ("live_music", _YES, 2, "Live music"),
                 ("air_conditioning", _YES, 1, "Air-conditioned")],
        "capacity": (40, 3, "Large seating capacity"),
    },
    "romantic date": {
        "hint": "romantic dinner date couple ambience",
        "amenity": {"restaurant": (2, "Sit-down restaurant"), "cafe": (2, "Cosy cafe"),
                    "fast_food": (-3, None), "food_court": (-3, None), "bakery": (0, None), "ice_cream": (0, None)},
        "words": [_w(_GARDEN, 3, "Rooftop, garden or terrace setting"),
                  _w(_ROMANTIC + r"|lounge|bistro|brew|\bpub\b|fine[\s-]*dining?", 3,
                     "Name suggests a romantic or upscale setting"),
                  _w(r"\bgrand\b|palace|royal|heritage", 1, "Upscale-sounding place"),
                  _w(_QUICK, -3, None), _w(_PARTY + r"|dhaba", -2, None)],
        "tags": [("outdoor_seating", _YES, 2, "Outdoor seating"),
                 ("reservation", _RESERVE, 2, "Takes reservations"),
                 ("live_music", _YES, 1, "Live music"),
                 ("air_conditioning", _YES, 1, "Air-conditioned")],
        "cuisines": (_DATE_CUISINES, 2, "Cuisine often chosen for a date"),
    },
    "anniversary": {
        "hint": "anniversary celebration special dinner fine dining",
        "amenity": {"restaurant": (3, "Sit-down restaurant"), "cafe": (1, "Cafe"),
                    "fast_food": (-3, None), "food_court": (-3, None), "bakery": (-1, None), "ice_cream": (-1, None)},
        "words": [_w(_UPSCALE, 3, "Upscale or fine-dining name"),
                  _w(_GARDEN, 2, "Rooftop, garden or terrace setting"),
                  _w(_ROMANTIC + r"|lounge|bistro", 2, "Name suggests a romantic setting"),
                  _w(_QUICK, -3, None)],
        "tags": [("reservation", _RESERVE, 3, "Takes reservations"),
                 ("outdoor_seating", _YES, 1, "Outdoor seating"),
                 ("live_music", _YES, 1, "Live music"),
                 ("air_conditioning", _YES, 1, "Air-conditioned")],
        "cuisines": (_DATE_CUISINES, 2, "Cuisine often chosen for a special dinner"),
    },
    "family dinner": {
        "hint": "family friendly dinner comfortable seating",
        "amenity": {"restaurant": (3, "Sit-down restaurant"), "cafe": (0, None), "fast_food": (-1, None),
                    "food_court": (0, None), "bakery": (-2, None), "ice_cream": (-2, None)},
        "words": [_w(_GROUP, 3, "Family-style dining (thali, multi-cuisine or family restaurant)"),
                  _w(r"\bbar\b|\bpub\b|lounge|brew", -2, None),
                  _w(_GARDEN, 1, "Open-air seating")],
        "tags": [("wheelchair", _YES, 1, "Wheelchair accessible"),
                 ("indoor_seating", _YES, 1, "Indoor seating"),
                 ("air_conditioning", _YES, 1, "Air-conditioned"),
                 ("outdoor_seating", _YES, 1, "Outdoor seating"),
                 ("reservation", _RESERVE, 1, "Takes reservations"),
                 ("diet:vegetarian", {"yes", "only"}, 1, "Vegetarian dishes available")],
        "capacity": (30, 2, "Seats a big family"),
    },
    "friends gathering": {
        "hint": "friends hangout group lively atmosphere",
        "amenity": {"restaurant": (2, "Sit-down restaurant"), "cafe": (3, "Cafe, good for a hangout"),
                    "fast_food": (1, "Casual quick-service place"), "food_court": (1, "Food court"),
                    "bakery": (0, None), "ice_cream": (1, "Ice-cream hangout")},
        "words": [_w(_LOUNGE, 3, "Hangout-style name (cafe, lounge, brew, junction)"),
                  _w(r"pizza|burger|grill|bbq|barbe?cue|momo|shake|arcade|gaming", 2, "Popular hangout food"),
                  _w(_GARDEN, 1, "Open-air seating")],
        "tags": [("outdoor_seating", _YES, 2, "Outdoor seating"),
                 ("live_music", _YES, 2, "Live music"),
                 ("internet_access", {"wlan", "yes", "wired"}, 1, "Wi-Fi available"),
                 ("reservation", _RESERVE, 1, "Takes reservations")],
    },
    "business meeting": {
        "hint": "business meeting lunch quiet comfortable seating",
        "amenity": {"restaurant": (3, "Sit-down restaurant"), "cafe": (2, "Cafe, easy for a meeting"),
                    "fast_food": (-4, None), "food_court": (-4, None), "bakery": (-2, None), "ice_cream": (-3, None)},
        "words": [_w(r"hotel|lounge|bistro|executive|business|\bsuites?\b|\binn\b|\bgrand\b|\bclub\b", 2,
                     "Hotel or lounge style, usually quieter"),
                  _w(r"caf[eé]|coffee", 1, "Coffee-shop style meeting spot"),
                  _w(_QUICK, -4, None), _w(_PARTY + r"|play|arcade|gaming", -2, None)],
        "tags": [("internet_access", {"wlan", "yes", "wired"}, 3, "Wi-Fi available"),
                 ("air_conditioning", _YES, 2, "Air-conditioned"),
                 ("reservation", _RESERVE, 3, "Takes reservations"),
                 ("indoor_seating", _YES, 1, "Indoor seating"),
                 ("wheelchair", _YES, 1, "Wheelchair accessible")],
    },
    "graduation party": {
        "hint": "graduation celebration party group dining",
        "amenity": {"restaurant": (2, "Sit-down restaurant"), "cafe": (1, "Cafe"),
                    "fast_food": (-1, None), "food_court": (-2, None), "bakery": (-2, None), "ice_cream": (-1, None)},
        "words": [_w(_PARTY, 3, "Name suggests a party, banquet or buffet space"),
                  _w(r"pizza|grill|bbq|barbe?cue|multi[\s-]*cuisine|family", 2, "Group-friendly menu or style"),
                  _w(_GARDEN, 2, "Garden, terrace or rooftop setting"),
                  _w(_QUICK, -2, None)],
        "tags": [("outdoor_seating", _YES, 1, "Outdoor seating"),
                 ("reservation", _RESERVE, 2, "Takes reservations"),
                 ("live_music", _YES, 1, "Live music")],
        "capacity": (40, 3, "Large seating capacity"),
    },
    "casual outing": {
        "hint": "casual outing relaxed good food",
        "amenity": {"restaurant": (1, "Restaurant"), "cafe": (2, "Cafe"), "fast_food": (2, "Quick, casual place"),
                    "food_court": (1, "Food court"), "bakery": (1, None), "ice_cream": (2, "Ice-cream stop")},
        "words": [_w(_LOUNGE, 2, "Relaxed hangout-style name"),
                  _w(_QUICK, 1, "Casual local favourite")],
        "tags": [("outdoor_seating", _YES, 1, "Outdoor seating")],
    },
}
GENERIC_PROFILE = PROFILES["casual outing"]


def normalize_occasion(text: str) -> str:
    return " ".join((text or "").casefold().split())


def profile_for(occasion: str) -> dict:
    """The scoring profile for an occasion; unknown text falls back to a casual outing."""
    return PROFILES.get(normalize_occasion(occasion), GENERIC_PROFILE)


def fit_label(points: int) -> str:
    if points >= 6:
        return "Great fit"
    if points >= 3:
        return "Good fit"
    if points >= 1:
        return "Possible fit"
    return "Basic match"


BIG_GROUP = 8               # from this many people, seating and group-friendly places matter
LOW_BUDGET = 400            # INR per person
HIGH_BUDGET = 1500


def _group_points(tags: dict, name: str, people: int) -> list[tuple[int, str | None]]:
    """Extra points for a group of `people` (only meaningful for a big group)."""
    out = []
    cap = _capacity(tags)
    if cap is not None:
        if cap >= people:
            out.append((3, f"Seats about {cap}, enough for {people} people"))
        else:
            out.append((-3, None))                       # too small for the group
    if re.search(_PARTY + r"|" + _GROUP, name, re.I):
        out.append((2, f"Banquet, buffet or family-style place that suits a group of {people}"))
    if people >= 12 and tags.get("amenity") in {"fast_food", "food_court", "bakery", "ice_cream"}:
        out.append((-1, None))
    return out


def _budget_points(tags: dict, name: str, budget: int) -> list[tuple[int, str | None]]:
    """Extra points from the budget per person. There are no prices on the map, so this is an
    estimate from the kind of place and its name, and the reason says so."""
    out = []
    amenity = tags.get("amenity")
    upscale = re.search(_UPSCALE + r"|" + _ROMANTIC, name, re.I)
    if budget < LOW_BUDGET:
        if amenity in {"cafe", "fast_food"} or re.search(_QUICK, name, re.I):
            out.append((2, f"Casual place, likely to fit a budget of about \u20b9{budget} per person"))
        if upscale:
            out.append((-2, None))
    elif budget >= HIGH_BUDGET:
        if upscale:
            out.append((2, f"Upscale-sounding place, in line with a budget of about \u20b9{budget} per person"))
        if amenity in {"fast_food", "food_court"}:
            out.append((-1, None))
    return out


def _capacity(tags: dict) -> int | None:
    m = re.match(r"\s*(\d{1,5})", str(tags.get("capacity") or ""))
    return int(m.group(1)) if m else None


def score_for_occasion(row: dict, profile: dict, people: int | None = None,
                       budget: int | None = None) -> tuple[int, list[str]]:
    """-> (points, up to MAX_REASONS plain-English reasons, best first). Uses row["Tags"]."""
    tags = row.get("Tags") or {}
    name = row.get("Restaurant Name") or ""
    points, found = 0, []

    def add(p: int, why: str | None):
        nonlocal points
        points += p
        if p > 0 and why:
            found.append((p, why))

    add(*profile["amenity"].get(tags.get("amenity"), (0, None)))
    for pattern, p, why in profile["words"]:
        if pattern.search(name):
            add(p, why)
    for key, wanted, p, why in profile["tags"]:
        if str(tags.get(key, "")).casefold() in wanted:
            add(p, why)
    if profile.get("capacity"):
        minimum, p, why = profile["capacity"]
        cap = _capacity(tags)
        if cap is not None and cap >= minimum:
            add(p, f"{why} (about {cap})")
    if profile.get("cuisines"):
        cuisines, p, why = profile["cuisines"]
        listed = {c.strip().casefold() for c in str(tags.get("cuisine") or "").replace(",", ";").split(";")}
        if listed & cuisines:
            add(p, why)

    if people and people >= BIG_GROUP:
        for p, why in _group_points(tags, name, people):
            add(p, why)
    if budget:
        for p, why in _budget_points(tags, name, budget):
            add(p, why)

    reasons, seen = [], set()
    for _, why in sorted(found, key=lambda item: -item[0]):
        if why not in seen:
            seen.add(why)
            reasons.append(why)
    return points, reasons[:MAX_REASONS]


def search_occasion_restaurants(location, occasion, food=None, user_coordinates=None, ai=None,
                                max_results=30, people=None, budget=None):
    """
    Restaurants ranked for an occasion.

    -> {"occasion": str, "restaurants": [rows], "web_picks": [...], "stats": {...},
        "web": {"available": bool, "reason": str | None}}

    Rows have the normal search fields plus "Occasion Fit", "Occasion Reasons" and, when a web page
    recommended the place, "Occasion Source". Raises ValueError for missing input and
    osm_places.OSMError when the free map servers cannot be reached.
    `people` (group size) and `budget` (INR per person) adjust the points; they are optional.
    """
    if not location or not location.strip():
        raise ValueError("Please provide a location.")
    if not occasion or not occasion.strip():
        raise ValueError("Please provide an occasion.")

    title = " ".join(occasion.split())
    profile = profile_for(title)
    people = people if isinstance(people, int) and not isinstance(people, bool) and people > 0 else None
    budget = budget if isinstance(budget, int) and not isinstance(budget, bool) and budget > 0 else None
    food_text = " ".join((food or "").split()) or "any cuisine"

    terms = osm_places.AUTO_TERMS
    if ai is not None and ai.can_expand and not osm_places.food_is_known(food_text):
        expanded = ai.expand_food_terms(food_text)      # Groq understands cravings the keyword list does not
        if expanded:
            terms = expanded

    rows, stats = osm_places.search_places_with_stats(
        location.strip(), food_text, user_coordinates, max_results=CANDIDATES, terms=terms,
        include_possible=True, keep_tags=True)

    web = {"available": False, "reason": "not_configured", "picks": []}
    if ai is not None:
        try:
            hint = profile["hint"]
            if people:
                hint += f" group of {people} people"
            if budget:
                hint += f" budget around INR {round(budget, -2) or budget} per person"
            web = ai.occasion_picks(location.strip(), title, hint, food_text)
        except Exception:                                # the web layer must never break the search
            logging.exception("Occasion web lookup failed")
            web = {"available": True, "reason": "search_failed", "picks": []}

    # 1) map signals
    scored = []
    for index, row in enumerate(rows):
        points, reasons = score_for_occasion(row, profile, people, budget)
        scored.append({"row": row, "points": points, "reasons": reasons, "source": None, "index": index})

    # 2) web recommendations: attach to the best-matching map restaurant, list the rest separately
    web_only = []
    for pick in web.get("picks") or []:
        best, best_score = None, 0
        for item in scored:
            score = osm_places.name_match_score(pick["name"], item["row"].get("Restaurant Name"))
            if score > best_score:
                best, best_score = item, score
        if best is not None and best_score >= 85:
            if best["source"] is None:                   # first (best) recommendation wins
                best["points"] += WEB_BONUS
                why = f"Recommended for {title.lower()} on {pick['source_name']}"
                if pick.get("reason"):
                    why += f": {pick['reason']}"
                best["reasons"].insert(0, why)
                best["reasons"] = best["reasons"][:MAX_REASONS]
                best["source"] = {"name": pick["source_name"], "url": pick["source_url"]}
        else:
            web_only.append({k: pick.get(k) for k in ("name", "reason", "source_url", "source_name")})

    # 3) rank: confirmed cuisine matches first, then occasion points; ties keep the map order
    scored.sort(key=lambda it: (it["row"].get("Match") != "match", -it["points"], it["index"]))
    out = []
    for item in scored[:max_results]:
        row = dict(item["row"])
        row.pop("Tags", None)
        row["Occasion Fit"] = fit_label(item["points"])
        row["Occasion Points"] = item["points"]
        row["Occasion Reasons"] = item["reasons"]
        if item["source"]:
            row["Occasion Source"] = item["source"]
        out.append(row)

    return {"occasion": title, "restaurants": out, "web_picks": web_only[:MAX_WEB_ONLY], "stats": dict(stats),
            "people": people, "budget": budget,
            "web": {"available": bool(web.get("available")), "reason": web.get("reason")}}

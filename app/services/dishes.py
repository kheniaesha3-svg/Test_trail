"""
Best dishes of a restaurant, worked out from what its customers wrote.

No extra API credits are used: the reviews are the ones the review panel already loaded.

For every review we
  1. find dish names (a built-in dictionary of common dishes, plus - when Groq is configured -
     dishes the dictionary does not know, each of which must appear word for word in the review),
  2. judge how the reviewer felt about THAT dish (words near the dish name such as "delicious" or
     "bland", with "not good" handled, and the reviewer's star rating when the text is neutral),
  3. combine all reviews into  Loved / Mixed / Skip  per dish.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time

# ----------------------------------------------------------------------------------------
# Dish dictionary (lower case). Longest names are tried first, so "paneer butter masala" wins
# over "paneer" and "masala dosa" wins over "dosa".
# ----------------------------------------------------------------------------------------
DISH_NAMES = """
thali; gujarati thali; kathiyawadi thali; rajasthani thali; punjabi thali; undhiyu; dhokla; khaman;
khandvi; fafda; jalebi; thepla; handvo; patra; muthia; sev tameta; sev khamani; locho; khichdi;
kadhi; kadhi khichdi; dal dhokli; basundi; shrikhand; puran poli; farsan; ganthiya; bhakri; rotla;
ringan olo; sev usal; dabeli; kutchi dabeli; gathiya;
paneer butter masala; butter chicken; dal makhani; dal tadka; dal fry; kadhai paneer; kadai paneer;
palak paneer; shahi paneer; paneer tikka; paneer tikka masala; malai kofta; chole bhature;
chole kulche; rajma chawal; rajma; aloo paratha; paratha; butter naan; garlic naan; naan;
tandoori roti; butter roti; roti; kulcha; amritsari kulcha; tandoori chicken; chicken tikka;
seekh kebab; kebab; biryani; veg biryani; chicken biryani; hyderabadi biryani; pulao; jeera rice;
raita; papad; veg kolhapuri; kolhapuri; chicken curry; mutton curry; fish curry; korma; paneer;
pav bhaji; vada pav; misal pav; pani puri; bhel puri; sev puri; dahi puri; ragda pattice;
aloo tikki; samosa; kachori; dahi vada; chaat; papdi chaat; frankie; kathi roll; momos;
dosa; masala dosa; mysore masala dosa; rava dosa; paper dosa; set dosa; idli; sambar; medu vada;
uttapam; upma; filter coffee;
manchurian; veg manchurian; gobi manchurian; noodles; hakka noodles; chowmein; chow mein;
fried rice; schezwan fried rice; spring roll; chilli paneer; chilli chicken; hot and sour soup;
manchow soup; sweet corn soup; soup; dimsum; dim sum;
pizza; margherita pizza; farmhouse pizza; pasta; white sauce pasta; red sauce pasta; alfredo;
lasagna; garlic bread; burger; veg burger; cheese burger; french fries; fries; sandwich;
grilled sandwich; club sandwich; wrap; nachos; sizzler; shawarma; hot dog;
poha; omelette; pancake; waffle;
gulab jamun; rasmalai; rasgulla; kulfi; ice cream; falooda; brownie; sizzling brownie; cake;
pastry; cheesecake; kheer; halwa; gajar halwa; sundae;
lassi; chaas; buttermilk; masala chai; chai; tea; cold coffee; coffee; cappuccino; latte;
milkshake; shake; mojito; lemonade; nimbu pani; sugarcane juice; juice; mocktail; thandai
"""

# Different spellings of the same dish -> one display name (keys have no spaces/hyphens).
ALIASES = {
    "chowmein": "Chow Mein", "kadaipaneer": "Kadhai Paneer", "kadhaipaneer": "Kadhai Paneer",
    "dimsum": "Dim Sum", "frenchfries": "French Fries", "fries": "French Fries",
    "buttermilk": "Chaas", "gathiya": "Ganthiya", "chaat": "Chaat", "hotdog": "Hot Dog",
}

_NAMES = sorted({n.strip() for n in DISH_NAMES.replace("\n", " ").split(";") if n.strip()},
                key=lambda n: (-len(n), n))


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _title(text: str) -> str:
    return " ".join(w.capitalize() for w in re.split(r"[\s-]+", text.strip()) if w)


CANON = {}
for _n in _NAMES:
    CANON.setdefault(_key(_n), _title(_n))          # "pavbhaji" -> "Pav Bhaji"


def _display(text: str) -> str:
    k = _key(text)
    return ALIASES.get(k) or CANON.get(k) or _title(text)


def _name_pattern(name: str) -> str:
    return r"[\s-]?".join(re.escape(part) for part in name.split())


DISH_RE = re.compile(
    r"(?<![a-z0-9])(" + "|".join(_name_pattern(n) for n in _NAMES) + r")(?:s|es)?(?![a-z0-9])")

# ----------------------------------------------------------------------------------------
# Sentiment words
# ----------------------------------------------------------------------------------------
POS_WORDS = {
    "delicious", "tasty", "yummy", "amazing", "awesome", "excellent", "superb", "fantastic",
    "great", "good", "best", "loved", "love", "loving", "perfect", "perfectly", "fresh",
    "flavourful", "flavorful", "authentic", "mouthwatering", "scrumptious", "divine", "heavenly",
    "soft", "crispy", "crunchy", "juicy", "rich", "creamy", "wonderful", "outstanding",
    "recommend", "recommended", "favourite", "favorite", "enjoyed", "delightful", "nice",
    "appetizing", "tastiest", "flavoursome", "lovely", "worth", "yum", "bomb", "fabulous",
}
NEG_WORDS = {
    "bad", "bland", "tasteless", "stale", "cold", "oily", "greasy", "salty", "overcooked",
    "undercooked", "raw", "dry", "hard", "chewy", "soggy", "burnt", "burned", "awful", "horrible",
    "terrible", "worst", "disappointing", "disappointed", "disappointment", "poor", "mediocre",
    "overpriced", "bitter", "smelly", "rubbery", "spoiled", "rotten", "inedible", "pathetic",
    "avoid", "flavourless", "flavorless", "watery", "lukewarm", "unhygienic", "yuck", "gross",
}
NEGATORS = {
    "not", "no", "never", "isn't", "wasn't", "weren't", "aren't", "don't", "didn't", "doesn't",
    "wouldn't", "couldn't", "can't", "won't", "hardly", "barely", "without", "neither", "nor",
    "isnt", "wasnt", "dont", "didnt", "cant",
}
POS_PHRASES = re.compile(
    r"must[\s-]?try|finger[\s-]?licking|mouth[\s-]?watering|lip[\s-]?smacking|to die for"
    r"|out of this world|value for money")
NEG_PHRASES = re.compile(r"too (?:sweet|oily|salty|spicy|dry|bland)|too much oil|waste of money|nothing special")

_TOKEN = re.compile(r"[a-z']+")
_CLAUSES = re.compile(r"(?<=[.!?;])\s+|\n+|\s+(?:but|although|though|however|whereas)\s+", re.I)
NEAR = 45          # a sentiment word counts for a dish only when it is this close (characters)

LOVED_AT, SKIP_AT = 0.5, -0.5
MAX_DISHES = 10


def _sentiment_hits(clause: str) -> list[tuple[int, int]]:
    """[(position, +1/-1)] for the opinion words in a lower-case clause, negation applied."""
    hits = []
    tokens = [(m.start(), m.group()) for m in _TOKEN.finditer(clause)]
    for i, (pos, word) in enumerate(tokens):
        value = 1 if word in POS_WORDS else -1 if word in NEG_WORDS else 0
        if not value:
            continue
        if any(t in NEGATORS for _, t in tokens[max(0, i - 3):i]):
            value = -value                                    # "not good", "not bad"
        hits.append((pos, value))
    hits += [(m.start(), 1) for m in POS_PHRASES.finditer(clause)]
    hits += [(m.start(), -1) for m in NEG_PHRASES.finditer(clause)]
    return hits


def _distance(pos: int, start: int, end: int) -> int:
    return 0 if start <= pos < end else min(abs(pos - end), abs(start - pos))


def _star_fallback(rating) -> float:
    """Neutral text: lean on the reviewer's stars (a 5-star review that names a dish is mild praise)."""
    if isinstance(rating, (int, float)):
        return 0.5 if rating >= 4 else -0.5 if rating <= 2 else 0.0
    return 0.0


def _review_mentions(review: dict) -> dict[str, dict]:
    """{dish name: {"score": float, "quote": str}} for one review."""
    text = (review.get("text") or "").replace("’", "'")
    found: dict[str, list[tuple[float, str]]] = {}
    for clause in _CLAUSES.split(text):
        if not clause or not clause.strip():
            continue
        low = clause.lower()
        spans = [(m.start(), m.end(), _display(m.group(1))) for m in DISH_RE.finditer(low)]
        if not spans:
            continue
        sums = {name: 0 for _, _, name in spans}
        for pos, value in _sentiment_hits(low):
            start, end, name = min(spans, key=lambda s: _distance(pos, s[0], s[1]))
            if _distance(pos, start, end) <= NEAR:
                sums[name] += value
        for name, total in sums.items():
            score = max(-1.0, min(1.0, float(total))) if total else _star_fallback(review.get("rating"))
            found.setdefault(name, []).append((score, clause.strip()))
    out = {}
    for name, items in found.items():
        score = sum(s for s, _ in items) / len(items)
        best = max(items, key=lambda it: it[0]) if score >= 0 else min(items, key=lambda it: it[0])
        out[name] = {"score": score, "quote": best[1]}
    return out


def _short(text: str, limit: int = 140) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def analyze(reviews: list[dict], ai_mentions: list[dict] | None = None) -> dict:
    """Dish verdicts from a list of normalised reviews (dicts with "text" and "rating")."""
    per_review = [_review_mentions(r) for r in reviews]

    for item in ai_mentions or []:                       # dishes the dictionary did not know
        idx, dish = item.get("review"), item.get("dish")
        if not isinstance(idx, int) or not 0 <= idx < len(reviews) or not isinstance(dish, str):
            continue
        key = _key(dish)
        if not key or any(key in _key(n) or _key(n) in key for n in per_review[idx]):
            continue
        quote = next((c.strip() for c in _CLAUSES.split(reviews[idx].get("text") or "")
                      if c and key in _key(c)), "")
        per_review[idx][_display(dish)] = {"score": float(item.get("score") or 0.0), "quote": quote}

    table: dict[str, dict] = {}
    for review, mentions in zip(reviews, per_review):
        for name, m in mentions.items():
            row = table.setdefault(name, {"scores": [], "ratings": [], "quotes": []})
            row["scores"].append(m["score"])
            if isinstance(review.get("rating"), (int, float)):
                row["ratings"].append(review["rating"])
            row["quotes"].append((m["score"], m["quote"]))

    dishes = []
    for name, row in table.items():
        net = sum(row["scores"]) / len(row["scores"])
        verdict = "loved" if net >= LOVED_AT else "skip" if net <= SKIP_AT else "mixed"
        pick = max(row["quotes"], key=lambda q: q[0]) if verdict != "skip" else min(row["quotes"], key=lambda q: q[0])
        dishes.append({
            "name": name,
            "verdict": verdict,
            "mentions": len(row["scores"]),
            "avg_rating": round(sum(row["ratings"]) / len(row["ratings"]), 1) if row["ratings"] else None,
            "score": round(net, 2),
            "quote": _short(pick[1]) if pick[1] else None,
        })
    order = {"loved": 0, "mixed": 1, "skip": 2}
    dishes.sort(key=lambda d: (order[d["verdict"]], -d["score"], -d["mentions"], -(d["avg_rating"] or 0), d["name"]))
    dishes = dishes[:MAX_DISHES]
    return {
        "dishes": dishes,
        "best": [d["name"] for d in dishes if d["verdict"] == "loved"][:3],
        "skip": [d["name"] for d in dishes if d["verdict"] == "skip"],
        "reviews_used": len(reviews),
        "reviews_with_dishes": sum(1 for m in per_review if m),
    }


# ----------------------------------------------------------------------------------------
# Public entry point used by the web app
# ----------------------------------------------------------------------------------------
_AI_TTL = 6 * 60 * 60
_ai_cache: dict[str, tuple[float, list[dict]]] = {}
_ai_lock = threading.Lock()


def _ai_mentions(reviews: list[dict], ai) -> list[dict]:
    """Extra dishes found by the AI. Cached so re-opening a panel costs nothing; never raises."""
    key = hashlib.sha1("\x00".join(r["text"] for r in reviews).encode("utf-8")).hexdigest()
    now = time.monotonic()
    with _ai_lock:
        hit = _ai_cache.get(key)
        if hit and now - hit[0] < _AI_TTL:
            return hit[1]
    try:
        found = ai.extract_dishes([r["text"] for r in reviews])
    except Exception:                                        # the feature must never break the panel
        logging.exception("AI dish extraction failed")
        return []
    if found is None:                                        # transient failure: try again next time
        return []
    with _ai_lock:
        if len(_ai_cache) > 300:
            _ai_cache.pop(next(iter(_ai_cache)))
        _ai_cache[key] = (now, found)
    return found


def dish_insights(reviews: list[dict], ai=None) -> dict:
    """Best / mixed / skip dishes from a restaurant's customer reviews."""
    usable = [r for r in reviews or [] if isinstance(r, dict) and (r.get("text") or "").strip()]
    extra = []
    if usable and ai is not None and getattr(ai, "can_expand", False):
        extra = _ai_mentions(usable, ai)
    result = analyze(usable, extra)
    result["ai_assisted"] = bool(extra)
    return result

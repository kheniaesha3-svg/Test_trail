"""
Groq + Tavily features. OpenStreetMap stays the source of truth for WHICH
restaurants exist; these two services add what OSM cannot:

1. Tavily web search  -> published pages about ONE restaurant (snippets).
2. Veg / non-veg      -> read from those snippets with plain pattern matching
                         (works even if Groq is down or rate limited).
3. Rating             -> Groq LLM may only copy a rating that is explicitly
                         written in a snippet naming that restaurant; the code
                         then re-checks the number against the snippet text.
4. Groq LLM           -> understands free-text cravings ("something spicy").

Everything is optional: with no keys the app still works (OSM only).
Failures are never cached (a rate-limit hiccup must not hide a rating for a day).
"""
import json
import logging
import os
import re
import threading
import time
from datetime import date
from urllib.parse import urlparse

from app import config

DEFAULT_MODEL = "openai/gpt-oss-20b"
RATING_CACHE_TTL = 24 * 60 * 60
MAX_SOURCES = 4            # snippets sent to the model (keeps token usage small)
SNIPPET_CHARS = 450

NAME_STOPWORDS = {
    "the", "and", "restaurant", "restaurants", "cafe", "cafes", "hotel", "family",
    "bar", "kitchen", "foods", "food", "pvt", "ltd", "of", "in", "at", "&",
}

# --- veg / non-veg patterns used on web snippets ---------------------------------
PURE_VEG_RE = re.compile(
    r"pure[\s-]*veg|100\s*%\s*veg|only\s+veg|veg\s+only|exclusively\s+vegetarian"
    r"|vegetarian\s+(?:restaurant|only|cuisine)|\bjain\b|\bshuddh?\b", re.I)
BOTH_LABEL_RE = re.compile(
    r"\bveg(?:etarian)?\b\s*(?:&|and|/|\+|or)\s*non[\s-]*veg|both\s+veg", re.I)
NONVEG_LABEL_RE = re.compile(r"non[\s-]*veg", re.I)
VEG_WORD_RE = re.compile(r"\bveg(?:etarian)?\b|paneer", re.I)
MEAT_RE = re.compile(
    r"\bchicken\b|\bmutton\b|\blamb\b|\bfish\b|\bprawns?\b|\bseafood\b|\bkebabs?\b"
    r"|\bmeat\b|\bbeef\b|\bpork\b|\bsteak\b", re.I)


class LimitReached(RuntimeError):
    pass


def parse_json_object(text: str) -> dict:
    """Tolerant JSON parsing: strips code fences and surrounding chatter."""
    text = (text or "").strip()
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.IGNORECASE)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("No JSON object in model output.")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("Model output is not a JSON object.")
    return data


def significant_tokens(name: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", name.casefold())
    keep = [t for t in tokens if len(t) >= 3 and t not in NAME_STOPWORDS]
    return keep or tokens


def name_matches(name: str, text: str) -> bool:
    """Does this snippet really talk about this restaurant?"""
    tokens = significant_tokens(name)
    if not tokens:
        return False
    haystack = text.casefold()
    # Whole words only: "raj" must not match inside "Rajkot" or "Rajasthani".
    hits = sum(1 for t in tokens
               if re.search(rf"(?<![a-z0-9]){re.escape(t)}(?:s|es)?(?![a-z0-9])", haystack))
    needed = len(tokens) if len(tokens) <= 2 else max(2, int(len(tokens) * 0.6 + 0.5))
    return hits >= needed


def number_in_text(value: float, text: str) -> bool:
    """Is the rating literally written in the snippet (4.5 or 4,5)?"""
    candidates = {f"{value:g}", f"{value:.1f}"}
    for c in candidates:
        for form in (c, c.replace(".", ",")):
            if re.search(rf"(?<![\d.,]){re.escape(form)}(?![\d])", text):
                return True
    return False


NONVEG_ONLY_RE = re.compile(
    r"non[\s-]*veg(?:etarian)?\s+(?:only|restaurant|specialist)"
    r"|(?:chicken|mutton|fish|seafood|kebab|steak)\s+(?:restaurant|house|specialist)", re.I)


def detect_food_type(sources: list[dict], name: str = "") -> dict | None:
    """
    Veg / non-veg from snippets that really mention the restaurant - EXPLICIT evidence only:
      * pure veg      : "pure veg", "only veg", "Jain" ... and no meat / non-veg words
      * both          : "veg & non-veg" AND meat dishes named in the same snippet
                        (a bare "Veg / Non-Veg" is usually a website filter, so it is ignored)
      * non-veg       : "non-veg restaurant", "chicken house" ...
    The restaurant's own name is blanked out first. Anything mixed or conflicting returns None.
    """
    pure, both, nonveg = [], [], []
    for s in sources:
        text = re.sub(re.escape(name), " ", s["blob"], flags=re.I) if name else s["blob"]
        explicit_both = bool(BOTH_LABEL_RE.search(text))
        rest = BOTH_LABEL_RE.sub(" ", text)          # "veg & non-veg" must not count as a non-veg word
        has_meat = bool(MEAT_RE.search(rest))
        has_nonveg_label = bool(NONVEG_LABEL_RE.search(rest))

        if PURE_VEG_RE.search(rest) and not has_meat and not has_nonveg_label:
            pure.append(s)
        elif explicit_both and has_meat:
            both.append(s)
        elif NONVEG_ONLY_RE.search(rest) and not VEG_WORD_RE.search(rest):
            nonveg.append(s)

    groups = [(k, g) for k, g in (("veg", pure), ("both", both), ("nonveg", nonveg)) if g]
    if len(groups) != 1:
        return None                                   # no evidence, or conflicting evidence
    kind, items = groups[0]
    source = items[0]
    return {
        "food_type": kind,
        "food_confidence": "confirmed",
        "food_source_url": source["url"],
        "food_source_name": urlparse(source["url"]).netloc.removeprefix("www.") or "web",
    }


class AIServices:
    def __init__(self, tavily_client=None, groq_client=None, model=DEFAULT_MODEL,
                 daily_limit=100, groq_concurrency=2):
        self.tavily = tavily_client
        self.groq = groq_client
        self.model = model
        self.daily_limit = daily_limit
        self._rating_cache: dict[tuple, tuple[float, dict]] = {}
        self._lock = threading.Lock()
        self._groq_slots = threading.Semaphore(groq_concurrency)
        self._day = date.today()
        self._used_today = 0

    # ---- capability flags -------------------------------------------------
    @property
    def can_lookup(self) -> bool:          # Tavily alone is enough for veg / non-veg
        return self.tavily is not None

    @property
    def can_rate(self) -> bool:
        return self.tavily is not None and self.groq is not None

    @property
    def can_expand(self) -> bool:
        return self.groq is not None

    @property
    def lookups_used_today(self) -> int:
        return self._used_today if date.today() == self._day else 0

    # ---- Groq helper (retries once on rate limits, roomy token budget) ---------
    def _create_completion(self, **kwargs):
        try:
            return self.groq.chat.completions.create(**kwargs)
        except TypeError:
            kwargs.pop("reasoning_effort", None)       # older SDK without that argument
            return self.groq.chat.completions.create(**kwargs)

    def _chat_json(self, system: str, user: str) -> dict:
        kwargs = dict(
            model=self.model,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            temperature=0,
            # Reasoning models (gpt-oss) spend tokens "thinking" before the JSON answer:
            # a small limit gives an EMPTY reply, so the budget is generous.
            max_completion_tokens=4000,
        )
        if "gpt-oss" in self.model:
            kwargs["reasoning_effort"] = "low"

        with self._groq_slots:
            for attempt in (1, 2):
                try:
                    response = self._create_completion(**kwargs)
                    break
                except Exception as exc:
                    if attempt == 1 and getattr(exc, "status_code", None) == 429:
                        logging.warning("Groq rate limit hit, retrying once in 3 s")
                        time.sleep(3)
                        continue
                    raise

        if not response.choices:
            raise ValueError("Groq returned no choices.")
        choice = response.choices[0]
        content = (choice.message.content or "").strip()
        if not content:
            raise ValueError(f"Groq returned an empty answer (finish_reason={choice.finish_reason}).")
        return parse_json_object(content)

    # ---- free-text cuisine understanding ---------------------------------
    def expand_food_terms(self, food: str) -> list[str] | None:
        if not self.can_expand:
            return None
        try:
            data = self._chat_json(
                "You help a restaurant finder for Gujarat, India. Return JSON only.",
                f"A diner typed this craving: {json.dumps(food)}.\n"
                'Return {"terms": [...]} with up to 8 lowercase search terms that would '
                "appear in OpenStreetMap cuisine tags or restaurant names for this craving. "
                "Use underscores for multi-word cuisine tags (e.g. north_indian). "
                "Use only plain letters, digits, underscores, hyphens or spaces.",
            )
        except Exception:
            logging.exception("Groq cuisine expansion failed")
            return None
        terms = []
        for t in data.get("terms", []) if isinstance(data.get("terms"), list) else []:
            if isinstance(t, str) and re.fullmatch(r"[a-z0-9_\- ]{2,30}", t.strip().lower()):
                terms.append(t.strip().lower())
        return list(dict.fromkeys(terms))[:10] or None

    # ---- dishes named in customer reviews -----------------------------------
    GENERIC_DISH_WORDS = {"food", "meal", "meals", "menu", "dish", "dishes", "item", "items", "starter",
                          "starters", "dinner", "lunch", "breakfast", "buffet", "order", "drinks", "drink",
                          "taste", "service", "ambience", "staff", "place", "dessert", "desserts"}

    def extract_dishes(self, texts: list[str]) -> list[dict] | None:
        """
        Dishes that customers name in `texts` (review texts) and how they felt about each one.
        -> [{"review": index, "dish": str, "score": 1 | 0 | -1}], or None when the lookup could not run.
        Anti-hallucination: a dish is kept only if its name appears word for word in that review.
        """
        if not self.can_expand or not texts:
            return None
        listing = "\n\n".join(f"[{i}] {t[:600]}" for i, t in enumerate(texts[:8]))
        try:
            self._spend_credit()
        except LimitReached:
            return None
        try:
            data = self._chat_json(
                "You extract facts from customer reviews of a restaurant. Never guess. Return JSON only.",
                f"Reviews:\n{listing}\n\n"
                "List every specific dish or drink that a review names (not generic words such as food, "
                "meal, menu, service). For each give the review number, the dish name exactly as written "
                "in that review, and how that reviewer felt about THAT dish: positive, negative or mixed. "
                'Return {"dishes": [{"review": 0, "dish": "...", "sentiment": "positive"}]}. '
                'If no dish is named return {"dishes": []}.',
            )
        except Exception:
            logging.exception("Groq dish extraction failed")
            return None

        scores = {"positive": 1, "negative": -1, "mixed": 0}
        found, seen = [], set()
        for item in data.get("dishes", []) if isinstance(data.get("dishes"), list) else []:
            if not isinstance(item, dict):
                continue
            idx, dish, mood = item.get("review"), item.get("dish"), item.get("sentiment")
            if isinstance(idx, bool) or not isinstance(idx, int) or not 0 <= idx < len(texts[:8]):
                continue
            if not isinstance(dish, str) or mood not in scores:
                continue
            dish = " ".join(dish.split())
            if not re.fullmatch(r"[A-Za-z][A-Za-z '&\-]{1,39}", dish) or dish.lower() in self.GENERIC_DISH_WORDS:
                continue
            if not re.search(rf"(?<![a-z0-9]){re.escape(dish.lower())}(?:s|es)?(?![a-z0-9])", texts[idx].lower()):
                continue                                   # not literally written in the review
            if (idx, dish.lower()) in seen:
                continue
            seen.add((idx, dish.lower()))
            found.append({"review": idx, "dish": dish, "score": scores[mood]})
        return found

    # ---- quota ------------------------------------------------------------
    def _spend_credit(self):
        with self._lock:
            if date.today() != self._day:
                self._day, self._used_today = date.today(), 0
            if self._used_today >= self.daily_limit:
                raise LimitReached("Daily lookup limit reached.")
            self._used_today += 1

    # ---- rating + veg/non-veg lookup ------------------------------------
    def lookup_rating(self, name: str, location: str) -> dict:
        """
        -> {"found": bool (a rating was verified), "reason": str|None, ...rating fields...,
            "food_type": ... (when found)}
        `reason` explains a missing rating: not_configured, search_failed,
        no_matching_results, no_rating_published, model_failed, groq_not_configured.
        """
        if not self.can_lookup:
            return {"found": False, "reason": "not_configured"}

        key = (name.casefold().strip(), location.casefold().strip())
        with self._lock:
            hit = self._rating_cache.get(key)
            if hit and time.monotonic() - hit[0] < RATING_CACHE_TTL:
                return dict(hit[1])

        city_hint = ", ".join(p.strip() for p in location.split(",")[-2:])
        self._spend_credit()
        try:
            response = self.tavily.search(
                query=f"{name} restaurant {city_hint} reviews rating",
                search_depth="basic",
                max_results=6,
                include_raw_content=False,
            )
        except Exception as exc:
            logging.exception("Tavily search failed")
            return {"found": False, "reason": "search_failed", "detail": str(exc)[:200]}

        sources = []
        for item in response.get("results", []):
            blob = f"{item.get('title', '')} {item.get('content', '')}"
            if name_matches(name, blob):
                sources.append({"url": item.get("url", ""), "title": item.get("title", ""),
                                "text": (item.get("content") or "")[:SNIPPET_CHARS], "blob": blob})

        result: dict = {"found": False, "reason": "no_matching_results"}
        cacheable = True

        if sources:
            food = detect_food_type(sources, name)   # pure pattern matching, no Groq needed
            result = {"found": False, "reason": "no_rating_published"}

            if self.groq is None:
                result["reason"] = "groq_not_configured"
            else:
                data = self._extract_rating(name, sources[:MAX_SOURCES])
                if data is None:
                    result["reason"] = "model_failed"
                    cacheable = False                  # transient: let the next search retry
                else:
                    result = self._validate_rating(name, data, sources[:MAX_SOURCES]) or result
            if food:
                result.update(food)

        if cacheable:
            with self._lock:
                if len(self._rating_cache) > 500:
                    self._rating_cache.pop(next(iter(self._rating_cache)))
                self._rating_cache[key] = (time.monotonic(), dict(result))
        return dict(result)

    def _extract_rating(self, name: str, sources: list[dict]) -> dict | None:
        listing = "\n\n".join(f"[{i}] {s['title']}\n{s['text']}" for i, s in enumerate(sources))
        try:
            return self._chat_json(
                "You extract facts from search snippets. Never guess. Return JSON only.",
                f"Restaurant: {json.dumps(name)}\n\nSnippets:\n{listing}\n\n"
                "If a snippet explicitly states a customer rating for THIS restaurant, return "
                '{"rating": <number>, "scale": 5 or 10, "review_count": <integer or null>, '
                '"source": <snippet number>}. Otherwise return {"rating": null}.',
            )
        except Exception:
            logging.exception("Groq rating extraction failed")
            return None

    def _validate_rating(self, name: str, data: dict, sources: list[dict]) -> dict | None:
        rating, source = data.get("rating"), data.get("source")
        if not isinstance(rating, (int, float)) or isinstance(rating, bool):
            return None
        if not isinstance(source, int) or isinstance(source, bool) or not 0 <= source < len(sources):
            return None
        scale = data.get("scale") if data.get("scale") in (5, 10) else 5
        if not 0 < rating <= scale:
            return None
        chosen = sources[source]
        # Anti-hallucination check: the number must literally appear in the source.
        if not number_in_text(float(rating), chosen["blob"]):
            logging.info("Rejected unverifiable rating %s for %s", rating, name)
            return None

        out_of_5 = round(rating / 2 if scale == 10 else rating, 1)
        if not 1 <= out_of_5 <= 5:
            return None
        count = data.get("review_count")
        return {
            "found": True,
            "reason": None,
            "rating": f"{out_of_5:g}/5",
            "review_count": count if isinstance(count, int) and count > 0 else None,
            "source_url": chosen["url"],
            "source_name": urlparse(chosen["url"]).netloc.removeprefix("www.") or "web",
        }

    # ---- restaurants that web pages recommend for an occasion -----------------------------
    OCCASION_CACHE_TTL = 6 * 60 * 60
    _PICK_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 '&.,\-]{1,58}")
    # Article headings ("Top 10 restaurants", "Best places in ...") are not restaurants.
    _LISTICLE_RE = re.compile(
        r"^(?:top|best)\s+(?:\d+|restaurants?|cafes?|places?)\b|^\d+\s+(?:best|top|restaurants?|cafes?|places?)\b", re.I)

    def occasion_picks(self, location: str, occasion: str, hint: str = "", food: str | None = None) -> dict:
        """
        Restaurants that published web pages recommend for an occasion (Tavily finds the pages,
        Groq only copies names out of them).

        -> {"available": bool, "reason": str | None, "picks": [{"name", "reason", "source_url", "source_name"}]}
        `reason` explains an empty list: not_configured, daily_limit, search_failed, no_results,
        model_failed, no_picks.

        Anti-hallucination: a pick is kept only when its name is written word for word in the
        snippet it points to; the source link is always returned so the visitor can check.
        """
        if not self.can_rate:                              # needs Tavily and Groq
            return {"available": False, "reason": "not_configured", "picks": []}

        key = ("occasion", location.casefold().strip(), occasion.casefold().strip(), (food or "").casefold().strip(),
               hint.casefold().strip())
        with self._lock:
            hit = self._rating_cache.get(key)
            if hit and time.monotonic() - hit[0] < self.OCCASION_CACHE_TTL:
                return dict(hit[1])

        try:
            self._spend_credit()
        except LimitReached:
            return {"available": True, "reason": "daily_limit", "picks": []}

        food_part = f" {food}" if food and food.casefold().strip() not in {"any", "any cuisine", "anything"} else ""
        try:
            response = self.tavily.search(
                query=f"best{food_part} restaurants in {location} for {occasion} {hint}".strip(),
                search_depth="basic", max_results=8, include_raw_content=False,
            )
        except Exception:
            logging.exception("Tavily occasion search failed")
            return {"available": True, "reason": "search_failed", "picks": []}

        sources = []
        for item in response.get("results", []):
            if not item.get("url"):
                continue
            title, text = item.get("title", ""), (item.get("content") or "")[:600]
            sources.append({"url": item["url"], "title": title, "text": text, "blob": f"{title} {text}"})

        if not sources:
            result = {"available": True, "reason": "no_results", "picks": []}
        else:
            data = self._extract_occasion_picks(location, occasion, sources)
            if data is None:
                return {"available": True, "reason": "model_failed", "picks": []}   # transient: not cached
            picks = self._validate_picks(data, sources)
            result = {"available": True, "reason": None if picks else "no_picks", "picks": picks}

        with self._lock:
            if len(self._rating_cache) > 500:
                self._rating_cache.pop(next(iter(self._rating_cache)))
            self._rating_cache[key] = (time.monotonic(), dict(result))
        return dict(result)

    def _extract_occasion_picks(self, location: str, occasion: str, sources: list[dict]) -> dict | None:
        listing = "\n\n".join(f"[{i}] {s['title']}\n{s['text']}" for i, s in enumerate(sources))
        try:
            return self._chat_json(
                "You extract facts from search snippets. Never guess. Return JSON only.",
                f"Place: {json.dumps(location)}. Occasion: {json.dumps(occasion)}.\n\nSnippets:\n{listing}\n\n"
                "List the individual restaurants or cafes that a snippet recommends for this occasion in or near "
                "this place. For each give: \"name\" exactly as written in that snippet, \"source\" (the snippet "
                "number) and \"reason\" (at most 15 words, using only what the snippet says). Skip article titles "
                "and list headings such as \"Top 10 restaurants\". "
                'Return {"picks": [{"name": "...", "source": 0, "reason": "..."}]} or {"picks": []}.',
            )
        except Exception:
            logging.exception("Groq occasion extraction failed")
            return None

    _PERMANENT_CLOSURE_RE = re.compile(
        r"\b(?:permanently\s+closed|closed\s+permanently|permanently\s+shut|"
        r"shut\s+down\s+permanently|closed\s+for\s+good|no\s+longer\s+in\s+business|"
        r"ceased\s+operations)\b", re.I)

    @classmethod
    def _source_confirms_permanent_closure(cls, name: str, blob: str) -> bool:
        """Only reject a pick when closure wording appears close to its exact name."""
        text = " ".join(blob.split())
        match = re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", text, re.I)
        if not match:
            return False
        start, end = max(0, match.start() - 140), min(len(text), match.end() + 180)
        context = text[start:end]
        for closure in cls._PERMANENT_CLOSURE_RE.finditer(context):
            # Avoid rejecting explicit corrections such as "not permanently closed".
            before = context[max(0, closure.start() - 24):closure.start()].casefold()
            if re.search(r"\b(?:not|never|isn't|isnt|no evidence of)\s*$", before):
                continue
            return True
        return False

    def _validate_picks(self, data: dict, sources: list[dict]) -> list[dict]:
        """Guardrail: validate structure, source attribution, closure status and reason evidence."""
        out, seen = [], set()
        picks = data.get("picks", []) if isinstance(data, dict) else []
        for item in picks if isinstance(picks, list) else []:
            if not isinstance(item, dict):
                continue
            name, source = item.get("name"), item.get("source")
            if not isinstance(name, str) or isinstance(source, bool) or not isinstance(source, int):
                continue
            if not 0 <= source < len(sources):
                continue
            name = " ".join(name.split())
            if not self._PICK_NAME_RE.fullmatch(name) or self._LISTICLE_RE.search(name):
                continue
            blob = " ".join(sources[source].get("blob", "").split()).casefold()
            if not re.search(rf"(?<![a-z0-9]){re.escape(name.casefold())}(?![a-z0-9])", blob):
                continue                                   # name is not literally in its cited source
            # A clear closure statement in the cited snippet or another returned source wins.
            if any(self._source_confirms_permanent_closure(name, str(s.get("blob", "")))
                   for s in sources):
                logging.info("Rejected web recommendation for permanently closed business: %s", name)
                continue
            if name.casefold() in seen:
                continue
            seen.add(name.casefold())

            # Do not display an AI-written reason unless its meaningful words occur in the source.
            reason = " ".join(str(item.get("reason") or "").split())[:140]
            reason_words = [w.casefold() for w in re.findall(r"[a-zA-Z0-9]{4,}", reason)]
            if reason_words and not all(w in blob for w in reason_words):
                reason = ""
            url = sources[source].get("url", "")
            if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                continue
            out.append({"name": name, "reason": reason, "source_url": url,
                        "source_name": urlparse(url).netloc.removeprefix("www.") or "web"})
            if len(out) >= 12:
                break
        return out

    # ---- self test used by /ai-check -------------------------------------
    def self_check(self) -> dict:
        report = {"tavily": "not configured", "groq": "not configured", "model": self.model}
        if self.tavily is not None:
            try:
                self._spend_credit()
                out = self.tavily.search(query="restaurants in Gandhinagar", max_results=1)
                report["tavily"] = f"ok ({len(out.get('results', []))} result)"
            except LimitReached:
                report["tavily"] = "skipped: daily lookup limit reached"
            except Exception as exc:
                report["tavily"] = f"FAILED: {type(exc).__name__}: {str(exc)[:200]}"
        if self.groq is not None:
            try:
                data = self._chat_json("Return JSON only.", 'Return exactly {"ok": true}.')
                report["groq"] = f"ok ({data})"
            except Exception as exc:
                report["groq"] = f"FAILED: {type(exc).__name__}: {str(exc)[:200]}"
        return report


def build_services() -> AIServices:
    """Create services from environment variables; missing keys just disable features."""
    tavily_key, groq_key = config.env_str("TAVILY_API_KEY"), config.env_str("GROQ_API_KEY")
    tavily_client = groq_client = None
    try:
        if tavily_key:
            from tavily import TavilyClient
            tavily_client = TavilyClient(api_key=tavily_key)
        if groq_key:
            from groq import Groq
            groq_client = Groq(api_key=groq_key)
    except ImportError:
        logging.warning("tavily/groq packages not installed: run pip install -r requirements.txt")
    return AIServices(
        tavily_client, groq_client,
        model=config.env_str("GROQ_MODEL", DEFAULT_MODEL),
        daily_limit=config.env_int("MAX_RATING_LOOKUPS_PER_DAY", 100, minimum=0),
    )

import os
import time
import unittest
from unittest.mock import patch

from app import config
from app.cache import TTLCache
from app.services import ai_enrichment, osm_places, reviews_service


class EnvHelperTests(unittest.TestCase):
    def test_blank_missing_and_spaces_use_the_default(self):
        with patch.dict(os.environ, {"X_A": "", "X_B": "   "}, clear=False):
            os.environ.pop("X_MISSING", None)
            for name in ("X_A", "X_B", "X_MISSING"):
                self.assertEqual(config.env_str(name, "fallback"), "fallback")
                self.assertEqual(config.env_int(name, 7), 7)

    def test_values_are_trimmed_and_parsed(self):
        with patch.dict(os.environ, {"X_A": "  hello ", "X_N": " 42 "}):
            self.assertEqual(config.env_str("X_A", "d"), "hello")
            self.assertEqual(config.env_int("X_N", 1), 42)

    def test_not_a_number_uses_the_default_and_limits_apply(self):
        with patch.dict(os.environ, {"X_N": "ten"}):
            self.assertEqual(config.env_int("X_N", 5), 5)
        with patch.dict(os.environ, {"X_N": "99999"}):
            self.assertEqual(config.env_int("X_N", 5, minimum=1, maximum=100), 100)
        with patch.dict(os.environ, {"X_N": "-4"}):
            self.assertEqual(config.env_int("X_N", 5, minimum=0), 0)

    def test_the_tests_do_not_read_a_personal_env_file(self):
        self.assertEqual(os.environ.get("TASTETRAIL_SKIP_DOTENV"), "1")


class BlankSettingsDoNotCrashTests(unittest.TestCase):
    """A user who copies .env.example and leaves lines blank must still get a working app."""
    BLANKS = {name: "" for name in (
        "TAVILY_API_KEY", "GROQ_API_KEY", "GROQ_MODEL", "OPENWEBNINJA_API_KEY", "MAX_RATING_LOOKUPS_PER_DAY",
        "MAX_REVIEW_CREDITS_PER_MONTH", "REVIEWS_PER_RESTAURANT", "REVIEW_MATCH_CANDIDATES",
        "OSM_MAX_RADIUS_M", "OSM_NEARBY_RADIUS_M", "OSM_MAX_RESULTS")}

    def test_ai_services_use_defaults(self):
        with patch.dict(os.environ, self.BLANKS):
            services = ai_enrichment.build_services()
        self.assertEqual(services.daily_limit, 100)
        self.assertEqual(services.model, ai_enrichment.DEFAULT_MODEL)
        self.assertFalse(services.can_rate)

    def test_review_service_uses_defaults(self):
        with patch.dict(os.environ, self.BLANKS):
            service = reviews_service.build_service()
        self.assertFalse(service.enabled)
        self.assertEqual(service.monthly_limit, 450)

    def test_osm_settings_fall_back_to_defaults(self):
        with patch.dict(os.environ, {"OSM_MAX_RADIUS_M": ""}):
            self.assertEqual(osm_places._env_number("OSM_MAX_RADIUS_M", 10000, 1500, 20000), 10000)

    def test_a_negative_lookup_limit_is_stopped_at_zero(self):
        with patch.dict(os.environ, {"MAX_RATING_LOOKUPS_PER_DAY": "-5"}):
            self.assertEqual(ai_enrichment.build_services().daily_limit, 0)


class PathTests(unittest.TestCase):
    def test_saved_data_lives_in_one_folder_at_the_project_root(self):
        self.assertEqual(config.CACHE_DIR, config.ROOT_DIR / ".cache")
        self.assertEqual(osm_places.CACHE_DIR, config.CACHE_DIR)
        self.assertEqual(reviews_service.DEFAULT_USAGE_FILE.parent, config.CACHE_DIR)

    def test_the_project_folders_exist(self):
        for folder in (config.STATIC_DIR / "css", config.STATIC_DIR / "js", config.TEMPLATES_DIR):
            self.assertTrue(folder.is_dir(), folder)


class TTLCacheTests(unittest.TestCase):
    def test_get_returns_copies_so_callers_cannot_damage_the_cache(self):
        cache = TTLCache()
        cache.set("k", ([{"a": 1}], {"n": 1}))
        rows, stats = cache.get("k")
        rows[0]["a"] = 99
        stats["n"] = 99
        self.assertEqual(cache.get("k"), ([{"a": 1}], {"n": 1}))

    def test_missing_expired_and_cleared(self):
        cache = TTLCache(ttl_seconds=0.05)
        self.assertIsNone(cache.get("nope"))
        cache.set("k", ([], {}))
        self.assertIsNotNone(cache.get("k"))
        time.sleep(0.08)
        self.assertIsNone(cache.get("k"))
        cache.set("k", ([], {}))
        cache.clear()
        self.assertIsNone(TTLCache().get("k"))
        self.assertIsNone(cache.get("k"))

    def test_the_oldest_entry_is_dropped_when_full(self):
        cache = TTLCache(max_items=2)
        for key in ("a", "b", "c"):
            cache.set(key, ([], {}))
        self.assertIsNone(cache.get("a"))
        self.assertIsNotNone(cache.get("b"))
        self.assertIsNotNone(cache.get("c"))


if __name__ == "__main__":
    unittest.main()

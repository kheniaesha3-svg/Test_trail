import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from app.services import osm_places as o

NOM = [{"lat": "23.2156", "lon": "72.6369", "boundingbox": ["23.19", "23.24", "72.60", "72.67"]}]


def node(i, name, lat=23.22, lon=72.64, **tags):
    return {"type": "node", "id": i, "lat": lat, "lon": lon, "tags": {"name": name, **tags}}


OVP = {"elements": [
    node(1, "Gujju Thali", amenity="restaurant", cuisine="gujarati;indian",
         **{"addr:street": "Sector 21", "addr:city": "Gandhinagar", "opening_hours": "Mo-Su 11:00-23:00"}),
    node(2, "Pizza Hub", lat=23.21, lon=72.63, amenity="fast_food"),            # matches by name
    node(3, "Dosa Corner", amenity="restaurant", cuisine="south_indian"),
    node(4, "Dragon Wok", amenity="restaurant", cuisine="chinese"),
    node(5, "Brew Cafe", amenity="cafe"),
    node(6, "Sweet Bake", amenity="bakery"),
    {"type": "node", "id": 7, "lat": 23.2, "lon": 72.6, "tags": {"amenity": "cafe"}},   # no name -> skipped
    node(8, "Gujju Thali", amenity="restaurant"),                                       # duplicate
]}


def resp(data):
    r = MagicMock(); r.status_code = 200; r.json.return_value = data; return r


class ParseTests(unittest.TestCase):
    def test_phrases_are_not_split(self):
        self.assertNotIn("south_indian", o.parse_food_terms("North Indian food"))
        self.assertIn("north_indian", o.parse_food_terms("North Indian food"))
        self.assertIn("south_indian", o.parse_food_terms("South Indian food"))

    def test_no_filter_values(self):
        for v in ("any cuisine", "", "Any", "food"):
            self.assertIsNone(o.parse_food_terms(v))

    def test_food_word_phrases(self):
        self.assertIn("fast_food", o.parse_food_terms("Fast food"))
        self.assertIn("street_food", o.parse_food_terms("Street food"))
        self.assertIsNone(o.parse_food_terms("food restaurants"))

    def test_food_is_known(self):
        self.assertTrue(o.food_is_known("South Indian food"))
        self.assertTrue(o.food_is_known("Cafe and bakery"))
        self.assertFalse(o.food_is_known("something spicy"))

    def test_free_text_and_plural(self):
        self.assertEqual(o.parse_food_terms("momos"), ["momo", "tibetan", "dumpling"])
        self.assertEqual(o.parse_food_terms("noodles"), ["noodle"])


class DietTests(unittest.TestCase):
    def label(self, **tags):
        d = o.diet_label(tags)
        return d["Food Type"], d["Food Type Source"], d["Food Type Confidence"]

    def test_map_tags_are_confirmed(self):
        self.assertEqual(self.label(name="A", **{"diet:vegetarian": "only"}), ("veg", "map", "confirmed"))
        self.assertEqual(self.label(name="A", **{"diet:vegetarian": "limited"}), ("both", "map", "likely"))
        self.assertEqual(self.label(name="A", **{"diet:vegetarian": "no"}), ("nonveg", "map", "confirmed"))
        self.assertEqual(self.label(name="A", **{"diet:vegan": "only"}), ("veg", "map", "confirmed"))
        self.assertEqual(self.label(name="A", cuisine="vegetarian"), ("veg", "map", "confirmed"))
        self.assertEqual(self.label(name="A", cuisine="chicken;indian"), ("nonveg", "map", "confirmed"))

    def test_veg_tag_yes_never_means_both(self):
        """Regression: pure-veg restaurants tagged diet:vegetarian=yes showed BOTH signs."""
        yes = {"diet:vegetarian": "yes"}
        self.assertEqual(self.label(name="Hotel Sapphire", amenity="restaurant", **yes), ("vegopt", "map", "confirmed"))
        self.assertEqual(self.label(name="Shree Pure Veg", **yes), ("veg", "name", "confirmed"))
        self.assertEqual(self.label(name="Madras Cafe", cuisine="south_indian", **yes), ("veg", "type", "likely"))
        self.assertEqual(self.label(name="Gujju Thali", cuisine="gujarati", **yes), ("veg", "type", "likely"))
        self.assertEqual(self.label(name="Royal Tandoor", **yes), ("both", "type", "likely"))
        # both only with positive non-veg evidence
        self.assertEqual(self.label(name="Spice Hut", cuisine="chicken;indian", **yes), ("both", "map", "confirmed"))
        self.assertEqual(self.label(name="Veg & Non-Veg Dhaba", **yes), ("both", "map", "confirmed"))
        self.assertEqual(self.label(name="A", **yes, **{"diet:vegan": "yes"})[0], "vegopt")

    def test_explicit_name_words_are_confirmed(self):
        self.assertEqual(self.label(name="Shree Pure Veg Restaurant"), ("veg", "name", "confirmed"))
        self.assertEqual(self.label(name="Jain Bhojanalay"), ("veg", "name", "confirmed"))
        self.assertEqual(self.label(name="Spice Veg & Non-Veg Dhaba"), ("both", "name", "confirmed"))
        self.assertEqual(self.label(name="Veg and Non Veg Point"), ("both", "name", "confirmed"))
        self.assertEqual(self.label(name="Chicken Hut"), ("nonveg", "name", "confirmed"))
        self.assertEqual(self.label(name="Non-Veg Kitchen"), ("nonveg", "name", "confirmed"))

    def test_typical_food_is_only_likely(self):
        self.assertEqual(self.label(name="Gujju Thali", cuisine="gujarati"), ("veg", "type", "likely"))
        self.assertEqual(self.label(name="Cream Bell", amenity="ice_cream"), ("veg", "type", "likely"))
        self.assertEqual(self.label(name="Dosa Corner", cuisine="south_indian"), ("veg", "type", "likely"))
        self.assertEqual(self.label(name="Royal Tandoor"), ("nonveg", "type", "likely"))
        self.assertEqual(self.label(name="Fire Grill", cuisine="barbecue"), ("nonveg", "type", "likely"))

    def test_unknown_when_no_evidence(self):
        self.assertEqual(self.label(name="Crust Bakery", amenity="bakery"), ("unknown", None, None))
        self.assertEqual(self.label(name="Hotel Sapphire", amenity="restaurant"), ("unknown", None, None))

    def test_conflicts_are_not_guessed(self):
        self.assertEqual(self.label(name="X", cuisine="chicken", **{"diet:vegetarian": "only"})[0], "unknown")
        self.assertEqual(self.label(name="Dosa Tandoor House")[0], "unknown")     # likely-veg vs likely-nonveg

    def test_confirmed_beats_likely_and_map_beats_name(self):
        self.assertEqual(self.label(name="Dosa Chicken Corner")[2], "confirmed")
        self.assertEqual(self.label(name="Pure Veg Chicken Corner", **{"diet:vegetarian": "yes"}), ("both", "map", "confirmed"))

    def test_rows_carry_the_label(self):
        o.geocode.cache_clear()
        els = {"elements": [{"type": "node", "id": 1, "lat": 23.2, "lon": 72.6,
               "tags": {"name": "Shree Pure Veg", "amenity": "restaurant"}}]}
        with tempfile.TemporaryDirectory() as d, patch.object(o, "CACHE_DIR", Path(d)), \
             patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(els)):
            o._mem_cache.clear()
            rows, _ = o.search_places_with_stats("Gandhinagar", "any cuisine")
        self.assertEqual((rows[0]["Food Type"], rows[0]["Food Type Source"], rows[0]["Food Type Confidence"]),
                         ("veg", "name", "confirmed"))


class SearchTests(unittest.TestCase):
    def setUp(self):
        o.geocode.cache_clear()
        o._mem_cache.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self._patches = [patch.object(o, "CACHE_DIR", Path(self._tmp.name)),
                         patch.object(o, "HEDGE_DELAY_S", 0.05),
                         patch.object(o.time, "sleep")]
        for p_ in self._patches:
            p_.start()

    def tearDown(self):
        for p_ in self._patches:
            p_.stop()
        self._tmp.cleanup()

    def names(self, food, user=None):
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(OVP)):
            rows, stats = o.search_places_with_stats("Gandhinagar, Gujarat", food, user)
        return [r["Restaurant Name"] for r in rows], stats, rows

    def test_gujarati_only_returns_gujarati(self):
        names, stats, rows = self.names("Gujarati food")
        self.assertEqual(names, ["Gujju Thali"])
        self.assertEqual(rows[0]["Type of Cuisine"], "Gujarati, Indian")
        self.assertEqual(rows[0]["Restaurant Address"], "Sector 21, Gandhinagar")
        self.assertEqual(stats["hidden"], 5)

    def test_indian_includes_all_indian_styles(self):
        names, _, _ = self.names("Indian food")
        self.assertEqual(sorted(names), ["Dosa Corner", "Gujju Thali"])

    def test_south_indian_excludes_gujarati(self):
        self.assertEqual(self.names("South Indian food")[0], ["Dosa Corner"])

    def test_north_indian_excludes_south(self):
        self.assertEqual(self.names("North Indian food")[0], [])

    def test_chinese(self):
        self.assertEqual(self.names("Chinese food")[0], ["Dragon Wok"])

    def test_pizza_matches_by_name(self):
        self.assertEqual(self.names("Pizza")[0], ["Pizza Hub"])

    def test_cafe_and_bakery_uses_place_type(self):
        self.assertEqual(sorted(self.names("Cafe and bakery")[0]), ["Brew Cafe", "Sweet Bake"])

    def test_fast_food_uses_amenity(self):
        self.assertIn("Pizza Hub", self.names("Fast food")[0])

    def test_any_cuisine_returns_everything_deduped(self):
        names, stats, _ = self.names("any cuisine")
        self.assertEqual(len(names), 6)
        self.assertEqual(stats["hidden"], 0)

    def test_distance_and_coordinates(self):
        _, _, rows = self.names("any cuisine", (23.2156, 72.6369))
        self.assertTrue(all(isinstance(r["Distance km"], float) for r in rows))
        d = [r["Distance km"] for r in rows]
        self.assertEqual(d, sorted(d))
        self.assertIn("Latitude", rows[0])

    def test_ai_terms_override(self):
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(OVP)):
            rows, _ = o.search_places_with_stats("Gandhinagar", "something spicy", terms=["chinese", "punjabi"])
        self.assertEqual([r["Restaurant Name"] for r in rows], ["Dragon Wok"])

    def test_unknown_location(self):
        with patch.object(o.requests, "get", return_value=resp([])):
            self.assertEqual(o.search_places("Nowhereville", "x"), [])

    def test_everything_down_gives_friendly_error(self):
        bad = MagicMock(); bad.status_code = 502
        with patch.object(o.requests, "get", side_effect=[resp(NOM)] + [resp([])] * 4), \
             patch.object(o.requests, "post", return_value=bad):
            with self.assertRaises(o.OSMError):
                o.search_places("Gandhinagar", "x")

    def test_second_server_is_used_when_first_fails(self):
        def post(url, **kw):
            return MagicMock(status_code=502) if "overpass-api.de" in url else resp(OVP)
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", side_effect=post):
            rows, _ = o.search_places_with_stats("Gandhinagar", "Chinese food")
        self.assertEqual([r["Restaurant Name"] for r in rows], ["Dragon Wok"])

    def test_area_is_cached_across_cuisines(self):
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(OVP)) as post:
            o.search_places("Gandhinagar", "Chinese food")
            o.search_places("Gandhinagar", "Pizza")
            o.search_places("Gandhinagar", "any cuisine")
        self.assertEqual(post.call_count, 1)        # one download served all three searches

    def test_stale_cache_used_when_servers_down(self):
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(OVP)):
            o.search_places("Gandhinagar", "any cuisine")
        # Pretend the saved data is now older than "fresh" (but still usable as a fallback).
        bad = MagicMock(); bad.status_code = 502
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=bad), \
             patch.object(o, "CACHE_FRESH_S", 0):
            rows, stats = o.search_places_with_stats("Gandhinagar", "any cuisine")
        self.assertEqual(len(rows), 6)
        self.assertIn("saved data", stats["notice"])

    def test_nominatim_fallback_when_no_cache(self):
        poi = [{"name": "Rasoi Ghar", "lat": "23.22", "lon": "72.64", "category": "amenity",
                "type": "restaurant", "osm_type": "way", "osm_id": 99,
                "extratags": {"cuisine": "gujarati"}, "address": {"road": "Sector 7"}}]
        bad = MagicMock(); bad.status_code = 502
        with patch.object(o.requests, "get", side_effect=[resp(NOM), resp(poi), resp([]), resp([]), resp([])]), \
             patch.object(o.requests, "post", return_value=bad):
            rows, stats = o.search_places_with_stats("Gandhinagar", "Gujarati food")
        self.assertEqual([r["Restaurant Name"] for r in rows], ["Rasoi Ghar"])
        self.assertTrue(rows[0]["Source URL"].endswith("/way/99"))
        self.assertIn("limited list", stats["notice"])

    def test_overpass_busy_remark_is_treated_as_failure(self):
        runtime_error = resp({"elements": [], "remark": "runtime error: Query timed out"})
        with patch.object(o.requests, "post", return_value=runtime_error):
            with self.assertRaises(o.OSMError):
                o._overpass_live(23.2, 72.6, 3000)



class CoverageTests(unittest.TestCase):
    """Fixes for incomplete results: unlisted cuisines, bigger area, searching near the visitor, more results."""

    def setUp(self):
        o.geocode.cache_clear()
        o._mem_cache.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self._patches = [patch.object(o, "CACHE_DIR", Path(self._tmp.name)),
                         patch.object(o, "HEDGE_DELAY_S", 0.05),
                         patch.object(o.time, "sleep")]
        for p_ in self._patches:
            p_.start()

    def tearDown(self):
        for p_ in self._patches:
            p_.stop()
        self._tmp.cleanup()

    def run_search(self, food, ovp=OVP, **kw):
        user = kw.pop("user", None)
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(ovp)) as post:
            rows, stats = o.search_places_with_stats("Gandhinagar, Gujarat", food, user, **kw)
        return rows, stats, post

    # --- 1. cuisine not recorded on the map -> offered, clearly labelled, after the matches
    def test_unlisted_cuisine_is_offered_after_confirmed_matches(self):
        rows, stats, _ = self.run_search("Indian food", include_possible=True)
        matches = [r["Restaurant Name"] for r in rows if r["Match"] == "match"]
        self.assertEqual(sorted(matches), ["Dosa Corner", "Gujju Thali"])
        self.assertEqual([r["Match"] for r in rows], ["match", "match", "possible"])   # possible comes last
        self.assertEqual(rows[-1]["Restaurant Name"], "Pizza Hub")
        self.assertEqual(stats["possible"], 1)
        self.assertEqual(stats["hidden"], 3)      # Dragon Wok (chinese), Brew Cafe, Sweet Bake

    def test_a_different_recorded_cuisine_is_still_hidden(self):
        rows, _, _ = self.run_search("Indian food", include_possible=True)
        self.assertNotIn("Dragon Wok", [r["Restaurant Name"] for r in rows])

    def test_possible_is_off_by_default(self):
        rows, stats, _ = self.run_search("Indian food")
        self.assertNotIn("Pizza Hub", [r["Restaurant Name"] for r in rows])
        self.assertEqual(stats["possible"], 0)

    def test_any_cuisine_has_no_possible_rows(self):
        rows, stats, _ = self.run_search("any cuisine", include_possible=True)
        self.assertEqual({r["Match"] for r in rows}, {"match"})
        self.assertEqual(stats["possible"], 0)

    def test_cafes_and_bakeries_are_not_offered_as_possible(self):
        self.assertFalse(o.may_serve_unlisted({"amenity": "cafe", "name": "Brew Cafe"}))
        self.assertFalse(o.may_serve_unlisted({"amenity": "restaurant", "cuisine": "chinese"}))
        self.assertTrue(o.may_serve_unlisted({"amenity": "restaurant", "name": "Hotel Shreeji"}))
        self.assertTrue(o.may_serve_unlisted({"amenity": "fast_food", "name": "Pizza Hub"}))

    # --- 2. bigger search area for cities
    def test_city_radius_is_larger_but_capped(self):
        self.assertEqual(o.choose_radius_m(3), 1500)             # a neighbourhood stays small
        self.assertEqual(o.choose_radius_m(40), o.MAX_RADIUS_M)  # a whole city uses the cap
        self.assertGreater(o.MAX_RADIUS_M, 5000)
        with patch.object(o, "MAX_RADIUS_M", 7000):
            self.assertEqual(o.choose_radius_m(100), 7000)

    def test_env_settings_are_read_safely(self):
        with patch.dict(o.os.environ, {"X_SETTING": "abc"}):
            self.assertEqual(o._env_number("X_SETTING", 5, 1, 9), 5)      # not a number -> default
        with patch.dict(o.os.environ, {"X_SETTING": "9999"}):
            self.assertEqual(o._env_number("X_SETTING", 5, 1, 9), 9)      # too big -> clamped

    # --- 3. search around the visitor when they are inside the chosen area
    def test_search_is_centred_on_the_visitor_inside_the_area(self):
        user = (23.2156, 72.6369)
        rows, stats, post = self.run_search("any cuisine", user=user)
        query = post.call_args.kwargs["data"]["data"]
        self.assertIn(f"around:{o.NEARBY_RADIUS_M},23.2156,72.6369", query)
        self.assertIn("of your location", stats["area_note"])
        self.assertTrue(all(isinstance(r["Distance km"], float) for r in rows))

    def test_visitor_far_from_the_area_keeps_the_chosen_area(self):
        mumbai = (19.0760, 72.8777)
        rows, stats, post = self.run_search("any cuisine", user=mumbai)
        query = post.call_args.kwargs["data"]["data"]
        self.assertNotIn("19.076", query)
        self.assertIn("outside the chosen area", stats["area_note"])
        self.assertGreater(rows[0]["Distance km"], 400)           # distance is still from the visitor

    def test_near_user_can_be_switched_off(self):
        user = (23.2156, 72.6369)
        _, stats, post = self.run_search("any cuisine", user=user, near_user=False)
        self.assertNotIn(f"around:{o.NEARBY_RADIUS_M},23.2156,72.6369", post.call_args.kwargs["data"]["data"])

    def test_no_area_note_without_location(self):
        self.assertIsNone(self.run_search("any cuisine")[1]["area_note"])

    # --- 4. more results
    def many(self, n):
        return {"elements": [node(1000 + i, f"Eatery {i}", lat=23.20 + i * 0.0005, lon=72.62, amenity="restaurant")
                             for i in range(n)]}

    def test_result_limit_is_higher_than_before(self):
        rows, _, _ = self.run_search("any cuisine", ovp=self.many(150))
        self.assertEqual(len(rows), o.MAX_RESULTS)
        self.assertGreaterEqual(o.MAX_RESULTS, 100)

    def test_result_limit_can_be_overridden(self):
        rows, _, _ = self.run_search("any cuisine", ovp=self.many(150), max_results=130)
        self.assertEqual(len(rows), 130)

    def test_overpass_query_asks_for_more_elements(self):
        self.assertIn("out center tags 3000", o._overpass_query(23.2, 72.6, 8000))

class NonFoodPlaceTests(unittest.TestCase):
    """Shops that are not restaurants (e.g. a clothes shop) must never be listed."""

    def setUp(self):
        o.geocode.cache_clear()
        o._mem_cache.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self._patches = [patch.object(o, "CACHE_DIR", Path(self._tmp.name)),
                         patch.object(o, "HEDGE_DELAY_S", 0.05),
                         patch.object(o.time, "sleep")]
        for p_ in self._patches:
            p_.start()

    def tearDown(self):
        for p_ in self._patches:
            p_.stop()
        self._tmp.cleanup()

    def test_is_food_place_rules(self):
        self.assertTrue(o.is_food_place({"name": "Gujju Thali", "amenity": "restaurant"}))
        self.assertTrue(o.is_food_place({"name": "Sweet Bake", "shop": "bakery"}))
        self.assertTrue(o.is_food_place({"name": "Fashion Cafe", "amenity": "cafe"}))      # food word wins
        self.assertTrue(o.is_food_place({"name": "Sweet Collection", "amenity": "fast_food"}))
        self.assertFalse(o.is_food_place({"name": "Zibrata Collection", "shop": "clothes"}))
        self.assertFalse(o.is_food_place({"name": "Raj Boutique"}))                         # no food type
        # a clothes shop wrongly tagged as an Indian restaurant: wrong cuisine tag must not save it
        self.assertFalse(o.is_food_place({"name": "Zibrata Collection", "amenity": "restaurant",
                                          "cuisine": "indian"}))
        self.assertFalse(o.is_food_place({"name": "Some Store", "amenity": "restaurant", "shop": "clothes"}))

    def test_clothes_shop_is_not_listed_for_indian_food(self):
        ovp = {"elements": [
            node(1, "Gujju Thali", amenity="restaurant", cuisine="gujarati;indian"),
            node(2, "Zibrata Collection", amenity="restaurant", cuisine="indian"),
            node(3, "Zibrata Collection", lat=23.23, shop="clothes", cuisine="indian"),
        ]}
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(ovp)):
            rows, _ = o.search_places_with_stats("Gandhinagar, Gujarat", "Indian food")
        self.assertEqual([r["Restaurant Name"] for r in rows], ["Gujju Thali"])

    def test_clothes_shop_is_not_listed_for_any_cuisine(self):
        ovp = {"elements": [node(1, "Dosa Corner", amenity="restaurant"),
                            node(2, "Zibrata Collection", amenity="restaurant")]}
        with patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(ovp)):
            rows, _ = o.search_places_with_stats("Gandhinagar, Gujarat", "any cuisine")
        self.assertEqual([r["Restaurant Name"] for r in rows], ["Dosa Corner"])

    def test_nominatim_fallback_drops_shops(self):
        poi = [
            {"name": "Rasoi Ghar", "lat": "23.22", "lon": "72.64", "category": "amenity",
             "type": "restaurant", "osm_type": "way", "osm_id": 99, "extratags": {"cuisine": "indian"}},
            {"name": "Zibrata Collection", "lat": "23.23", "lon": "72.65", "category": "shop",
             "type": "clothes", "osm_type": "node", "osm_id": 100, "extratags": {}},
        ]
        bad = MagicMock(); bad.status_code = 502
        with patch.object(o.requests, "get", side_effect=[resp(NOM), resp(poi), resp([]), resp([]), resp([])]), \
             patch.object(o.requests, "post", return_value=bad):
            rows, stats = o.search_places_with_stats("Gandhinagar", "any cuisine")
        self.assertEqual([r["Restaurant Name"] for r in rows], ["Rasoi Ghar"])


class StricterFilterTests(unittest.TestCase):
    def test_other_business_tags_are_rejected(self):
        for key in ("office", "craft", "healthcare"):
            self.assertFalse(o.is_food_place({"name": "Shree Enterprise", "amenity": "restaurant", key: "yes"}), key)
        # but a real restaurant that also has such a tag keeps its food name
        self.assertTrue(o.is_food_place({"name": "Shree Kitchen", "amenity": "restaurant", "craft": "caterer"}))

    def test_hide_place_names_env(self):
        tags = {"name": "Mystery Place", "amenity": "restaurant", "cuisine": "indian"}
        self.assertTrue(o.is_food_place(tags))
        with patch.dict(o.os.environ, {"HIDE_PLACE_NAMES": "mystery, other"}):
            self.assertFalse(o.is_food_place(tags))
            self.assertTrue(o.is_food_place({"name": "Gujju Thali", "amenity": "restaurant"}))

    def test_looks_non_food_name(self):
        self.assertTrue(o.looks_non_food_name("Zibrata Collection"))
        self.assertFalse(o.looks_non_food_name("Fashion Cafe"))
        self.assertFalse(o.looks_non_food_name("Gujju Thali"))

    def test_permanently_closed_osm_lifecycle_tags_are_filtered(self):
        self.assertTrue(o.is_food_place({"name": "Gujju Thali", "amenity": "restaurant"}))
        for tags in (
            {"name": "Old Cafe", "amenity": "cafe", "closed": "yes"},
            {"name": "Old Cafe", "amenity": "cafe", "permanently_closed": "yes"},
            {"name": "Old Cafe", "disused:amenity": "restaurant"},
            {"name": "Old Cafe", "abandoned:amenity": "restaurant"},
            {"name": "Old Cafe", "amenity": "restaurant", "lifecycle": "closed"},
        ):
            self.assertFalse(o.is_food_place(tags), tags)

    def test_closed_places_are_removed_from_actual_search_results(self):
        ovp = {"elements": [
            node(1, "Open Thali", amenity="restaurant", cuisine="indian"),
            node(2, "Permanently Closed Thali", amenity="restaurant", cuisine="indian", closed="yes"),
        ]}
        with tempfile.TemporaryDirectory() as d, patch.object(o, "CACHE_DIR", Path(d)), \
             patch.object(o.requests, "get", return_value=resp(NOM)), \
             patch.object(o.requests, "post", return_value=resp(ovp)):
            o._mem_cache.clear()
            rows, _ = o.search_places_with_stats("Gandhinagar, Gujarat", "any cuisine")
        self.assertEqual([r["Restaurant Name"] for r in rows], ["Open Thali"])


if __name__ == "__main__":
    unittest.main()

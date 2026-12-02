import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.services import occasion_service as occ
from app.services import osm_places as o
from tests.test_osm_places import NOM, node, resp

OCC_OVP = {"elements": [
    node(1, "Skyline Rooftop Lounge", amenity="restaurant", cuisine="italian", outdoor_seating="yes",
         reservation="yes", air_conditioning="yes", internet_access="wlan"),
    node(2, "Chaat Corner", amenity="fast_food"),
    node(3, "Shree Family Thali House", amenity="restaurant", cuisine="gujarati", wheelchair="yes", capacity="80"),
    node(4, "Brew Cafe", amenity="cafe", internet_access="wlan"),
    node(5, "Grand Hotel Executive Lounge", amenity="restaurant", internet_access="wlan", air_conditioning="yes",
         reservation="required"),
    node(6, "Hotel Shreeji", amenity="restaurant"),                      # no cuisine tag at all
]}


def row(name, **tags):
    return {"Restaurant Name": name, "Tags": tags}


class ScoringTests(unittest.TestCase):
    def test_romantic_date_likes_rooftop_italian_with_reservations(self):
        points, reasons = occ.score_for_occasion(
            row("Skyline Rooftop Lounge", amenity="restaurant", cuisine="italian", outdoor_seating="yes", reservation="yes"),
            occ.profile_for("Romantic date"))
        self.assertGreaterEqual(points, 6)
        self.assertEqual(occ.fit_label(points), "Great fit")
        self.assertTrue(any("Rooftop" in r or "rooftop" in r for r in reasons))
        self.assertLessEqual(len(reasons), occ.MAX_REASONS)

    def test_fast_food_is_a_poor_romantic_or_business_choice(self):
        for occasion in ("Romantic date", "Business meeting", "Anniversary"):
            points, _ = occ.score_for_occasion(row("Chaat Corner", amenity="fast_food"), occ.profile_for(occasion))
            self.assertLess(points, 1, occasion)
            self.assertEqual(occ.fit_label(points), "Basic match")

    def test_business_meeting_wants_wifi_ac_and_reservations(self):
        good = occ.score_for_occasion(row("Grand Hotel Lounge", amenity="restaurant", internet_access="wlan",
                                          air_conditioning="yes", reservation="required"), occ.profile_for("business meeting"))[0]
        plain = occ.score_for_occasion(row("Hotel Shreeji", amenity="restaurant"), occ.profile_for("business meeting"))[0]
        self.assertGreater(good, plain)

    def test_family_dinner_likes_thali_houses_and_big_seating(self):
        points, reasons = occ.score_for_occasion(
            row("Shree Family Thali House", amenity="restaurant", wheelchair="yes", capacity="80"),
            occ.profile_for("Family dinner"))
        self.assertGreaterEqual(points, 6)
        self.assertTrue(any("about 80" in r for r in reasons))

    def test_cafe_is_best_for_friends(self):
        cafe = occ.score_for_occasion(row("Brew Cafe", amenity="cafe"), occ.profile_for("Friends gathering"))[0]
        formal = occ.score_for_occasion(row("Royal Palace", amenity="restaurant"), occ.profile_for("Friends gathering"))[0]
        self.assertGreater(cafe, formal)

    def test_unknown_occasion_uses_the_casual_profile(self):
        self.assertIs(occ.profile_for("Something odd"), occ.GENERIC_PROFILE)
        self.assertIs(occ.profile_for("  BIRTHDAY   party "), occ.PROFILES["birthday party"])

    def test_every_listed_occasion_has_a_profile(self):
        for name in occ.OCCASIONS:
            self.assertIn(occ.normalize_occasion(name), occ.PROFILES)

    def test_missing_tags_do_not_crash(self):
        self.assertEqual(occ.score_for_occasion({"Restaurant Name": "X"}, occ.profile_for("Romantic date"))[0], 0)

    def test_labels(self):
        self.assertEqual([occ.fit_label(p) for p in (8, 6, 4, 1, 0, -3)],
                         ["Great fit", "Great fit", "Good fit", "Possible fit", "Basic match", "Basic match"])


class GroupAndBudgetTests(unittest.TestCase):
    def test_a_big_group_needs_seats(self):
        profile = occ.profile_for("Birthday party")
        roomy = occ.score_for_occasion(row("Gopi Dining Hall", amenity="restaurant", capacity="80"), profile, people=20)
        tiny = occ.score_for_occasion(row("Gopi Dining Hall", amenity="restaurant", capacity="10"), profile, people=20)
        unknown = occ.score_for_occasion(row("Gopi Dining Hall", amenity="restaurant"), profile, people=20)
        self.assertGreater(roomy[0], unknown[0])
        self.assertGreater(unknown[0], tiny[0])
        self.assertTrue(any("enough for 20 people" in r for r in roomy[1]))

    def test_banquet_and_buffet_places_suit_a_big_group(self):
        profile = occ.profile_for("Friends gathering")
        with_hall = occ.score_for_occasion(row("Royal Banquet Hall", amenity="restaurant"), profile, people=15)
        without = occ.score_for_occasion(row("Royal Banquet Hall", amenity="restaurant"), profile, people=3)
        self.assertGreater(with_hall[0], without[0])
        self.assertTrue(any("group of 15" in r for r in with_hall[1]))

    def test_a_small_group_changes_nothing(self):
        profile = occ.profile_for("Romantic date")
        r = row("Skyline Rooftop Lounge", amenity="restaurant", capacity="4")
        self.assertEqual(occ.score_for_occasion(r, profile), occ.score_for_occasion(r, profile, people=2))

    def test_a_low_budget_prefers_casual_places_and_avoids_upscale_ones(self):
        profile = occ.profile_for("Casual outing")
        casual = occ.score_for_occasion(row("Chaat Corner", amenity="fast_food"), profile, budget=250)
        base = occ.score_for_occasion(row("Chaat Corner", amenity="fast_food"), profile)
        upscale = occ.score_for_occasion(row("Grand Palace Fine Dining", amenity="restaurant"), profile, budget=250)
        upscale_base = occ.score_for_occasion(row("Grand Palace Fine Dining", amenity="restaurant"), profile)
        self.assertGreater(casual[0], base[0])
        self.assertLess(upscale[0], upscale_base[0])
        self.assertTrue(any("\u20b9250" in reason for reason in casual[1]))

    def test_a_high_budget_prefers_upscale_places(self):
        profile = occ.profile_for("Anniversary")
        up = occ.score_for_occasion(row("Royal Heritage Palace", amenity="restaurant"), profile, budget=2500)
        base = occ.score_for_occasion(row("Royal Heritage Palace", amenity="restaurant"), profile)
        self.assertGreater(up[0], base[0])
        self.assertTrue(any("\u20b92500" in reason for reason in up[1]))

    def test_a_middle_budget_changes_nothing(self):
        profile = occ.profile_for("Family dinner")
        r = row("Shree Family Thali House", amenity="restaurant")
        self.assertEqual(occ.score_for_occasion(r, profile), occ.score_for_occasion(r, profile, budget=800))

    def test_budget_reasons_say_it_is_an_estimate(self):
        _, reasons = occ.score_for_occasion(row("Chaat Corner", amenity="fast_food"), occ.profile_for("Casual outing"), budget=200)
        self.assertTrue(any("likely" in r or "Upscale-sounding" in r for r in reasons))


class FakeAI:
    """Just enough of AIServices for the occasion finder."""
    can_expand = False

    def __init__(self, picks=None, available=True, reason=None, boom=False):
        self.result = {"available": available, "reason": reason, "picks": picks or []}
        self.boom = boom
        self.calls = []
        self.hints = []

    def occasion_picks(self, location, occasion, hint="", food=None):
        self.calls.append((location, occasion, food))
        self.hints.append(hint)
        if self.boom:
            raise RuntimeError("tavily exploded")
        return self.result


class SearchTests(unittest.TestCase):
    def setUp(self):
        o.geocode.cache_clear()
        o._mem_cache.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self._patches = [patch.object(o, "CACHE_DIR", Path(self._tmp.name)), patch.object(o, "HEDGE_DELAY_S", 0.05),
                         patch.object(o.time, "sleep")]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def run_search(self, occasion, food=None, ai=None, user=None, ovp=OCC_OVP, **kw):
        with patch.object(o.requests, "get", return_value=resp(NOM)), patch.object(o.requests, "post", return_value=resp(ovp)):
            return occ.search_occasion_restaurants("Gandhinagar, Gujarat", occasion, food, user, ai, **kw)

    def names(self, result):
        return [r["Restaurant Name"] for r in result["restaurants"]]

    def test_romantic_date_ranks_the_rooftop_lounge_first_and_chaat_last(self):
        names = self.names(self.run_search("Romantic date"))
        self.assertEqual(names[0], "Skyline Rooftop Lounge")
        self.assertEqual(names[-1], "Chaat Corner")

    def test_business_meeting_prefers_the_hotel_lounge_over_plain_or_quick_places(self):
        names = self.names(self.run_search("Business meeting"))
        self.assertLess(names.index("Grand Hotel Executive Lounge"), names.index("Hotel Shreeji"))
        self.assertLess(names.index("Grand Hotel Executive Lounge"), names.index("Chaat Corner"))
        self.assertLess(names.index("Grand Hotel Executive Lounge"), 2)

    def test_family_dinner_prefers_the_thali_house(self):
        self.assertEqual(self.names(self.run_search("Family dinner"))[0], "Shree Family Thali House")

    def test_rows_are_normal_restaurants_with_occasion_fields(self):
        result = self.run_search("Romantic date")
        first = result["restaurants"][0]
        for key in ("Restaurant Name", "Restaurant Address", "Latitude", "Longitude", "Food Type", "Match",
                    "Occasion Fit", "Occasion Reasons"):
            self.assertIn(key, first)
        self.assertNotIn("Tags", first)               # internal data is not sent to the browser
        self.assertIsInstance(first["Occasion Reasons"], list)
        self.assertEqual(result["occasion"], "Romantic date")

    def test_food_preference_keeps_confirmed_matches_first(self):
        result = self.run_search("Family dinner", food="Gujarati food")
        rows = result["restaurants"]
        self.assertEqual(rows[0]["Restaurant Name"], "Shree Family Thali House")
        self.assertEqual(rows[0]["Match"], "match")
        groups = [r["Match"] for r in rows]
        self.assertEqual(groups, sorted(groups, key=lambda g: g != "match"))      # matches, then possible
        self.assertNotIn("Skyline Rooftop Lounge", self.names(result))            # a different recorded cuisine

    def test_max_results(self):
        self.assertEqual(len(self.run_search("Casual outing", max_results=2)["restaurants"]), 2)

    def test_distance_is_added_when_location_is_shared(self):
        rows = self.run_search("Casual outing", user=(23.2156, 72.6369))["restaurants"]
        self.assertTrue(all(isinstance(r["Distance km"], float) for r in rows))

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            occ.search_occasion_restaurants("", "Birthday party")
        with self.assertRaises(ValueError):
            occ.search_occasion_restaurants("Gandhinagar", "  ")

    # ---- web recommendations ---------------------------------------------------------------
    def test_web_pick_boosts_the_matching_restaurant_and_links_the_source(self):
        pick = {"name": "Hotel Shreeji", "reason": "popular for birthday dinners", "source_url": "https://blog.example.com/x",
                "source_name": "blog.example.com"}
        result = self.run_search("Birthday party", ai=FakeAI([pick]))
        by_name = {r["Restaurant Name"]: r for r in result["restaurants"]}
        boosted = by_name["Hotel Shreeji"]
        self.assertEqual(boosted["Occasion Source"], {"name": "blog.example.com", "url": "https://blog.example.com/x"})
        self.assertIn("blog.example.com", boosted["Occasion Reasons"][0])
        self.assertIn("popular for birthday dinners", boosted["Occasion Reasons"][0])
        self.assertEqual(boosted["Occasion Fit"], "Great fit")
        self.assertNotIn("Occasion Source", by_name["Chaat Corner"])

    def test_web_pick_moves_a_restaurant_up_the_list(self):
        plain = self.run_search("Birthday party")
        pick = {"name": "Hotel Shreeji", "reason": "", "source_url": "https://a.com/x", "source_name": "a.com"}
        boosted = self.run_search("Birthday party", ai=FakeAI([pick]))
        self.assertLess(self.names(boosted).index("Hotel Shreeji"), self.names(plain).index("Hotel Shreeji"))
        self.assertGreater(
            {r["Restaurant Name"]: r["Occasion Points"] for r in boosted["restaurants"]}["Hotel Shreeji"],
            {r["Restaurant Name"]: r["Occasion Points"] for r in plain["restaurants"]}["Hotel Shreeji"])

    def test_web_names_not_on_the_map_are_listed_separately(self):
        pick = {"name": "Imaginary Palace", "reason": "lovely terrace", "source_url": "https://a.com/x", "source_name": "a.com"}
        result = self.run_search("Birthday party", ai=FakeAI([pick]))
        self.assertEqual([p["name"] for p in result["web_picks"]], ["Imaginary Palace"])
        self.assertNotIn("Imaginary Palace", self.names(result))

    def test_a_loose_name_does_not_get_the_boost(self):
        pick = {"name": "Shree Palace", "reason": "", "source_url": "https://a.com/x", "source_name": "a.com"}
        result = self.run_search("Birthday party", ai=FakeAI([pick]))
        self.assertFalse(any("Occasion Source" in r for r in result["restaurants"]))
        self.assertEqual(len(result["web_picks"]), 1)

    def test_search_still_works_without_ai_or_when_the_web_lookup_crashes(self):
        no_ai = self.run_search("Romantic date")
        self.assertFalse(no_ai["web"]["available"])
        self.assertEqual(no_ai["web"]["reason"], "not_configured")
        crashed = self.run_search("Romantic date", ai=FakeAI(boom=True))
        self.assertEqual(self.names(crashed), self.names(no_ai))
        self.assertEqual(crashed["web"]["reason"], "search_failed")

    def test_group_size_and_budget_are_used_in_the_search(self):
        fake = FakeAI()
        result = self.run_search("Birthday party", ai=fake, people=25, budget=900)
        self.assertEqual((result["people"], result["budget"]), (25, 900))
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("25", fake.hints[0])
        self.assertIn("900", fake.hints[0])

    def test_nonsense_group_size_and_budget_are_ignored(self):
        for bad in (0, -5, True, "ten", None):
            result = self.run_search("Casual outing", people=bad, budget=bad)
            self.assertEqual((result["people"], result["budget"]), (None, None))

    def test_unknown_location_is_reported_not_crashed(self):
        with patch.object(o.requests, "get", return_value=resp([])):
            result = occ.search_occasion_restaurants("Nowhereville", "Birthday party")
        self.assertEqual(result["restaurants"], [])
        self.assertIs(result["stats"]["location_found"], False)

    def test_the_web_lookup_gets_the_place_occasion_and_food(self):
        fake = FakeAI()
        self.run_search("Anniversary", food="Italian food", ai=fake)
        self.assertEqual(fake.calls, [("Gandhinagar, Gujarat", "Anniversary", "Italian food")])


if __name__ == "__main__":
    unittest.main()

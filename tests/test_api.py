"""API tests (need `pip install -r requirements.txt`). Run: python -m unittest"""
import os
import unittest
from unittest.mock import patch

for _k in ("GOOGLE_PLACES_API_KEY", "TAVILY_API_KEY", "GROQ_API_KEY", "OPENWEBNINJA_API_KEY"):
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient

from app import state
from app.main import app
from app.services import occasion_service, osm_places

FAKE = [{"Restaurant Name": "Gujju Thali", "Restaurant Address": "Sector 21",
         "Restaurant Rating": "Not found", "Type of Cuisine": "Gujarati",
         "Source URL": "https://www.openstreetmap.org/node/1", "Distance km": None}]


class ApiTests(unittest.TestCase):
    def setUp(self):
        state.search_cache.clear()
        self.client = TestClient(app)

    def test_home_page_loads(self):
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_health(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")

    def test_search_returns_results_and_caches(self):
        with patch.object(osm_places, "search_places_with_stats", return_value=(FAKE, {"hidden": 0})) as m:
            r1 = self.client.get("/search", params={"location": "Gandhinagar", "food": "Gujarati"})
            r2 = self.client.get("/search", params={"location": "Gandhinagar", "food": "Gujarati"})
        self.assertEqual(r1.json()["total_results"], 1)
        self.assertEqual(r2.json()["results"][0]["Restaurant Name"], "Gujju Thali")
        self.assertEqual(m.call_count, 1)          # second call served from cache

    def test_search_offers_unlisted_cuisines_and_reports_the_search_area(self):
        stats = {"hidden": 1, "possible": 2, "area_note": "Showing places within 4 km of your location."}
        with patch.object(osm_places, "search_places_with_stats", return_value=(FAKE, stats)) as m:
            data = self.client.get("/search", params={"location": "Gandhinagar", "food": "Indian food"}).json()
        self.assertTrue(m.call_args.kwargs["include_possible"])
        self.assertIn("2 more place(s)", data["message"])
        self.assertEqual(data["area_note"], "Showing places within 4 km of your location.")

    def test_location_headers_must_come_in_pairs(self):
        r = self.client.get("/search", params={"location": "Surat"},
                            headers={"X-User-Latitude": "21.1"})
        self.assertEqual(r.status_code, 422)

    def test_map_server_failure_gives_502(self):
        with patch.object(osm_places, "search_places_with_stats", side_effect=osm_places.OSMError("busy")):
            r = self.client.get("/search", params={"location": "Surat"})
        self.assertEqual(r.status_code, 502)

    def test_health_and_ai_check_without_keys(self):
        h = self.client.get("/health").json()
        self.assertFalse(h["ai_ratings"])
        self.assertIn("lookups_used_today", h)
        self.assertEqual(self.client.get("/ai-check").json()["tavily"], "not configured")

    def test_search_response_tells_frontend_whether_lookup_is_available(self):
        with patch.object(osm_places, "search_places_with_stats", return_value=(FAKE, {"hidden": 0})):
            r = self.client.get("/search", params={"location": "Gandhinagar"})
        self.assertFalse(r.json()["ai"]["lookup"])

    def test_search_by_name_returns_standard_restaurant_results(self):
        with patch.object(osm_places, "search_places_by_name", return_value=(FAKE, {"scanned": 12})) as m:
            response = self.client.get("/search-by-name", params={
                "name": "Gujju", "location": "Gandhinagar"
            })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_results"], 1)
        self.assertEqual(data["results"][0]["Restaurant Name"], "Gujju Thali")
        self.assertEqual(data["food"], "any cuisine")
        m.assert_called_once_with(
            location="Gandhinagar", name="Gujju", user_coordinates=None
        )

    def test_search_by_name_requires_name_and_location(self):
        self.assertEqual(self.client.get("/search-by-name", params={"location": "Surat"}).status_code, 422)
        self.assertEqual(self.client.get("/search-by-name", params={"name": "KFC"}).status_code, 422)

    def test_search_by_name_requires_coordinate_pair(self):
        response = self.client.get("/search-by-name", params={
            "name": "KFC", "location": "Surat"
        }, headers={"X-User-Latitude": "21.1"})
        self.assertEqual(response.status_code, 422)

    def test_rating_endpoint_without_keys(self):
        r = self.client.get("/rating", params={"name": "Gujju Thali", "location": "Gandhinagar"})
        self.assertEqual(r.json(), {"found": False, "reason": "not_configured"})

    def test_rating_endpoint_with_result(self):
        fake = {"found": True, "rating": "4.3/5", "source_url": "https://x.com", "source_name": "x.com"}
        with patch.object(state.ai, "lookup_rating", return_value=fake):
            r = self.client.get("/rating", params={"name": "Gujju Thali", "location": "Gandhinagar"})
        self.assertEqual(r.json()["rating"], "4.3/5")

    # ---- customer reviews (OpenWeb Ninja) ----
    def test_reviews_endpoints_without_key(self):
        params = {"name": "Gujju Thali", "location": "Gandhinagar"}
        expected = {"found": False, "reason": "not_configured"}
        self.assertEqual(self.client.get("/reviews", params=params).json(), expected)
        self.assertEqual(self.client.get("/review-score", params=params).json(), expected)

    def test_reviews_flag_and_health_without_key(self):
        with patch.object(osm_places, "search_places_with_stats", return_value=(FAKE, {"hidden": 0})):
            r = self.client.get("/search", params={"location": "Gandhinagar"})
        self.assertFalse(r.json()["reviews_enabled"])
        h = self.client.get("/health").json()
        self.assertFalse(h["reviews_ready"])
        self.assertIn("review_credits_used_this_month", h)

    def test_reviews_endpoint_passes_coordinates_and_sort(self):
        with patch.object(state.reviews, "reviews_for", return_value={"found": True}) as m:
            r = self.client.get("/reviews", params={"name": "Gujju Thali", "location": "Gandhinagar",
                                                    "lat": 23.2, "lng": 72.6, "sort": "newest"})
        self.assertTrue(r.json()["found"])
        self.assertEqual(r.json()["dishes"]["dishes"], [])        # no reviews -> no dishes
        m.assert_called_once_with("Gujju Thali", "Gandhinagar", 23.2, 72.6, "newest")

    def test_reviews_endpoint_adds_best_dishes(self):
        fake = {"found": True, "reviews": [{"text": "The undhiyu was delicious!", "rating": 5},
                                           {"text": "Kadhi was too salty.", "rating": 2}]}
        with patch.object(state.reviews, "reviews_for", return_value=fake):
            r = self.client.get("/reviews", params={"name": "Gujju Thali", "location": "Gandhinagar"})
        dishes = r.json()["dishes"]
        self.assertEqual(dishes["best"], ["Undhiyu"])
        self.assertEqual(dishes["skip"], ["Kadhi"])

    def test_reviews_not_found_has_no_dishes(self):
        with patch.object(state.reviews, "reviews_for", return_value={"found": False, "reason": "no_match"}):
            r = self.client.get("/reviews", params={"name": "Gujju Thali", "location": "Gandhinagar"})
        self.assertNotIn("dishes", r.json())

    # ---- the restaurant page (opens from the "Customer reviews" link) ----
    def test_restaurant_page_is_named_after_the_restaurant(self):
        r = self.client.get("/restaurant", params={"name": "Gujju Thali", "location": "Sector 21, Gandhinagar",
                                                   "lat": 23.2, "lng": 72.6})
        self.assertEqual(r.status_code, 200)
        self.assertIn("<title>Gujju Thali", r.text)
        self.assertIn("Gujju Thali</h1>", r.text)
        self.assertIn("Sector 21, Gandhinagar", r.text)

    def test_restaurant_page_escapes_html_in_the_name(self):
        r = self.client.get("/restaurant", params={"name": "<script>alert(1)</script>", "location": "Surat"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("<script>alert(1)", r.text)

    def test_restaurant_page_needs_name_and_location_and_paired_coordinates(self):
        self.assertEqual(self.client.get("/restaurant").status_code, 422)
        self.assertEqual(self.client.get("/restaurant", params={"name": "Gujju Thali"}).status_code, 422)
        r = self.client.get("/restaurant", params={"name": "Gujju Thali", "location": "Surat", "lat": 21.1})
        self.assertEqual(r.status_code, 422)

    def test_review_score_endpoint(self):
        with patch.object(state.reviews, "rating_summary", return_value={"found": True, "rating": 4.4}) as m:
            r = self.client.get("/review-score", params={"name": "Gujju Thali", "location": "Gandhinagar"})
        self.assertEqual(r.json()["rating"], 4.4)
        m.assert_called_once_with("Gujju Thali", "Gandhinagar", None, None)

    def test_review_endpoints_need_lat_and_lng_together(self):
        for path in ("/reviews", "/review-score"):
            r = self.client.get(path, params={"name": "Gujju Thali", "location": "Gandhinagar", "lat": 23.2})
            self.assertEqual(r.status_code, 422, path)

    # ---- occasion finder ---------------------------------------------------------------------
    OCC_RESULT = {
        "occasion": "Birthday party",
        "restaurants": [{"Restaurant Name": "Gujju Thali", "Occasion Fit": "Good fit",
                         "Occasion Reasons": ["Sit-down restaurant"], "Match": "match"}],
        "web_picks": [{"name": "Imaginary Palace", "reason": "lovely terrace",
                       "source_url": "https://a.com/x", "source_name": "a.com"}],
        "stats": {"hidden": 0, "possible": 0, "area_note": None},
        "web": {"available": True, "reason": None},
        "people": 6, "budget": 900,
    }

    def occasion_post(self, body=None, headers=None):
        body = body or {"location": "Gandhinagar", "occasion": "Birthday party", "food": "Gujarati",
                        "budget": 900, "people": 6}
        with patch.object(occasion_service, "search_occasion_restaurants",
                          return_value=self.OCC_RESULT) as m:
            r = self.client.post("/occasion-search", json=body, headers=headers or {})
        return r, m

    def test_occasion_search_returns_restaurants_in_the_normal_result_shape(self):
        r, m = self.occasion_post()
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["results"][0]["Restaurant Name"], "Gujju Thali")
        self.assertEqual(data["restaurants"], data["results"])          # the old key still works
        self.assertEqual(data["total_results"], 1)
        self.assertEqual(data["web_picks"][0]["name"], "Imaginary Palace")
        self.assertIn("estimate", data["message"])
        for key in ("location", "food", "source", "ai", "reviews_enabled", "notice", "area_note", "occasion"):
            self.assertIn(key, data)
        m.assert_called_once_with(
            location="Gandhinagar", occasion="Birthday party", food="Gujarati",
            user_coordinates=None, ai=state.ai, budget=900, people=6)

    def test_occasion_search_is_cached(self):
        state.search_cache.clear()
        with patch.object(occasion_service, "search_occasion_restaurants", return_value=self.OCC_RESULT) as m:
            body = {"location": "Gandhinagar", "occasion": "Birthday party"}
            self.client.post("/occasion-search", json=body)
            self.client.post("/occasion-search", json=body)
        self.assertEqual(m.call_count, 1)

    def test_occasion_search_passes_the_visitors_location(self):
        r, m = self.occasion_post({"location": "Gandhinagar", "occasion": "Anniversary"},
                                  headers={"X-User-Latitude": "23.2", "X-User-Longitude": "72.6"})
        self.assertEqual(m.call_args.kwargs["user_coordinates"], (23.2, 72.6))

    def test_occasion_search_needs_both_coordinates(self):
        r, _ = self.occasion_post({"location": "Gandhinagar", "occasion": "Anniversary"},
                                  headers={"X-User-Latitude": "23.2"})
        self.assertEqual(r.status_code, 422)

    def test_occasion_search_rejects_bad_input(self):
        for body in ({"location": "Gandhinagar"}, {"occasion": "Birthday party"},
                     {"location": "G", "occasion": "Birthday party"},
                     {"location": "Gandhinagar", "occasion": "Birthday party", "people": 0},
                     {"location": "Gandhinagar", "occasion": "Birthday party", "budget": -5},
                     {"location": "Gandhinagar", "occasion": "Birthday party", "people": 9999}):
            r, _ = self.occasion_post(body)
            self.assertEqual(r.status_code, 422, body)

    def test_occasion_search_explains_an_unknown_place(self):
        empty = {**self.OCC_RESULT, "restaurants": [], "web_picks": [], "stats": {"location_found": False}}
        with patch.object(occasion_service, "search_occasion_restaurants", return_value=empty):
            data = self.client.post("/occasion-search", json={"location": "Nowhereville", "occasion": "Anniversary"}).json()
        self.assertEqual(data["total_results"], 0)
        self.assertIn("couldn't find a place called 'Nowhereville'", data["message"])

    def test_occasion_search_tells_when_web_recommendations_are_off(self):
        off = {**self.OCC_RESULT, "web_picks": [], "web": {"available": False, "reason": "not_configured"}}
        with patch.object(occasion_service, "search_occasion_restaurants", return_value=off):
            data = self.client.post("/occasion-search", json={"location": "Gandhinagar", "occasion": "Anniversary"}).json()
        self.assertIn("Web recommendations are off", data["message"])
        self.assertNotIn("and web recommendations", data["message"])

    def test_occasion_search_map_failure_gives_502_and_missing_input_gives_400(self):
        with patch.object(occasion_service, "search_occasion_restaurants", side_effect=osm_places.OSMError("busy")):
            r = self.client.post("/occasion-search", json={"location": "Gandhinagar", "occasion": "Anniversary"})
        self.assertEqual(r.status_code, 502)
        with patch.object(occasion_service, "search_occasion_restaurants", side_effect=ValueError("Please provide a location.")):
            r = self.client.post("/occasion-search", json={"location": "  ", "occasion": "Anniversary"})
        self.assertIn(r.status_code, (400, 422))

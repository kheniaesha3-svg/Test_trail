import json
import tempfile
import unittest
from pathlib import Path

import requests

from app.services import reviews_service as rs


class FakeResponse:
    def __init__(self, payload=None, status=200, text=""):
        self.payload, self.status_code, self.text = payload, status, text or json.dumps(payload)

    def json(self):
        if self.payload is None:
            raise ValueError("no json")
        return self.payload


class FakeSession:
    """Answers /search and /business-reviews-v2 like the real API; records every call."""

    def __init__(self, search=None, reviews=None, status=200, exc=None):
        self.search, self.reviews, self.status, self.exc = search, reviews, status, exc
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params or {}), dict(headers or {})))
        if self.exc:
            raise self.exc
        if self.status != 200:
            return FakeResponse({"status": "ERROR"}, self.status, "denied")
        if url.endswith("/search"):
            return FakeResponse({"status": "OK", "data": self.search})
        return FakeResponse({"status": "OK", "data": {"reviews": self.reviews, "cursor": None}})


def biz(name="Gujju Thali Restaurant", lat=23.2156, lng=72.6369, rating=4.4, count=1204, bid="0xaa:0xbb"):
    return {"name": name, "business_id": bid, "place_id": "ChIJabc", "address": "Sector 21, Gandhinagar",
            "latitude": lat, "longitude": lng, "rating": rating, "review_count": count,
            "place_link": "https://www.google.com/maps/place/x"}


def review(i, rating=5, text="Great food", **extra):
    return {"review_id": f"r{i}", "rating": rating, "review_text": text, "author_name": f"User {i}",
            "review_datetime_utc": "2026-10-18T16:25:45.144Z", "like_count": 2,
            "review_link": f"https://www.google.com/maps/reviews/{i}", **extra}


def service(session, **kw):
    kw.setdefault("usage_file", None)
    return rs.ReviewsService(api_key="key", session=session, **kw)


class HelperTests(unittest.TestCase):
    def test_labels(self):
        self.assertEqual([rs.rating_label(r) for r in (4.8, 4.2, 3.7, 3.1, 2.0, None)],
                         ["Excellent", "Very good", "Good", "Mixed", "Poor", None])

    def test_weighted_score_does_not_let_few_reviews_win(self):
        few = rs.weighted_score(5.0, 2)
        many = rs.weighted_score(4.6, 1000)
        self.assertGreater(many, few)
        self.assertAlmostEqual(rs.weighted_score(4.6, 100000), 4.6, places=2)
        self.assertIsNone(rs.weighted_score(None, 10))
        self.assertEqual(rs.weighted_score(3.0, None), 4.0)     # no count -> pulled fully to the prior

    def test_valid_rating(self):
        self.assertEqual(rs.valid_rating("4.5"), 4.5)
        for bad in (0, 5.1, None, True, "abc"):
            self.assertIsNone(rs.valid_rating(bad))

    def test_distribution_counts_only_valid_stars(self):
        d = rs.rating_distribution([{"rating": 5}, {"rating": 5}, {"rating": 1}, {"rating": None}])
        self.assertEqual((d["5"], d["1"], d["3"]), (2, 1, 0))

    def test_normalize_review_is_defensive(self):
        r = rs.normalize_review({"rating": 4, "review_text": None, "review_link": "javascript:alert(1)"})
        self.assertEqual(r["text"], "")
        self.assertIsNone(r["link"])                 # only https links are passed on
        self.assertEqual(r["author"], "Google user")
        self.assertIsNone(rs.normalize_review("nope"))


class MatchingTests(unittest.TestCase):
    def test_picks_the_matching_nearby_restaurant(self):
        session = FakeSession(search=[
            biz("Pizza Hut", lat=23.2157, lng=72.6370, bid="wrong"),
            biz("Gujju Thali Restaurant", bid="right"),
        ])
        match = service(session).find_business("Gujju Thali", "Sector 21, Gandhinagar, Gujarat", 23.2156, 72.6369)
        self.assertEqual(match["business_id"], "right")
        self.assertEqual(match["rating"], 4.4)

    def test_same_name_far_away_is_rejected(self):
        session = FakeSession(search=[biz("Gujju Thali", lat=23.05, lng=72.55)])     # ~20 km away
        self.assertIsNone(service(session).find_business("Gujju Thali", "Gandhinagar", 23.2156, 72.6369))

    def test_nearest_branch_wins(self):
        session = FakeSession(search=[
            biz("Gujju Thali", lat=23.2200, lng=72.6369, bid="far"),
            biz("Gujju Thali", lat=23.2157, lng=72.6370, bid="near"),
        ])
        match = service(session).find_business("Gujju Thali", "Gandhinagar", 23.2156, 72.6369)
        self.assertEqual(match["business_id"], "near")

    def test_unrelated_name_is_rejected_without_coordinates(self):
        session = FakeSession(search=[biz("Totally Different Cafe")])
        self.assertIsNone(service(session).find_business("Gujju Thali", "Gandhinagar"))

    def test_name_without_latin_letters_needs_a_very_close_hit(self):
        close = FakeSession(search=[biz("ગુજજુ થાળી", lat=23.2157, lng=72.6370)])
        self.assertIsNotNone(service(close).find_business("ગુજજુ થાળી", "Gandhinagar", 23.2156, 72.6369))
        no_coords = FakeSession(search=[biz("ગુજજુ થાળી")])
        self.assertIsNone(service(no_coords).find_business("ગુજજુ થાળી", "Gandhinagar"))

    def test_request_carries_key_and_location_bias(self):
        session = FakeSession(search=[biz()])
        service(session).find_business("Gujju Thali", "Gandhinagar, Gujarat", 23.2156, 72.6369)
        url, params, headers = session.calls[0]
        self.assertTrue(url.endswith("/local-business-data/search"))
        self.assertEqual(headers, {"x-api-key": "key"})
        self.assertEqual(params["query"], "Gujju Thali, Gandhinagar, Gujarat")
        self.assertEqual(params["limit"], 3)
        self.assertIn("lat", params)

    def test_results_and_misses_are_cached_so_credits_are_not_wasted(self):
        session = FakeSession(search=[biz()])
        svc = service(session)
        svc.find_business("Gujju Thali", "Gandhinagar", 23.2156, 72.6369)
        svc.find_business("Gujju Thali", "Gandhinagar", 23.2156, 72.6369)
        self.assertEqual(len(session.calls), 1)
        miss = FakeSession(search=[])
        svc2 = service(miss)
        svc2.find_business("Nowhere Cafe", "Gandhinagar")
        svc2.find_business("Nowhere Cafe", "Gandhinagar")
        self.assertEqual(len(miss.calls), 1)


class ReviewTests(unittest.TestCase):
    def test_reviews_for_returns_summary_reviews_and_distribution(self):
        session = FakeSession(search=[biz()], reviews=[review(1, 5), review(2, 5), review(3, 2, "Slow")])
        out = service(session).reviews_for("Gujju Thali", "Gandhinagar", 23.2156, 72.6369, "newest")
        self.assertTrue(out["found"])
        self.assertEqual((out["rating"], out["review_count"], out["label"]), (4.4, 1204, "Very good"))
        self.assertEqual(out["sample_size"], 3)
        self.assertEqual(out["distribution"]["5"], 2)
        self.assertEqual(out["sort"], "newest")
        self.assertEqual(session.calls[1][1]["sort_by"], "newest")
        self.assertEqual(session.calls[1][1]["business_id"], "0xaa:0xbb")
        self.assertFalse(out["few_reviews"])

    def test_invalid_sort_falls_back(self):
        session = FakeSession(search=[biz()], reviews=[review(1)])
        out = service(session).reviews_for("Gujju Thali", "Gandhinagar", 23.2156, 72.6369, "drop table")
        self.assertEqual(out["sort"], "most_relevant")

    def test_reviews_are_cached_per_sort(self):
        session = FakeSession(search=[biz()], reviews=[review(1)])
        svc = service(session)
        for _ in range(2):
            svc.reviews_for("Gujju Thali", "Gandhinagar", 23.2156, 72.6369, "newest")
        svc.reviews_for("Gujju Thali", "Gandhinagar", 23.2156, 72.6369, "lowest_ranking")
        self.assertEqual(len(session.calls), 3)      # 1 search + newest + lowest_ranking

    def test_rating_summary_costs_only_the_search(self):
        session = FakeSession(search=[biz(count=4)])
        out = service(session).rating_summary("Gujju Thali", "Gandhinagar", 23.2156, 72.6369)
        self.assertTrue(out["found"])
        self.assertTrue(out["few_reviews"])
        self.assertEqual(len(session.calls), 1)

    def test_no_match_and_no_rating(self):
        self.assertEqual(service(FakeSession(search=[])).rating_summary("X Cafe", "Surat")["reason"], "no_match")
        unrated = FakeSession(search=[biz(rating=None)])
        self.assertEqual(service(unrated).rating_summary("Gujju Thali", "Gandhinagar")["reason"], "no_rating")


    def test_unrated_listing_does_not_spend_credits_on_reviews(self):
        session = FakeSession(search=[biz(rating=None, count=0)], reviews=[review(1)])
        out = service(session).reviews_for("Gujju Thali", "Gandhinagar", 23.2156, 72.6369)
        self.assertEqual(out["reason"], "no_rating")
        self.assertEqual(len(session.calls), 1)          # the search only, no reviews call


class BudgetAndErrorTests(unittest.TestCase):
    def test_not_configured(self):
        out = rs.ReviewsService(api_key=None, usage_file=None).reviews_for("A", "B")
        self.assertEqual(out, {"found": False, "reason": "not_configured"})

    def test_credits_are_counted_and_the_cap_stops_calls(self):
        session = FakeSession(search=[biz(), biz(name="Other Thali", bid="x")], reviews=[review(i) for i in range(10)])
        svc = service(session, monthly_limit=15)
        first = svc.reviews_for("Gujju Thali", "Gandhinagar", 23.2156, 72.6369)
        self.assertTrue(first["found"])
        self.assertEqual(first["credits_used"], 2 + 10)       # 2 businesses returned + 10 reviews
        # next restaurant would need 3 more for the search -> 15 total is allowed, but not the 10 reviews
        second = svc.reviews_for("Gujju Thali", "Gandhinagar", 23.2156, 72.6369, "newest")
        self.assertEqual(second, {"found": False, "reason": "limit_reached"})
        calls_before = len(session.calls)
        svc.rating_summary("Brand New Place", "Surat")          # needs 3 credits, 12+3 = 15 -> allowed
        self.assertEqual(len(session.calls), calls_before + 1)
        again = svc.rating_summary("Another Place", "Surat")    # 15 used, needs 3 more -> blocked
        self.assertEqual(again["reason"], "limit_reached")

    def test_usage_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "usage.json"
            svc = service(FakeSession(search=[biz()]), usage_file=path)
            svc.find_business("Gujju Thali", "Gandhinagar", 23.2156, 72.6369)
            self.assertEqual(service(FakeSession(), usage_file=path).credits_used, 1)

    def test_old_month_usage_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "usage.json"
            path.write_text(json.dumps({"month": "2020-01", "used": 400}))
            self.assertEqual(service(FakeSession(), usage_file=path).credits_used, 0)

    def test_http_errors_become_reasons_and_are_not_cached_or_charged(self):
        for status, reason in ((401, "invalid_key"), (403, "invalid_key"), (429, "rate_limited"), (500, "api_error")):
            svc = service(FakeSession(status=status))
            out = svc.rating_summary("Gujju Thali", "Gandhinagar")
            self.assertEqual(out["reason"], reason, status)
            self.assertEqual(svc.credits_used, 0)

    def test_network_failure(self):
        out = service(FakeSession(exc=requests.ConnectionError("down"))).rating_summary("A Cafe", "Surat")
        self.assertEqual(out["reason"], "api_unreachable")

    def test_failures_are_retried_next_time(self):
        session = FakeSession(status=500)
        svc = service(session)
        svc.rating_summary("Gujju Thali", "Gandhinagar")
        session.status, session.search = 200, [biz()]
        self.assertTrue(svc.rating_summary("Gujju Thali", "Gandhinagar")["found"])


class ReviewLimitTests(unittest.TestCase):
    """Only 3-5 reviews are fetched per restaurant, to save API credits."""

    def test_default_is_five(self):
        self.assertEqual(rs.ReviewsService(api_key="k", usage_file=None).reviews_per_call, 5)

    def test_value_is_kept_between_three_and_five(self):
        for asked, expected in ((1, 3), (3, 3), (4, 4), (5, 5), (10, 5), (50, 5)):
            svc = rs.ReviewsService(api_key="k", usage_file=None, reviews_per_call=asked)
            self.assertEqual(svc.reviews_per_call, expected, asked)


class WrongBusinessTests(unittest.TestCase):
    """The Google listing must be a food place with the same name, never a similar-looking shop."""

    def find(self, name, *listings):
        return service(FakeSession(search=list(listings))).find_business(name, "Gandhinagar", 23.2156, 72.6369)

    def test_clothes_shop_with_same_name_is_rejected(self):
        shop = biz("Gujju Thali", bid="shop"); shop["type"] = "Clothing store"
        self.assertIsNone(self.find("Gujju Thali", shop))

    def test_food_listing_wins_over_shop(self):
        shop = biz("Gujju Thali", bid="shop"); shop["type"] = "Clothing store"
        food = biz("Gujju Thali", bid="food", lat=23.2160); food["subtypes"] = ["Gujarati restaurant", "Restaurant"]
        self.assertEqual(self.find("Gujju Thali", shop, food)["business_id"], "food")

    def test_listing_without_category_is_not_rejected(self):
        self.assertIsNotNone(self.find("Gujju Thali", biz("Gujju Thali")))

    def test_shop_word_in_google_name_is_rejected(self):
        self.assertIsNone(self.find("Zibrata", biz("Zibrata Collection")))

    def test_short_name_does_not_match_inside_other_word(self):
        # "Raj" must not match "Rajkot Sweets" (a different place)
        self.assertIsNone(self.find("Raj", biz("Rajkot Sweets")))
        self.assertIsNotNone(self.find("Raj", biz("Raj Restaurant")))



class PermanentlyClosedTests(unittest.TestCase):
    def test_listing_status_detection(self):
        closed = ({"business_status": "CLOSED_PERMANENTLY"}, {"business_status": "Permanently closed"},
                  {"opening_status": "Permanently closed"}, {"permanently_closed": True})
        for item in closed:
            self.assertTrue(rs.is_permanently_closed_listing(item), item)
        not_closed = ({}, {"business_status": "OPERATIONAL"}, {"business_status": "OPEN"},
                      {"business_status": "CLOSED_TEMPORARILY"}, {"opening_status": "Closed - Opens 11 AM"},
                      {"permanently_closed": False})
        for item in not_closed:
            self.assertFalse(rs.is_permanently_closed_listing(item), item)

    def test_rating_summary_reports_a_closed_restaurant_without_a_rating(self):
        item = {**biz(), "business_status": "CLOSED_PERMANENTLY"}
        out = service(FakeSession(search=[item])).rating_summary("Gujju Thali Restaurant", "Gandhinagar", 23.2156, 72.6369)
        self.assertFalse(out["found"])
        self.assertEqual(out["reason"], "permanently_closed")
        self.assertTrue(out["permanently_closed"])

    def test_closed_restaurant_does_not_spend_review_credits(self):
        item = {**biz(), "business_status": "CLOSED_PERMANENTLY"}
        session = FakeSession(search=[item], reviews=[review(1)])
        out = service(session).reviews_for("Gujju Thali Restaurant", "Gandhinagar", 23.2156, 72.6369)
        self.assertEqual(out["reason"], "permanently_closed")
        self.assertFalse(any(url.endswith("/business-reviews-v2") for url, _, _ in session.calls))

    def test_open_restaurant_is_unchanged(self):
        out = service(FakeSession(search=[biz()])).rating_summary("Gujju Thali Restaurant", "Gandhinagar", 23.2156, 72.6369)
        self.assertTrue(out["found"])
        self.assertFalse(out["permanently_closed"])

if __name__ == "__main__":
    unittest.main()

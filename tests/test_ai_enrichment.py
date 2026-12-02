import unittest
import unittest.mock
from types import SimpleNamespace

from app.services import ai_enrichment as ai


class FakeTavily:
    def __init__(self, results): self.results, self.calls = results, 0
    def search(self, **kw):
        self.calls += 1
        return {"results": self.results}


class FakeGroq:
    def __init__(self, content=None, exc=None):
        self.content, self.exc, self.calls = content, exc, 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
    def _create(self, **kw):
        self.calls += 1
        if self.exc: raise self.exc
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))])


SNIPPETS = [
    {"url": "https://www.zomato.com/gandhinagar/gujju-thali", "title": "Gujju Thali - Sector 21, Gandhinagar",
     "content": "Gujju Thali rated 4.3 by 1,204 diners. Known for unlimited thali."},
    {"url": "https://blog.example.com/best", "title": "Best food", "content": "Unrelated place rated 4.9."},
]


def svc(groq_content, results=SNIPPETS, **kw):
    return ai.AIServices(FakeTavily(results), FakeGroq(groq_content), **kw)


class HelperTests(unittest.TestCase):
    def test_json_parsing_is_tolerant(self):
        self.assertEqual(ai.parse_json_object('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(ai.parse_json_object('Sure! {"a": 2} hope that helps'), {"a": 2})
        with self.assertRaises(ValueError):
            ai.parse_json_object("no json here")

    def test_name_matching(self):
        self.assertTrue(ai.name_matches("Gujju Thali", "Gujju Thali - Sector 21"))
        self.assertFalse(ai.name_matches("Gujju Thali", "Best food in town"))
        self.assertFalse(ai.name_matches("Agashiye The House of MG", "Agashiye only"))  # 1 of 3 tokens
        self.assertFalse(ai.name_matches("Raj Chai", "Rajkot chaiwala"))                  # whole words only
        self.assertTrue(ai.name_matches("Gujju Thali", "Gujju Thalis in Sector 21"))      # plural is fine

    def test_number_in_text(self):
        self.assertTrue(ai.number_in_text(4.3, "rated 4.3 by diners"))
        self.assertFalse(ai.number_in_text(4.3, "rated 14.35 by diners"))


class RatingTests(unittest.TestCase):
    def test_valid_rating(self):
        s = svc('{"rating": 4.3, "scale": 5, "review_count": 1204, "source": 0}')
        out = s.lookup_rating("Gujju Thali", "Sector 21, Gandhinagar, Gujarat")
        self.assertTrue(out["found"])
        self.assertEqual(out["rating"], "4.3/5")
        self.assertEqual(out["review_count"], 1204)
        self.assertEqual(out["source_name"], "zomato.com")

    def test_hallucinated_rating_is_rejected(self):
        s = svc('{"rating": 4.8, "scale": 5, "review_count": null, "source": 0}')  # 4.8 not in snippet
        self.assertFalse(s.lookup_rating("Gujju Thali", "Gandhinagar")["found"])

    def test_scale_10_is_converted(self):
        res = [{"url": "https://x.com/a", "title": "Dragon Wok", "content": "Dragon Wok scores 8.4 out of 10."}]
        s = svc('{"rating": 8.4, "scale": 10, "review_count": null, "source": 0}', results=res)
        self.assertEqual(s.lookup_rating("Dragon Wok", "Surat")["rating"], "4.2/5")

    def test_unrelated_snippets_never_reach_the_model(self):
        s = svc('{"rating": 4.9, "scale": 5, "source": 0}', results=[SNIPPETS[1]])
        self.assertFalse(s.lookup_rating("Gujju Thali", "Gandhinagar")["found"])
        self.assertEqual(s.groq.calls, 0)

    def test_null_rating(self):
        self.assertFalse(svc('{"rating": null}').lookup_rating("Gujju Thali", "Gandhinagar")["found"])

    def test_model_failure_is_safe(self):
        s = ai.AIServices(FakeTavily(SNIPPETS), FakeGroq(exc=RuntimeError("boom")))
        self.assertFalse(s.lookup_rating("Gujju Thali", "Gandhinagar")["found"])

    def test_result_is_cached(self):
        s = svc('{"rating": 4.3, "scale": 5, "source": 0}')
        s.lookup_rating("Gujju Thali", "Gandhinagar"); s.lookup_rating("gujju thali", "gandhinagar")
        self.assertEqual(s.tavily.calls, 1)

    def test_daily_limit(self):
        s = svc('{"rating": null}', daily_limit=1)
        s.lookup_rating("Gujju Thali", "A")
        with self.assertRaises(ai.LimitReached):
            s.lookup_rating("Gujju Thali", "B")

    def test_not_configured(self):
        self.assertEqual(ai.AIServices().lookup_rating("x y", "z")["reason"], "not_configured")


class FoodTypeTests(unittest.TestCase):
    """Veg / non-veg comes from snippet patterns, so it works even when Groq is down."""

    def look(self, snippet, groq=None, title="Gujju Thali - Gandhinagar"):
        res = [{"url": "https://www.zomato.com/x", "title": title, "content": snippet}]
        g = groq if groq is not None else FakeGroq('{"rating": null}')
        return ai.AIServices(FakeTavily(res), g).lookup_rating("Gujju Thali", "Gandhinagar")

    def test_pure_veg_confirmed(self):
        out = self.look("Gujju Thali is a pure veg restaurant serving unlimited Gujarati thali.")
        self.assertEqual((out["food_type"], out["food_confidence"]), ("veg", "confirmed"))
        self.assertFalse(out["found"])                       # no rating, diet still returned
        self.assertEqual(out["food_source_name"], "zomato.com")

    def test_works_when_groq_fails(self):
        out = self.look("Gujju Thali is a pure veg restaurant.", groq=FakeGroq(exc=RuntimeError("429")))
        self.assertEqual(out["food_type"], "veg")
        self.assertEqual(out["reason"], "model_failed")

    def test_works_without_groq_key(self):
        res = [{"url": "https://x.com/a", "title": "Gujju Thali", "content": "Gujju Thali is a pure veg restaurant."}]
        out = ai.AIServices(FakeTavily(res)).lookup_rating("Gujju Thali", "Gandhinagar")
        self.assertEqual(out["food_type"], "veg")
        self.assertEqual(out["reason"], "groq_not_configured")

    def test_explicit_both_needs_meat_dishes(self):
        out = self.look("Gujju Thali serves veg & non-veg food: paneer tikka and chicken tikka.")
        self.assertEqual((out["food_type"], out["food_confidence"]), ("both", "confirmed"))

    def test_bare_veg_nonveg_filter_text_is_ignored(self):
        """Regression: site filters like 'Veg / Non-Veg' made pure-veg places show both."""
        self.assertNotIn("food_type", self.look("Gujju Thali - Gandhinagar. Filters: Veg / Non-Veg. Rated 4.2."))

    def test_pure_veg_wins_over_filter_text(self):
        out = self.look("Gujju Thali: pure veg Gujarati thali. Filter by Veg / Non-Veg.")
        self.assertEqual(out["food_type"], "veg")

    def test_pure_veg_phrase_inside_veg_and_nonveg_is_not_pure(self):
        out = self.look("Gujju Thali is pure veg and non-veg friendly with chicken dishes.")
        self.assertNotEqual(out.get("food_type"), "veg")

    def test_dish_words_alone_prove_nothing(self):
        self.assertNotIn("food_type", self.look("Gujju Thali menu: paneer tikka, veg biryani and chicken tikka."))
        self.assertNotIn("food_type", self.look("Gujju Thali is known for mutton curry and fish fry."))

    def test_explicit_non_veg_only(self):
        out = self.look("Gujju Thali is a chicken house in Sector 21 with grills.")
        self.assertEqual(out["food_type"], "nonveg")

    def test_conflicting_snippets_give_nothing(self):
        res = [{"url": "https://a.com", "title": "Gujju Thali", "content": "Gujju Thali is a pure veg restaurant."},
               {"url": "https://b.com", "title": "Gujju Thali", "content": "Gujju Thali: chicken house and grill."}]
        out = ai.AIServices(FakeTavily(res), FakeGroq('{"rating": null}')).lookup_rating("Gujju Thali", "Gandhinagar")
        self.assertNotIn("food_type", out)

    def test_no_evidence_gives_no_food_type(self):
        self.assertNotIn("food_type", self.look("Gujju Thali serves food in Sector 21."))

    def test_pure_veg_claim_with_meat_words_is_not_trusted(self):
        self.assertNotIn("food_type", self.look("Gujju Thali: pure veg? Others nearby sell chicken."))

    def test_rating_and_food_type_together(self):
        g = FakeGroq('{"rating": 4.3, "scale": 5, "review_count": 10, "source": 0}')
        out = self.look("Gujju Thali rated 4.3. Pure veg thali restaurant.", groq=g)
        self.assertTrue(out["found"])
        self.assertEqual((out["rating"], out["food_type"]), ("4.3/5", "veg"))


class OccasionPickGuardrailTests(unittest.TestCase):
    def setUp(self):
        self.service = ai.AIServices()

    def test_permanently_closed_restaurant_is_rejected(self):
        sources = [{"url": "https://example.com/list", "blob":
                    "Hotel Shreeji is permanently closed after operating for many years."}]
        data = {"picks": [{"name": "Hotel Shreeji", "source": 0, "reason": "popular restaurant"}]}
        self.assertEqual(self.service._validate_picks(data, sources), [])

    def test_open_status_is_not_inferred_when_no_closure_evidence_exists(self):
        sources = [{"url": "https://example.com/list", "blob":
                    "Hotel Shreeji is recommended for family dining in Gandhinagar."}]
        data = {"picks": [{"name": "Hotel Shreeji", "source": 0, "reason": "family dining"}]}
        result = self.service._validate_picks(data, sources)
        self.assertEqual([p["name"] for p in result], ["Hotel Shreeji"])

    def test_negated_closure_statement_does_not_reject_restaurant(self):
        sources = [{"url": "https://example.com/list", "blob":
                    "Hotel Shreeji is not permanently closed and is listed for dining."}]
        data = {"picks": [{"name": "Hotel Shreeji", "source": 0, "reason": "listed for dining"}]}
        result = self.service._validate_picks(data, sources)
        self.assertEqual([p["name"] for p in result], ["Hotel Shreeji"])

    def test_invalid_source_url_is_rejected(self):
        sources = [{"url": "javascript:alert(1)", "blob": "Hotel Shreeji restaurant"}]
        data = {"picks": [{"name": "Hotel Shreeji", "source": 0, "reason": ""}]}
        self.assertEqual(self.service._validate_picks(data, sources), [])


class ReliabilityTests(unittest.TestCase):
    def test_model_failure_is_not_cached(self):
        s = ai.AIServices(FakeTavily(SNIPPETS), FakeGroq(exc=RuntimeError("429 rate limit")))
        self.assertEqual(s.lookup_rating("Gujju Thali", "Gandhinagar")["reason"], "model_failed")
        s.groq = FakeGroq('{"rating": 4.3, "scale": 5, "review_count": 1204, "source": 0}')   # service recovers
        self.assertEqual(s.lookup_rating("Gujju Thali", "Gandhinagar")["rating"], "4.3/5")

    def test_search_failure_is_not_cached_and_has_reason(self):
        class Boom:
            calls = 0
            def search(self, **kw):
                Boom.calls += 1
                raise RuntimeError("tavily down")
        s = ai.AIServices(Boom(), FakeGroq('{"rating": null}'))
        out = s.lookup_rating("Gujju Thali", "Gandhinagar")
        self.assertEqual(out["reason"], "search_failed")
        s.lookup_rating("Gujju Thali", "Gandhinagar")
        self.assertEqual(Boom.calls, 2)

    def test_reasons(self):
        self.assertEqual(svc('{"rating": null}', results=[SNIPPETS[1]]).lookup_rating("Gujju Thali", "G")["reason"],
                         "no_matching_results")
        self.assertEqual(svc('{"rating": null}').lookup_rating("Gujju Thali", "G")["reason"], "no_rating_published")

    def test_empty_groq_answer_is_reported(self):
        class Empty(FakeGroq):
            def _create(self, **kw):
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=""), finish_reason="length")])
        s = ai.AIServices(groq_client=Empty('x'))
        with self.assertRaises(ValueError):
            s._chat_json("s", "u")

    def test_rate_limit_is_retried_once(self):
        class Flaky(FakeGroq):
            def _create(self, **kw):
                self.calls += 1
                if self.calls == 1:
                    err = RuntimeError("429"); err.status_code = 429; raise err
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'), finish_reason="stop")])
        s = ai.AIServices(groq_client=Flaky('x'))
        with unittest.mock.patch.object(ai.time, "sleep"):
            self.assertEqual(s._chat_json("s", "u"), {"ok": True})
        self.assertEqual(s.groq.calls, 2)

    def test_token_budget_is_roomy_for_reasoning_models(self):
        seen = {}
        class Spy(FakeGroq):
            def _create(self, **kw):
                seen.update(kw)
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"a": 1}'), finish_reason="stop")])
        ai.AIServices(groq_client=Spy('x'), model="openai/gpt-oss-20b")._chat_json("s", "u")
        self.assertGreaterEqual(seen["max_completion_tokens"], 4000)
        self.assertEqual(seen["reasoning_effort"], "low")

    def test_self_check_reports_failures_readably(self):
        class BadTavily:
            def search(self, **kw): raise RuntimeError("invalid api key")
        report = ai.AIServices(BadTavily(), FakeGroq(exc=RuntimeError("model not found"))).self_check()
        self.assertTrue(report["tavily"].startswith("FAILED"))
        self.assertIn("model not found", report["groq"])


class ExpandTests(unittest.TestCase):
    def test_terms_are_validated(self):
        s = ai.AIServices(groq_client=FakeGroq('{"terms": ["Paneer", "north_indian", "bad;term", 5, "x"]}'))
        self.assertEqual(s.expand_food_terms("paneer"), ["paneer", "north_indian"])

    def test_no_groq(self):
        self.assertIsNone(ai.AIServices().expand_food_terms("paneer"))

    def test_failure_returns_none(self):
        self.assertIsNone(ai.AIServices(groq_client=FakeGroq(exc=RuntimeError())).expand_food_terms("a b"))


if __name__ == "__main__":
    unittest.main()


OCC_SNIPPETS = [
    {"url": "https://www.example-blog.com/birthday-gandhinagar", "title": "Best places for a birthday in Gandhinagar",
     "content": "Skyline Rooftop Lounge is lovely for birthdays with its terrace. Gopi Dining Hall has a big hall for groups."},
    {"url": "https://other.example.org/page", "title": "Top 10 restaurants", "content": "Nothing specific here."},
]


class OccasionPicksTests(unittest.TestCase):
    def picks(self, groq_content, results=OCC_SNIPPETS, **kw):
        s = svc(groq_content, results=results, **kw)
        return s, s.occasion_picks("Gandhinagar, Gujarat", "Birthday party", "group dining")

    def test_valid_picks_keep_their_source(self):
        s, out = self.picks('{"picks": [{"name": "Skyline Rooftop Lounge", "source": 0, "reason": "lovely terrace"},'
                            ' {"name": "Gopi Dining Hall", "source": 0, "reason": "big hall for groups"}]}')
        self.assertTrue(out["available"])
        self.assertEqual([p["name"] for p in out["picks"]], ["Skyline Rooftop Lounge", "Gopi Dining Hall"])
        self.assertEqual(out["picks"][0]["source_name"], "example-blog.com")
        self.assertEqual(out["picks"][0]["source_url"], "https://www.example-blog.com/birthday-gandhinagar")

    def test_invented_names_are_rejected(self):
        _, out = self.picks('{"picks": [{"name": "Totally Made Up Bistro", "source": 0, "reason": "x"}]}')
        self.assertEqual(out["picks"], [])
        self.assertEqual(out["reason"], "no_picks")

    def test_a_name_must_be_in_the_snippet_it_points_to(self):
        _, out = self.picks('{"picks": [{"name": "Skyline Rooftop Lounge", "source": 1, "reason": "x"}]}')
        self.assertEqual(out["picks"], [])

    def test_article_headings_and_bad_indexes_are_rejected(self):
        _, out = self.picks('{"picks": [{"name": "Top 10 restaurants", "source": 1, "reason": ""},'
                            ' {"name": "Gopi Dining Hall", "source": 9, "reason": ""},'
                            ' {"name": "Gopi Dining Hall", "source": true, "reason": ""}]}')
        self.assertEqual(out["picks"], [])

    def test_duplicates_are_listed_once_and_long_reasons_are_cut(self):
        long_reason = "word " * 100
        _, out = self.picks('{"picks": [{"name": "Gopi Dining Hall", "source": 0, "reason": "%s"},'
                            ' {"name": "gopi dining hall", "source": 0, "reason": "again"}]}' % long_reason)
        self.assertEqual(len(out["picks"]), 1)
        self.assertLessEqual(len(out["picks"][0]["reason"]), 140)

    def test_result_is_cached_so_credits_are_not_spent_twice(self):
        s, _ = self.picks('{"picks": [{"name": "Gopi Dining Hall", "source": 0, "reason": ""}]}')
        s.occasion_picks("Gandhinagar, Gujarat", "Birthday party", "group dining")
        self.assertEqual(s.tavily.calls, 1)
        self.assertEqual(s.groq.calls, 1)

    def test_not_configured_without_both_keys(self):
        only_tavily = ai.AIServices(FakeTavily(OCC_SNIPPETS), None)
        out = only_tavily.occasion_picks("Gandhinagar", "Birthday party")
        self.assertEqual((out["available"], out["reason"], out["picks"]), (False, "not_configured", []))
        self.assertEqual(only_tavily.tavily.calls, 0)

    def test_model_failure_is_reported_and_not_cached(self):
        s = ai.AIServices(FakeTavily(OCC_SNIPPETS), FakeGroq(exc=RuntimeError("boom")))
        self.assertEqual(s.occasion_picks("Gandhinagar", "Birthday party")["reason"], "model_failed")
        self.assertEqual(s.occasion_picks("Gandhinagar", "Birthday party")["reason"], "model_failed")
        self.assertEqual(s.tavily.calls, 2)               # retried, because failures are not cached

    def test_search_failure_and_empty_results(self):
        class Broken:
            def search(self, **kw): raise RuntimeError("down")
        s = ai.AIServices(Broken(), FakeGroq("{}"))
        self.assertEqual(s.occasion_picks("Gandhinagar", "Birthday party")["reason"], "search_failed")
        empty = ai.AIServices(FakeTavily([]), FakeGroq("{}"))
        self.assertEqual(empty.occasion_picks("Gandhinagar", "Birthday party")["reason"], "no_results")

    def test_daily_limit(self):
        s = svc('{"picks": []}', daily_limit=0)
        self.assertEqual(s.occasion_picks("Gandhinagar", "Birthday party")["reason"], "daily_limit")
        self.assertEqual(s.tavily.calls, 0)

    def test_a_different_group_size_or_budget_searches_again(self):
        s = svc('{"picks": []}')
        s.occasion_picks("Gandhinagar", "Birthday party", "group of 6 people")
        s.occasion_picks("Gandhinagar", "Birthday party", "group of 6 people")
        s.occasion_picks("Gandhinagar", "Birthday party", "group of 20 people")
        self.assertEqual(s.tavily.calls, 2)

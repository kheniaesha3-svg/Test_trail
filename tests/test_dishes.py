import unittest
from unittest.mock import MagicMock, patch

from app.services import ai_enrichment as ai_mod
from app.services import dishes


def review(text, rating=4):
    return {"text": text, "rating": rating}


def by_name(result):
    return {d["name"]: d for d in result["dishes"]}


class AnalyzeTests(unittest.TestCase):
    def test_praised_dish_is_loved_and_criticised_dish_is_skip(self):
        r = dishes.analyze([review("The pav bhaji was delicious. Pizza was not good.")])
        d = by_name(r)
        self.assertEqual(d["Pav Bhaji"]["verdict"], "loved")
        self.assertEqual(d["Pizza"]["verdict"], "skip")          # negation: "not good"
        self.assertEqual(r["best"], ["Pav Bhaji"])
        self.assertEqual(r["skip"], ["Pizza"])

    def test_two_dishes_in_one_sentence_get_their_own_opinion(self):
        d = by_name(dishes.analyze([review("The pizza was great and the pasta was bland.")]))
        self.assertEqual(d["Pizza"]["verdict"], "loved")
        self.assertEqual(d["Pasta"]["verdict"], "skip")

    def test_but_splits_opinions(self):
        d = by_name(dishes.analyze([review("Loved the dosa but sambar was cold")]))
        self.assertEqual(d["Dosa"]["verdict"], "loved")
        self.assertEqual(d["Sambar"]["verdict"], "skip")

    def test_longest_dish_name_wins_and_spellings_are_merged(self):
        d = by_name(dishes.analyze([review("Paneer butter masala was tasty"), review("Best Pavbhaji ever", 5),
                                    review("pav-bhaji is amazing", 5)]))
        self.assertIn("Paneer Butter Masala", d)
        self.assertNotIn("Paneer", d)                              # not double counted
        self.assertEqual(d["Pav Bhaji"]["mentions"], 2)

    def test_star_rating_is_used_when_the_text_has_no_opinion(self):
        happy = by_name(dishes.analyze([review("We ordered the samosa.", 5)]))["Samosa"]
        angry = by_name(dishes.analyze([review("We ordered the samosa.", 1)]))["Samosa"]
        self.assertEqual(happy["verdict"], "loved")
        self.assertEqual(angry["verdict"], "skip")

    def test_mixed_when_reviewers_disagree(self):
        r = dishes.analyze([review("The biryani was delicious", 5), review("Biryani was bland and dry", 2)])
        self.assertEqual(by_name(r)["Biryani"]["verdict"], "mixed")
        self.assertEqual(by_name(r)["Biryani"]["mentions"], 2)
        self.assertEqual(by_name(r)["Biryani"]["avg_rating"], 3.5)

    def test_sentiment_far_from_the_dish_is_not_blamed_on_it(self):
        d = by_name(dishes.analyze([review("We had a samosa on the way, and the service staff of this "
                                           "whole place was absolutely terrible", 3)]))
        self.assertEqual(d["Samosa"]["verdict"], "mixed")

    def test_ranking_puts_loved_first_then_by_mentions(self):
        r = dishes.analyze([review("Dosa is great", 5), review("Dosa is superb", 5),
                            review("Idli is great", 5), review("Pizza is bad", 1)])
        self.assertEqual([d["name"] for d in r["dishes"]], ["Dosa", "Idli", "Pizza"])

    def test_no_dishes_and_empty_input(self):
        r = dishes.analyze([review("Nice ambience, friendly staff.")])
        self.assertEqual(r["dishes"], [])
        self.assertEqual(r["reviews_with_dishes"], 0)
        self.assertEqual(dishes.analyze([])["dishes"], [])

    def test_unrelated_words_are_not_dishes(self):
        self.assertEqual(dishes.analyze([review("The teacher was a rotten potato at the rotary club, nothing to eat.")])["dishes"], [])

    def test_ai_mentions_add_unknown_dishes_but_not_duplicates(self):
        revs = [review("The pav bhaji was delicious and the Bun Maska was awesome.")]
        ai_items = [{"review": 0, "dish": "Bun Maska", "score": 1},
                    {"review": 0, "dish": "pav bhaji", "score": -1},          # already known: ignored
                    {"review": 5, "dish": "Ghost", "score": 1}]                # bad index: ignored
        d = by_name(dishes.analyze(revs, ai_items))
        self.assertEqual(d["Bun Maska"]["verdict"], "loved")
        self.assertEqual(d["Pav Bhaji"]["verdict"], "loved")


class FakeAI:
    can_expand = True

    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, 0

    def extract_dishes(self, texts):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


class InsightsTests(unittest.TestCase):
    def setUp(self):
        dishes._ai_cache.clear()

    def test_works_without_ai(self):
        r = dishes.dish_insights([review("Dosa was great")], None)
        self.assertFalse(r["ai_assisted"])
        self.assertEqual(r["best"], ["Dosa"])

    def test_ai_dishes_are_merged_and_cached(self):
        fake = FakeAI([{"review": 0, "dish": "Kathiyawadi Ringan", "score": 1}])
        revs = [review("The Kathiyawadi Ringan was superb")]
        first = dishes.dish_insights(revs, fake)
        dishes.dish_insights(revs, fake)
        self.assertTrue(first["ai_assisted"])
        self.assertEqual(first["best"], ["Kathiyawadi Ringan"])
        self.assertEqual(fake.calls, 1)                            # second panel opening is free

    def test_ai_failure_never_breaks_the_panel(self):
        for fake in (FakeAI(error=RuntimeError("groq down")), FakeAI(result=None)):
            r = dishes.dish_insights([review("Idli was great")], fake)
            self.assertEqual(r["best"], ["Idli"])
            self.assertFalse(r["ai_assisted"])

    def test_reviews_without_text_are_ignored(self):
        r = dishes.dish_insights([review(""), {"rating": 5}, review("Dosa was great")], None)
        self.assertEqual(r["reviews_used"], 1)


class ExtractDishesTests(unittest.TestCase):
    """AIServices.extract_dishes: the model may only name dishes that are written in the review."""

    def service(self, reply):
        svc = ai_mod.AIServices(groq_client=MagicMock())
        return svc, patch.object(svc, "_chat_json", return_value=reply)

    def test_hallucinated_and_generic_dishes_are_dropped(self):
        texts = ["The Ringan Olo was amazing, great food and service."]
        svc, p = self.service({"dishes": [
            {"review": 0, "dish": "Ringan Olo", "sentiment": "positive"},
            {"review": 0, "dish": "Lasagna", "sentiment": "positive"},        # not in the review
            {"review": 0, "dish": "food", "sentiment": "positive"},           # generic word
            {"review": 3, "dish": "Ringan Olo", "sentiment": "positive"},     # bad review number
            {"review": 0, "dish": "Ringan Olo", "sentiment": "positive"},     # duplicate
            {"review": 0, "dish": "service", "sentiment": "maybe"},           # bad sentiment
        ]})
        with p:
            out = svc.extract_dishes(texts)
        self.assertEqual(out, [{"review": 0, "dish": "Ringan Olo", "score": 1}])

    def test_sentiment_maps_to_score(self):
        svc, p = self.service({"dishes": [{"review": 0, "dish": "Sev Khamani", "sentiment": "negative"},
                                          {"review": 0, "dish": "Locho", "sentiment": "mixed"}]})
        with p:
            out = svc.extract_dishes(["Sev Khamani was cold, locho okay"])
        self.assertEqual([o["score"] for o in out], [-1, 0])

    def test_failures_return_none(self):
        self.assertIsNone(ai_mod.AIServices().extract_dishes(["x"]))          # no Groq configured
        svc = ai_mod.AIServices(groq_client=MagicMock())
        with patch.object(svc, "_chat_json", side_effect=RuntimeError("boom")):
            self.assertIsNone(svc.extract_dishes(["Dosa was great"]))


if __name__ == "__main__":
    unittest.main()

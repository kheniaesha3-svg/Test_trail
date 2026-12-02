import unittest
from unittest.mock import patch, MagicMock

from app.services import google_places as gp

FAKE = {"places": [
    {"displayName": {"text": "Agashiye"}, "formattedAddress": "House of MG, Ahmedabad",
     "location": {"latitude": 23.0258, "longitude": 72.5873},
     "rating": 4.5, "userRatingCount": 8123,
     "primaryTypeDisplayName": {"text": "Gujarati restaurant"},
     "googleMapsUri": "https://maps.google.com/?cid=1", "businessStatus": "OPERATIONAL"},
    {"displayName": {"text": "Closed Cafe"}, "businessStatus": "CLOSED_PERMANENTLY",
     "location": {"latitude": 23.0, "longitude": 72.5}},
    {"displayName": {"text": "No Rating Dhaba"}, "formattedAddress": "Sector 21, Gandhinagar",
     "location": {"latitude": 23.2156, "longitude": 72.6369}},
]}


def fake_post(*a, **k):
    r = MagicMock(); r.status_code = 200; r.json.return_value = FAKE; return r


class T(unittest.TestCase):
    def test_mapping_and_sort(self):
        with patch.object(gp.requests, "post", side_effect=fake_post) as post:
            out = gp.search_places("Gandhinagar, Gujarat", "Gujarati food",
                                   user_coordinates=(23.2156, 72.6369), api_key="k")
        self.assertEqual([r["Restaurant Name"] for r in out], ["No Rating Dhaba", "Agashiye"])
        self.assertEqual(out[0]["Distance km"], 0.0)
        self.assertEqual(out[0]["Restaurant Rating"], "Not found")
        self.assertEqual(out[1]["Restaurant Rating"], "4.5/5")   # matches frontend regex
        self.assertEqual(out[1]["Rating Count"], 8123)
        sent = post.call_args.kwargs
        self.assertEqual(sent["json"]["textQuery"], "Gujarati food restaurants in Gandhinagar, Gujarat")
        self.assertEqual(sent["headers"]["X-Goog-Api-Key"], "k")
        self.assertIn("places.rating", sent["headers"]["X-Goog-FieldMask"])

    def test_http_error(self):
        bad = MagicMock(); bad.status_code = 403; bad.text = "API not enabled"
        with patch.object(gp.requests, "post", return_value=bad):
            with self.assertRaises(gp.PlacesError):
                gp.search_places("x", "y", api_key="k")

    def test_any_cuisine_query(self):
        self.assertEqual(gp.build_query("Surat", "any cuisine"), "restaurants in Surat")

if __name__ == "__main__":
    unittest.main()

"""The real work, one file per job. Routes call these; they never touch FastAPI.

osm_places.py       free OpenStreetMap search (by food and by name)
occasion_service.py ranks restaurants for an occasion (birthday, date, business meeting ...)
reviews_service.py  Google customer reviews through the OpenWeb Ninja API
ai_enrichment.py    Groq + Tavily: ratings, cravings, web recommendations
dishes.py           best / worst dishes found in customer reviews
google_places.py    optional paid Google Places search
"""
from app import config  # noqa: F401  (.env must be loaded before settings are read at import time)

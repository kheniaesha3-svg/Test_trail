"""
Objects shared by all routes: the AI / review services and the search cache.
Routes read them as `state.ai`, `state.reviews` and `state.search_cache`.
"""
from app import config  # noqa: F401  (loads .env before the services read their settings)
from app.cache import TTLCache
from app.services import ai_enrichment, reviews_service

ai = ai_enrichment.build_services()           # Groq + Tavily (optional)
reviews = reviews_service.build_service()     # OpenWeb Ninja customer reviews (optional)
search_cache = TTLCache(ttl_seconds=30 * 60, max_items=200)

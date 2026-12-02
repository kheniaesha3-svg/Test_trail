"""Status pages for you (the developer): /health and /ai-check."""
from fastapi import APIRouter

from app import config, state
from app.services import osm_places

router = APIRouter()


@router.get("/health")
def health():
    return {
        "status": "ok",
        "data_source": "google_places" if config.GOOGLE_PLACES_API_KEY else "openstreetmap",
        "place_filter_version": osm_places.PLACE_FILTER_VERSION,   # 3+ = non-food and explicitly closed places are filtered out
        "tavily_ready": state.ai.tavily is not None,
        "groq_ready": state.ai.groq is not None,
        "ai_ratings": state.ai.can_rate,
        "lookups_used_today": state.ai.lookups_used_today,
        "lookup_limit_per_day": state.ai.daily_limit,
        "reviews_ready": state.reviews.enabled,
        "review_credits_used_this_month": state.reviews.credits_used,
        "review_credit_limit_per_month": state.reviews.monthly_limit,
    }


@router.get("/ai-check")
def ai_check():
    """Open http://127.0.0.1:8000/ai-check to see whether Tavily and Groq really work.
    Uses one Tavily search and one tiny Groq call."""
    return state.ai.self_check()

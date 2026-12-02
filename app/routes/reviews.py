"""Ratings and customer reviews: /rating, /review-score and /reviews."""
from fastapi import APIRouter, HTTPException, Query

from app import state
from app.services import ai_enrichment, dishes

router = APIRouter()


@router.get("/rating")
def restaurant_rating(
    name: str = Query(..., min_length=2, max_length=150),
    location: str = Query(..., min_length=2, max_length=150),
):
    """Tavily finds pages about the restaurant; Groq reads them for an explicit rating."""
    try:
        return state.ai.lookup_rating(name.strip(), location.strip())
    except ai_enrichment.LimitReached:
        return {"found": False, "reason": "daily_limit"}


@router.get("/review-score")
def review_score(
    name: str = Query(..., min_length=2, max_length=150),
    location: str = Query(..., min_length=2, max_length=150),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
):
    """Google customer rating + review count (OpenWeb Ninja). Used to rank restaurants."""
    if (lat is None) != (lng is None):
        raise HTTPException(status_code=422, detail="Both lat and lng are required.")
    return state.reviews.rating_summary(name.strip(), location.strip(), lat, lng)


@router.get("/reviews")
def restaurant_reviews(
    name: str = Query(..., min_length=2, max_length=150),
    location: str = Query(..., min_length=2, max_length=150),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
    sort: str = Query(default="most_relevant", max_length=20),
):
    """Customer rating summary plus the written reviews (OpenWeb Ninja)."""
    if (lat is None) != (lng is None):
        raise HTTPException(status_code=422, detail="Both lat and lng are required.")
    data = state.reviews.reviews_for(name.strip(), location.strip(), lat, lng, sort)
    if data.get("found"):
        # Best / tasty dishes from what customers wrote. Uses the reviews already fetched: no extra credits.
        data = {**data, "dishes": dishes.dish_insights(data.get("reviews") or [], state.ai)}
    return data

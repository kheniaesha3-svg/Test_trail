"""Restaurant search: by food (/search), by name (/search-by-name) and by occasion (/occasion-search)."""
import logging
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query

from app import config, state
from app.schemas import OccasionSearchRequest
from app.services import google_places, occasion_service, osm_places

router = APIRouter()
search_cache = state.search_cache


def _user_coordinates(latitude, longitude):
    """The visitor's location from the two optional headers (both or neither)."""
    if (latitude is None) != (longitude is None):
        raise HTTPException(status_code=422, detail="Both user latitude and longitude are required.")
    return (latitude, longitude) if latitude is not None else None


def _rounded(coordinates):
    return tuple(round(v, 3) for v in coordinates) if coordinates else None


@router.get("/search")
def search_restaurants(
    location: str = Query(..., min_length=2, max_length=150),
    food: str = Query(default="any cuisine", max_length=100),
    user_latitude: Annotated[float | None, Header(alias="X-User-Latitude", ge=-90, le=90)] = None,
    user_longitude: Annotated[float | None, Header(alias="X-User-Longitude", ge=-180, le=180)] = None,
):
    location = location.strip()
    food = food.strip() or "any cuisine"

    if len(location) < 2:
        raise HTTPException(status_code=422, detail="Invalid location.")
    if (user_latitude is None) != (user_longitude is None):
        raise HTTPException(status_code=422, detail="Both user latitude and longitude are required.")

    user_coordinates = (
        (user_latitude, user_longitude) if user_latitude is not None else None
    )
    source = "google_places" if config.GOOGLE_PLACES_API_KEY else "openstreetmap"
    cache_key = (
        source,
        location.casefold(),
        food.casefold(),
        tuple(round(v, 3) for v in user_coordinates) if user_coordinates else None,
    )

    cached = search_cache.get(cache_key)
    if cached is None:
        expanded = None
        try:
            if config.GOOGLE_PLACES_API_KEY:
                found = google_places.search_places(
                    location, food, user_coordinates, api_key=config.GOOGLE_PLACES_API_KEY
                )
                cached = (found, {"hidden": 0})
            else:
                terms = osm_places.AUTO_TERMS
                if state.ai.can_expand and not osm_places.food_is_known(food):
                    # Groq understands cravings our keyword list doesn't know.
                    expanded = state.ai.expand_food_terms(food)
                    if expanded:
                        terms = expanded
                cached = osm_places.search_places_with_stats(
                    location, food, user_coordinates, terms=terms, include_possible=True
                )
                if expanded:
                    cached[1]["ai_terms"] = expanded
        except (osm_places.OSMError, google_places.PlacesError) as exc:
            logging.exception("Restaurant search failed")
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        search_cache.set(cache_key, cached)
    restaurants, stats = cached
    hidden = stats.get("hidden", 0)
    ai_terms = stats.get("ai_terms")

    possible = stats.get("possible", 0)
    if restaurants:
        message = "Restaurant search completed."
        if possible:
            message += (f" {possible} more place(s) don't list a cuisine on the map, so they may serve "
                        f"'{food}'; they are shown after the confirmed matches.")
        if hidden:
            message += f" {hidden} other place(s) were hidden because their cuisine is a different one."
    elif hidden:
        message = (f"No places tagged '{food}' were found here ({hidden} other places exist). "
                   "Try 'any cuisine', a nearby area, or a broader term like 'Indian'.")
    else:
        message = "No restaurants found. Try another area or cuisine."

    return {
        "location": location,
        "food": food,
        "source": source,
        "ai": {"lookup": state.ai.can_lookup, "understood_as": ai_terms},
        "reviews_enabled": state.reviews.enabled,
        "total_results": len(restaurants),
        "results": restaurants,
        "message": message,
        "notice": stats.get("notice"),
        "area_note": stats.get("area_note"),
    }


@router.get("/search-by-name")
def search_restaurants_by_name(
    name: str = Query(..., min_length=2, max_length=150),
    location: str = Query(..., min_length=2, max_length=150),
    user_latitude: Annotated[float | None, Header(alias="X-User-Latitude", ge=-90, le=90)] = None,
    user_longitude: Annotated[float | None, Header(alias="X-User-Longitude", ge=-180, le=180)] = None,
):
    """Find restaurants by full or partial name using free OpenStreetMap data."""
    if (user_latitude is None) != (user_longitude is None):
        raise HTTPException(status_code=422, detail="Both user latitude and longitude are required.")

    try:
        results, stats = osm_places.search_places_by_name(
            location=location.strip(),
            name=name.strip(),
            user_coordinates=(user_latitude, user_longitude) if user_latitude is not None else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except osm_places.OSMError as exc:
        logging.exception("Restaurant name search failed")
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    message = (
        f"Found {len(results)} restaurant(s) matching '{name.strip()}'."
        if results else
        f"No restaurant named '{name.strip()}' was found in {location.strip()}. Try a shorter name, check the spelling, or choose a nearby area."
    )
    return {
        "name": name.strip(),
        "location": location.strip(),
        "food": "any cuisine",
        "source": "openstreetmap",
        "ai": {"lookup": state.ai.can_lookup, "understood_as": None},
        "reviews_enabled": state.reviews.enabled,
        "total_results": len(results),
        "results": results,
        "message": message,
        "notice": stats.get("notice"),
        "area_note": stats.get("area_note"),
    }


_WEB_STATUS_TEXT = {
    "not_configured": " Web recommendations are off (add TAVILY_API_KEY and GROQ_API_KEY to .env to turn them on).",
    "daily_limit": " Web recommendations were skipped because today's lookup limit was reached.",
    "search_failed": " Web recommendations could not be loaded right now.",
    "model_failed": " Web recommendations could not be loaded right now.",
}


@router.post("/occasion-search")
def occasion_search(
    request: OccasionSearchRequest,
    user_latitude: Annotated[float | None, Header(alias="X-User-Latitude", ge=-90, le=90)] = None,
    user_longitude: Annotated[float | None, Header(alias="X-User-Longitude", ge=-180, le=180)] = None,
):
    """Real restaurants ranked for an occasion (birthday, date, business meeting ...).

    The JSON has the same shape as /search ("results"), so the page can show these restaurants with
    the normal cards, filters, customer reviews and compare. `restaurants` is the same list.
    A plain `def` on purpose: FastAPI runs it in a worker thread, so the slow map and web lookups
    never block other visitors (an `async def` would freeze the whole server while it waits)."""
    location = request.location.strip()
    occasion = " ".join(request.occasion.split())
    food = " ".join((request.food or "").split())
    user_coordinates = _user_coordinates(user_latitude, user_longitude)

    cache_key = ("occasion", location.casefold(), occasion.casefold(), food.casefold(),
                 request.budget, request.people, _rounded(user_coordinates))
    cached = search_cache.get(cache_key)
    if cached is None:
        try:
            result = occasion_service.search_occasion_restaurants(
                location=location, occasion=occasion, food=food or None,
                user_coordinates=user_coordinates, ai=state.ai,
                budget=request.budget, people=request.people)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except osm_places.OSMError as exc:
            logging.exception("Occasion search failed")
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        stats = dict(result["stats"])
        stats.update(web_picks=result["web_picks"], web=result["web"])
        cached = (result["restaurants"], stats)
        search_cache.set(cache_key, cached)
    restaurants, stats = cached
    web = stats.get("web") or {}
    web_picks = stats.get("web_picks") or []

    if restaurants:
        used_web = web.get("available") and web.get("reason") is None
        message = (f"Restaurant search completed. Ranked for your {occasion.lower()} using map data"
                   f"{' and web recommendations' if used_web else ''}"
                   ". This is an estimate: please confirm the ambience, facilities, prices and booking "
                   "with the restaurant.")
        if stats.get("possible"):
            message += (f" {stats['possible']} place(s) don't list a cuisine on the map, so they may serve "
                        f"'{food}'; they come after the confirmed matches.")
        message += _WEB_STATUS_TEXT.get(web.get("reason"), "")
    elif stats.get("location_found") is False:
        message = (f"We couldn't find a place called '{location}'. Try a city or area name, "
                   "for example Gandhinagar or Satellite, Ahmedabad.")
    else:
        message = (f"No restaurants found in {location}{f' for {food}' if food else ''}. "
                   "Try a nearby area or leave the food preference empty.")

    return {
        "occasion": occasion,
        "location": location,
        "food": food or "any cuisine",
        "source": "openstreetmap",
        "ai": {"lookup": state.ai.can_lookup, "understood_as": stats.get("ai_terms")},
        "reviews_enabled": state.reviews.enabled,
        "total_results": len(restaurants),
        "results": restaurants,
        "restaurants": restaurants,
        "web_picks": web_picks,
        "web": web,
        "people": request.people,
        "budget": request.budget,
        "message": message,
        "notice": stats.get("notice"),
        "area_note": stats.get("area_note"),
    }

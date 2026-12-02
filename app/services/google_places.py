"""
Google Places API (New) client for the restaurant finder.

Why this exists
---------------
Google Maps shows accurate restaurants because it reads from Google's own
structured places database (name, exact coordinates, address, rating, review
count, category). The old pipeline (Tavily web search -> LLM -> string
validation) reads blog/article text and tries to guess those facts, which is
why it was slow, thin and often empty. This module asks the same database.
"""
import logging
import math
import os

import requests

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"

# Fields you do not request are not billed. NOTE: rating / userRatingCount put
# the request in a higher-priced SKU than name/address/location, so keep this
# list to what the UI actually renders.
FIELD_MASK = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.location",
    "places.rating",
    "places.userRatingCount",
    "places.primaryTypeDisplayName",
    "places.googleMapsUri",
    "places.businessStatus",
])


class PlacesError(RuntimeError):
    pass


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 6371 * 2 * math.asin(math.sqrt(h))


def build_query(location: str, food: str) -> str:
    food = (food or "").strip()
    if not food or food.casefold() in {"any cuisine", "any", "anything"}:
        return f"restaurants in {location}"
    # "Indian food" -> "Indian food restaurants in Sargasan, Gandhinagar, Gujarat"
    return f"{food} restaurants in {location}"


def search_places(
    location: str,
    food: str,
    user_coordinates: tuple[float, float] | None = None,
    api_key: str | None = None,
    max_results: int = 20,
    min_rating: float | None = None,
) -> list[dict]:
    """Return restaurants in the same dict shape the frontend already renders."""
    api_key = api_key or os.getenv("GOOGLE_PLACES_API_KEY")
    if not api_key:
        raise PlacesError("GOOGLE_PLACES_API_KEY is not set.")

    body = {
        "textQuery": build_query(location, food),
        "pageSize": max_results,      # up to 20 per page
        "languageCode": "en",
        "regionCode": "IN",
    }

    try:
        response = requests.post(
            PLACES_URL,
            json=body,
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": FIELD_MASK,
            },
            timeout=15,
        )
    except requests.RequestException as exc:
        raise PlacesError("Could not reach Google Places API.") from exc

    if response.status_code != 200:
        # Google returns a readable reason (key restricted, API not enabled,
        # billing not set up, quota...). Surface it in the server log.
        logging.error("Places API %s: %s", response.status_code, response.text[:500])
        raise PlacesError(f"Google Places API returned {response.status_code}.")

    restaurants = []
    for place in response.json().get("places", []):
        if place.get("businessStatus") in {"CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"}:
            continue

        name = (place.get("displayName") or {}).get("text")
        if not name:
            continue

        rating = place.get("rating")
        if min_rating is not None and (rating is None or rating < min_rating):
            continue

        loc = place.get("location") or {}
        coords = (
            (loc["latitude"], loc["longitude"])
            if "latitude" in loc and "longitude" in loc
            else None
        )

        distance = None
        if user_coordinates and coords:
            distance = round(haversine_km(user_coordinates, coords), 1)

        restaurants.append({
            "Restaurant Name": name,
            "Restaurant Address": place.get("formattedAddress") or "Not found",
            # The frontend's formatRating() expects the "4.4/5" format.
            "Restaurant Rating": f"{rating:g}/5" if rating is not None else "Not found",
            "Rating Count": place.get("userRatingCount"),
            "Type of Cuisine": (place.get("primaryTypeDisplayName") or {}).get("text")
            or "Not found",
            "Source URL": place.get("googleMapsUri") or "Not found",
            "Distance km": distance,
            "Latitude": coords[0] if coords else None,
            "Longitude": coords[1] if coords else None,
        })

    if user_coordinates:
        restaurants.sort(key=lambda r: (r["Distance km"] is None, r["Distance km"] or 0))

    return restaurants

"""
Project paths and settings, in one place.

Importing this module loads `.env` (project root) FIRST, so every setting read later - API keys,
OSM_MAX_RADIUS_M, MAX_REVIEW_CREDITS_PER_MONTH ... - sees your values. Set the environment variable
TASTETRAIL_SKIP_DOTENV=1 to skip reading `.env` (the unit tests do this so they never depend on
your personal keys).
"""
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent      # the folder that contains run.py
APP_DIR = ROOT_DIR / "app"
STATIC_DIR = APP_DIR / "static"                        # css/ and js/
TEMPLATES_DIR = APP_DIR / "templates"                  # HTML pages
CACHE_DIR = ROOT_DIR / ".cache"                        # saved map data and review-credit counter
ENV_FILE = ROOT_DIR / ".env"

if not os.getenv("TASTETRAIL_SKIP_DOTENV"):
    from dotenv import load_dotenv

    load_dotenv(ENV_FILE)



def env_str(name: str, default: str = "") -> str:
    """A setting as text. Missing, blank or spaces-only -> the default (so a blank line in .env is harmless)."""
    return (os.getenv(name) or "").strip() or default


def env_int(name: str, default: int, minimum: int | None = None, maximum: int | None = None) -> int:
    """A setting as a whole number. Missing, blank or not a number -> the default; limits are applied."""
    try:
        value = int(env_str(name))
    except ValueError:
        return default
    if minimum is not None:
        value = max(value, minimum)
    if maximum is not None:
        value = min(value, maximum)
    return value


# Optional paid data source. When set, searches use Google Places instead of OpenStreetMap.
GOOGLE_PLACES_API_KEY = os.getenv("GOOGLE_PLACES_API_KEY")

APP_TITLE = "TasteTrail Restaurant Finder"
APP_VERSION = "3.0.0"

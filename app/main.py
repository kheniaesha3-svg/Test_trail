"""
TasteTrail - restaurant finder (FastAPI).

Start it with `python run.py` (or `uvicorn app.main:app --reload`).

Data source (chosen automatically):
  * GOOGLE_PLACES_API_KEY set  -> Google Places API (paid; has ratings)
  * otherwise                  -> OpenStreetMap (free, no key; no ratings)
"""
import logging

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import config
from app.routes import pages, reviews, search, system

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")


def create_app() -> FastAPI:
    application = FastAPI(
        title=config.APP_TITLE,
        description="Find restaurants by food, name or occasion using free OpenStreetMap data.",
        version=config.APP_VERSION,
    )
    application.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")
    for module in (pages, search, reviews, system):
        application.include_router(module.router)
    return application


app = create_app()

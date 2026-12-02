"""The two HTML pages: the search page and a single restaurant's page."""
from fastapi import APIRouter, HTTPException, Query
from fastapi.requests import Request
from fastapi.templating import Jinja2Templates

from app import config

router = APIRouter()
templates = Jinja2Templates(directory=str(config.TEMPLATES_DIR))


@router.get("/")
def home(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={"v": config.APP_VERSION})


@router.get("/restaurant")
def restaurant_page(
    request: Request,
    name: str = Query(..., min_length=2, max_length=150),
    location: str = Query(..., min_length=2, max_length=150),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
    return_url: str = Query(default="/", max_length=1000),
):
    """One restaurant's page: customer reviews and best dishes (the data comes from /reviews)."""
    if (lat is None) != (lng is None):
        raise HTTPException(status_code=422, detail="Both lat and lng are required.")
    return templates.TemplateResponse(
        request=request, name="restaurant.html",
        context={
            "v": config.APP_VERSION,          # changes the ?v= on css/js so browsers load new files
            "name": name.strip(),
            "location": location.strip(),
            # Only allow a same-site relative path; never create an open redirect.
            "return_url": return_url if return_url.startswith("/") and not return_url.startswith("//") else "/",
        })

"""TasteTrail restaurant finder.

app/config.py    paths + .env          app/routes/    web endpoints (what the browser calls)
app/state.py     shared objects        app/services/  the real work (map search, reviews, AI, occasions)
app/static/      css/ and js/          app/templates/ HTML pages
"""
from app import config  # noqa: F401  (loads .env as soon as anything in `app` is imported)

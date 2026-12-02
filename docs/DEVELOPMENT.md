# Development guide

For anyone changing the code. You do not need this to use the app.

## How a request flows

```
Browser (app/static/js/search.js, occasion.js)
   │  GET /search?location=…&food=…            (or /search-by-name, POST /occasion-search …)
   ▼
app/routes/search.py        checks the input, looks in the cache, builds the JSON reply
   │
   ▼
app/services/osm_places.py  geocode → download map data → filter / rank → restaurant rows
   │
   ▼
Browser draws one card per row; filters, ranking and Compare then work on the cards
```

Routes are thin: they validate input, call a service and shape the reply. **Services never import FastAPI**,
so they can be tested without a web server.

## The API

Interactive documentation of every endpoint is at <http://127.0.0.1:8000/docs> while the app runs.

| Method and path | Purpose |
|---|---|
| `GET /` | The search page |
| `GET /restaurant?name=&location=` | One restaurant's page (reviews, best dishes) |
| `GET /search?location=&food=` | Search by food |
| `GET /search-by-name?name=&location=` | Search by (part of) a restaurant's name |
| `POST /occasion-search` | Restaurants ranked for an occasion. JSON body: `occasion`, `location`, optional `food`, `budget` (₹ per person), `people` |
| `GET /rating?name=&location=` | Rating found on the web (Tavily + Groq) |
| `GET /review-score?name=&location=&lat=&lng=` | Google rating + review count (OpenWeb Ninja) |
| `GET /reviews?name=&location=&lat=&lng=&sort=` | Rating summary, written reviews and best dishes |
| `GET /health` | Which features are on and how much quota is used |
| `GET /ai-check` | Makes one tiny Tavily and Groq call and shows any error |

Search endpoints accept the optional headers `X-User-Latitude` and `X-User-Longitude` (both or neither) to add distances.
`/search`, `/search-by-name` and `/occasion-search` all return the same shape: `results` is a list of restaurants with
`Restaurant Name`, `Restaurant Address`, `Type of Cuisine`, `Food Type`, `Distance km`, `Latitude`, `Longitude`, `Source URL`…
(the Occasion finder adds `Occasion Fit`, `Occasion Reasons` and `Occasion Source`).

## Where things live

| To change… | Edit… |
|---|---|
| Folders, `.env` loading, reading settings | `app/config.py` (`env_str` / `env_int` ignore blank or invalid values) |
| A web address or its reply | `app/routes/*.py` |
| Map search, name matching, area size | `app/services/osm_places.py` |
| Occasion rules (what suits a birthday…) | `PROFILES` in `app/services/occasion_service.py` |
| Review calls and credit counting | `app/services/reviews_service.py` |
| AI prompts and the checks that stop invented answers | `app/services/ai_enrichment.py` |
| Look and feel | `app/static/css/style.css` and `app/templates/*.html` |
| Search page behaviour | `app/static/js/` – see "The browser code" below |

## The browser code

The search page is plain JavaScript, split into small files that each do one job. They are ordinary scripts that
share one scope and load **in the order below** (the order is set by the `<script>` tags in `app/templates/index.html`;
`restore.js` must stay last).

| File | Job |
|---|---|
| `common.js` | Small helpers shared with the restaurant page |
| `state.js` | Page elements, shared variables, the city / area dropdowns |
| `card-details.js` | Rating format, veg / non-veg sign, web lookups for ratings |
| `reviews.js` | Customer ratings on the cards |
| `filters.js` | Result order and the Filters panel |
| `review-panel.js` | "Rank by customer reviews" and the reviews panel |
| `compare.js` | Compare 2–3 restaurants |
| `cards.js` | Draws one restaurant card |
| `location.js` | The "Use my location" button |
| `search.js` | Helpers shared by every search, and the food / name search form |
| `occasion.js` | The Occasion finder form, fit badges and web suggestions |
| `restore.js` | Repeats the previous search when the page is reloaded |
| `restaurant.js` | The separate single-restaurant page |

## Conventions

* **Settings** are read through `app.config` (`env_str`, `env_int`). `.env` is loaded the first time anything in `app` is imported, so settings read at import time are correct.
* **Saved data** goes in `config.CACHE_DIR` (`.cache/`).
* **Browser cache:** the pages add `?v={{ v }}` to CSS and JS links; `v` is `APP_VERSION` in `app/config.py`. Raise it when you change those files so browsers load the new ones.
* **AI answers are verified in code.** Anything an LLM returns (ratings, dishes, restaurant names) is accepted only if it appears word for word in the source text. Keep that rule when adding AI features.
* **Optional services fail softly.** A missing key or a failed lookup switches the feature off or adds a notice; it never breaks a search.

## Adding a feature (example: a new search mode)

1. Put the logic in a function in `app/services/` that returns `(rows, stats)` like `osm_places.search_places_with_stats`.
2. Add a route in `app/routes/search.py` that calls it and returns the same JSON shape (reuse the cache in `state.search_cache`).
3. In `app/static/js/search.js` (or a new file), call the endpoint and pass the response to `showSearchResults(data, {…})` — it draws the cards, filters, ratings and the status line for you.
4. Add tests in `tests/` using fake services (see `tests/test_occasion.py`).

## Tests

```
python -m unittest                      # everything
python -m unittest tests.test_osm_places   # one file
```

`tests/__init__.py` sets `TASTETRAIL_SKIP_DOTENV=1`, so the tests never read your `.env` and never need keys or the internet.
`tests/test_structure.py` guards the layout (every CSS/JS file a page loads exists, every setting in `.env.example` is really read by the code).

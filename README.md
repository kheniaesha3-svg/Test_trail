# TasteTrail – Restaurant Finder

Find restaurants, cafes and bakeries by **food**, by **name**, or by the **occasion** you are planning.
Works out of the box with free OpenStreetMap data; optional keys add customer reviews, ratings and
web recommendations.

## What you can do

| | |
|---|---|
| **Find by food** | Pick a city and area and type what you crave ("Gujarati", "something spicy"). |
| **Find by name** | Type part of a restaurant's name, even with a small typo. |
| **Side menu** | One panel with every way to search, one-click quick finds (nearest, top rated, veg friendly, surprise me) and popular cuisines. |
| **Occasion finder** | Birthday, date night, family dinner, business meeting... with your group size and budget. Restaurants are ranked, each with the reasons why. |
| **Filters** | Minimum rating, distance from you, veg / non-veg. |
| **Compare** | Put 2–3 restaurants side by side. |
| **Customer reviews** | Google rating, written reviews and the dishes diners love (needs a free key). |

Every restaurant shows a veg / non-veg sign, its address and a map link. Listings explicitly marked permanently closed in OpenStreetMap are filtered out. Web occasion recommendations are also rejected when a returned source clearly says the restaurant is permanently closed.

**Business-status limitation:** OpenStreetMap does not consistently record whether a business is open or closed. A listing with no closure tag has an unknown status, not a guaranteed-open status. With an `OPENWEBNINJA_API_KEY`, pressing *Rank by customer reviews* also checks Google Maps and removes restaurants it lists as permanently closed. Check the restaurant before travelling.

## Quick start

You need **Python 3.10 or newer**. Open a terminal in this folder, then:

**Windows**
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

**macOS / Linux**
```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

`run.py` creates your `.env` file on the first start, shows which features are switched on, and opens
the site in your browser (http://127.0.0.1:8000). Stop it with `Ctrl+C`.

Useful options: `python run.py --port 8001` (another port), `--no-browser`, `--reload` (restart when you edit code).

## Unlock more features (all optional)

You do not need any key to search. Add keys to the `.env` file, then restart the app.

| Key in `.env` | What it unlocks | Cost |
|---|---|---|
| `OPENWEBNINJA_API_KEY` | Customer reviews, ranking by reviews, best dishes | Free: 500 credits/month, no card |
| `TAVILY_API_KEY` + `GROQ_API_KEY` | Web ratings, understanding free-text cravings, web recommendations in the Occasion finder | Free plans |

Where to get each key, and every other setting, is in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Project structure

```
Restaurant_Finder/
├── run.py                  Start here:  python run.py
├── requirements.txt        Packages to install
├── .env.example            Settings template (copied to .env on first start)
│
├── app/                    The application
│   ├── main.py             Creates the web app and connects the pieces
│   ├── config.py           Folders and settings (reads .env)
│   ├── state.py            Objects shared by all routes (AI, reviews, search cache)
│   ├── schemas.py          Shape of the data the browser sends
│   ├── cache.py            Small in-memory cache
│   ├── routes/             Web addresses (what the browser calls)
│   │   ├── pages.py          the search page and the restaurant page
│   │   ├── search.py         search by food, by name and by occasion
│   │   ├── reviews.py        ratings and customer reviews
│   │   └── system.py         /health and /ai-check (status pages for you)
│   ├── services/           The real work (no web code in here)
│   │   ├── osm_places.py     free OpenStreetMap search, by food and by name
│   │   ├── occasion_service.py  ranks restaurants for an occasion
│   │   ├── reviews_service.py   Google reviews through OpenWeb Ninja
│   │   ├── ai_enrichment.py     Groq + Tavily: ratings, cravings, web recommendations
│   │   ├── dishes.py            best / worst dishes from reviews
│   │   └── google_places.py     optional paid Google Places search
│   ├── templates/          HTML pages (index.html, restaurant.html)
│   └── static/
│       ├── css/style.css   All styling
│       └── js/             The browser code, one file per job (see docs/DEVELOPMENT.md)
│           ├── common.js           helpers shared by both pages
│           ├── state.js … restore.js   the search page (11 small files)
│           └── restaurant.js       the single-restaurant page
│
├── tests/                  Automated tests:  python -m unittest
└── docs/                   Guides (see below)
```

## Documentation

* [docs/FEATURES.md](docs/FEATURES.md) – how each feature works (occasion ranking, veg signs, reviews and credits...)
* [docs/CONFIGURATION.md](docs/CONFIGURATION.md) – every setting and where to get the keys
* [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) – when something does not work
* [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) – how the code fits together, the API, and how to add a feature

## Tests

```
python -m unittest
```

The tests use fake services, so they need no keys, no internet and no quota, and they ignore your personal `.env`.

## Good to know

* OpenStreetMap is edited by volunteers, so a restaurant appears only if it is on the map. Add missing places at openstreetmap.org.
* Reviews and ratings are written by the public on Google Maps and can be incomplete or delayed.
* The occasion "fit" and budget matching are estimates: the map has no ambience or price data. Always confirm with the restaurant.
* Distances are straight-line, not road distance.
* Never share or upload your real `.env` file (it is in `.gitignore`).

Map data © OpenStreetMap contributors (ODbL).

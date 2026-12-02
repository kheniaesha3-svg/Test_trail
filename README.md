<div align="center">

# 🍽️ TasteTrail — Restaurant Finder

**Find food worth going out for.**
Search restaurants, cafés and bakeries by cuisine, by name, or by the occasion you're planning — with distances, veg / non-veg signs, Google ratings and side-by-side comparison.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![OpenStreetMap](https://img.shields.io/badge/Data-OpenStreetMap-7EBC6F?logo=openstreetmap&logoColor=white)
![Vanilla JS](https://img.shields.io/badge/Frontend-Vanilla%20JS-F7DF1E?logo=javascript&logoColor=black)
![Tests](https://img.shields.io/badge/tests-unittest-blue)
![License](https://img.shields.io/badge/license-MIT-green)

<img src="docs/images/home.png" alt="TasteTrail home page with the side menu open" width="900">

</div>

---

## 📑 Table of contents

- [About the project](#-about-the-project)
- [Features](#-features)
- [The side menu](#-the-side-menu)
- [How it works](#-how-it-works)
- [Tech stack](#-tech-stack)
- [Getting started](#-getting-started)
- [Optional API keys](#-optional-api-keys)
- [How to use it](#-how-to-use-it)
- [API reference](#-api-reference)
- [Project structure](#-project-structure)
- [Running the tests](#-running-the-tests)
- [Limitations](#-limitations)
- [Ideas for the future](#-ideas-for-the-future)
- [Contributing](#-contributing)
- [License](#-license)
- [Credits](#-credits)
- [Author](#-author)

---

## 📖 About the project

Choosing where to eat usually means jumping between maps, review sites and group chats.
**TasteTrail** puts it in one place: pick a city, tell it what you're craving (or the occasion you're planning), and it lists real restaurants from the map, with distance, food type, ratings and reviews.

It was built as a student project with a few goals in mind:

- **Works with zero setup cost.** The core search uses free OpenStreetMap data, so no API key is needed to try it.
- **Honest data.** The app shows *"not listed"* instead of guessing. Ratings come with their source, and estimates are labelled as estimates.
- **Optional power-ups.** Add free API keys to unlock Google ratings, written reviews, best dishes and web recommendations.
- **Easy to read and extend.** The backend is split into small routes and services, and the browser code is one small file per job.

---

## ✨ Features

| | Feature | What it does |
|---|---|---|
| 🍽️ | **Search by cuisine & area** | Choose a city and area (16 Gujarat cities built in) and type what you crave, e.g. *"Gujarati"*, *"pizza"*, or free text like *"something spicy"*. |
| 🔎 | **Search by name** | Finds full or partial names, tolerates small typos (*"Dominos"* finds *"Domino's Pizza"*), and lists every outlet of a chain. |
| 🎉 | **Occasion finder** | Birthday, date night, anniversary, family dinner, business meeting… Add group size and budget; restaurants are ranked with plain-English reasons for each fit. |
| 📍 | **Distances** | Optionally share your location to see approximate distance to each place and sort nearest first. |
| ⭐ | **Ratings & reviews** | Google rating, review count, written reviews and a weighted ranking (4.5★ from 2,000 reviews beats 4.8★ from 3). |
| 🥘 | **Best dishes** | Dishes customers praise or warn about, taken from the reviews. |
| 🥬 | **Veg / non-veg sign** | Green, red, both, or *not listed* — with a dashed *"Likely"* sign when it is typical for the food but not confirmed. |
| ⚖️ | **Compare** | Put 2–3 restaurants side by side (rating, distance, food type and more). |
| 🎚️ | **Filters** | Minimum rating, distance, and veg / non-veg preference, working together. |
| 🚫 | **Closed-place filtering** | Drops listings marked permanently closed on the map, and (with a reviews key) places Google lists as permanently closed. |
| 📱 | **Responsive** | Works on desktop, tablet and phone. |

---

## 🧭 The side menu

A professional side panel puts every way of searching in one place. It fills in the normal forms and filters and then runs the same search code, so cards, filters, reviews and compare all behave the same.

<div align="center">
<img src="docs/images/mobile-menu.png" alt="Side menu on a phone" width="300">
</div>

| Group | Option | What it does |
|---|---|---|
| **Search your way** | By cuisine & area | Jumps to the main search form |
| | By restaurant name | Jumps to the name field |
| | For your occasion | Jumps to the occasion finder |
| **Quick finds** | 📍 Nearest restaurants | Asks for your location and sorts results nearest first |
| | ⭐ Top rated | Sets the minimum rating to 4.0★ and ranks by Google reviews (uses review credits) |
| | 🥬 Veg friendly | Hides places known to be non-veg |
| | 🎲 Surprise me | Highlights one random pick |
| **Popular cravings** | One-tap cuisines | Gujarati thali, street food, cafés & bakery, pizza, South Indian, Chinese, fast food, Italian |
| **Tools** | Compare restaurants | Opens the comparison once 2–3 cards are ticked |
| | Reset filters | Shows every restaurant again |

On wide screens the menu starts open (and remembers if you hide it); on phones it slides in from the **☰ Menu** button.

---

## ⚙️ How it works

```mermaid
flowchart LR
    U[Browser<br/>HTML · CSS · vanilla JS] -->|search request| API[FastAPI app]

    API --> OSM[osm_places<br/>search by food / name]
    API --> OCC[occasion_service<br/>rank for an occasion]
    API --> REV[reviews_service<br/>Google ratings & reviews]
    API --> AI[ai_enrichment<br/>web ratings & cravings]

    OSM --> NOM[(Nominatim<br/>place → coordinates)]
    OSM --> OVP[(Overpass API<br/>OpenStreetMap restaurants)]
    REV --> OWN[(OpenWeb Ninja<br/>Google Maps data)]
    AI --> TAV[(Tavily<br/>web search)]
    AI --> GRQ[(Groq<br/>reads pages)]

    OSM -.-> C[(.cache/<br/>6-hour map cache)]
```

1. **Nominatim** turns *"Sargasan, Gandhinagar, Gujarat"* into coordinates.
2. **Overpass (OpenStreetMap)** returns restaurants, cafés, fast-food places and bakeries around that point. This is the trusted list of *which places exist*.
3. Results are **filtered** by your food (cuisine tag, type of place, or a word in the name). Places whose cuisine isn't recorded appear afterwards, clearly marked.
4. Optional services **enrich** the cards: Google ratings and reviews (OpenWeb Ninja), web ratings and veg hints (Tavily + Groq).
5. The browser draws the cards and applies filters, sorting and compare without reloading the page.

Map data is cached for 6 hours (and old data is reused if every map server is down), so repeat searches are fast and polite to the free public servers.

---

## 🛠️ Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.10+, [FastAPI](https://fastapi.tiangolo.com/), Uvicorn, Jinja2 |
| Frontend | HTML, CSS, vanilla JavaScript (no framework, no build step) |
| Map data | OpenStreetMap via Nominatim + Overpass (free) |
| Ratings & reviews | OpenWeb Ninja *Local Business Data* API (optional) |
| Web ratings & AI | Tavily search + Groq models (optional) |
| Testing | Python `unittest` with fake services |

---

## 🚀 Getting started

### Prerequisites

- **Python 3.10 or newer** ([python.org](https://www.python.org/downloads/))
- `git` (to clone the project)

### Install and run

```bash
# 1. Get the code
git clone https://github.com/<your-username>/Restaurant_Finder.git
cd Restaurant_Finder
```

<table>
<tr><th>Windows</th><th>macOS / Linux</th></tr>
<tr><td>

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

</td><td>

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

</td></tr>
</table>

`run.py` creates your `.env` file on the first start, shows which features are switched on, and opens the site at **http://127.0.0.1:8000**. Stop it with `Ctrl+C`.

Useful options:

```bash
python run.py --port 8001     # use another port
python run.py --no-browser    # don't open the browser
python run.py --reload        # restart automatically when you edit code
```

> **No key? No problem.** Every API key is optional. Without any, you still get restaurant search, name search, the occasion finder (map-based), filters, distances and compare.

---

## 🔑 Optional API keys

Add keys to the `.env` file, then restart the app. Keys stay on the server and are never sent to the browser.

| Key in `.env` | What it unlocks | Cost |
|---|---|---|
| `OPENWEBNINJA_API_KEY` | Google ratings, *Rank by customer reviews*, written reviews, best dishes | Free: 500 credits/month, no card |
| `TAVILY_API_KEY` **+** `GROQ_API_KEY` | Web ratings, free-text cravings, veg hints, web recommendations in the occasion finder | Free plans |

The app has built-in limits that protect your free plans (for example `MAX_REVIEW_CREDITS_PER_MONTH`, `MAX_RATING_LOOKUPS_PER_DAY`).
Where to get each key and every other setting is in **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)**.

> ⚠️ **Never commit your real `.env` file.** It is already listed in `.gitignore`. Use `.env.example` as the template.

---

## 🧑‍🍳 How to use it

1. **Pick where.** Choose a city (and optionally an area) in the main search.
2. **Pick what.** Type a cuisine, tap a popular craving in the side menu, or enter a restaurant name.
3. **Or plan an occasion.** Use *For your occasion*, then add the number of people and your budget per person.
4. **Share your location (optional).** Press *Use my location* to see distances, or use *Nearest restaurants* in the side menu.
5. **Narrow it down.** Use the filters (rating, distance, veg / non-veg) and press **Apply filters**.
6. **Rank by reviews.** Press **⭐ Rank by customer reviews** to check Google ratings 10 restaurants at a time.
7. **Look closer.** Open **Customer reviews** on any card for written reviews and best dishes.
8. **Decide.** Tick **Compare** on 2–3 cards and open the side-by-side view.

---

## 🔌 API reference

The app exposes a small JSON API (the browser uses the same endpoints). Interactive docs are generated by FastAPI at **`/docs`** while the app is running.

| Method | Endpoint | Purpose | Main parameters |
|---|---|---|---|
| `GET` | `/search` | Restaurants by cuisine | `location`, `food` |
| `GET` | `/search-by-name` | Restaurants by full or partial name | `name`, `location` |
| `POST` | `/occasion-search` | Restaurants ranked for an occasion | JSON body: `occasion`, `location`, `food`, `budget`, `people` |
| `GET` | `/rating` | Web rating found through Tavily + Groq | `name`, `location` |
| `GET` | `/review-score` | Google rating and review count | `name`, `location`, `lat`, `lng` |
| `GET` | `/reviews` | Rating summary, written reviews, best dishes | `name`, `location`, `lat`, `lng`, `sort` |
| `GET` | `/health` | Shows which features are switched on and quota usage | — |
| `GET` | `/ai-check` | Checks that Tavily and Groq really work | — |

Search endpoints accept the optional headers `X-User-Latitude` and `X-User-Longitude` to include distances.

**Example**

```bash
curl "http://127.0.0.1:8000/search?location=Gandhinagar,%20Gujarat&food=Gujarati%20food"
```

---

## 🗂️ Project structure

```
Restaurant_Finder/
├── run.py                     Start here:  python run.py
├── requirements.txt           Packages to install
├── .env.example               Settings template (copied to .env on first start)
│
├── app/
│   ├── main.py                Creates the web app and connects the pieces
│   ├── config.py              Folders and settings (reads .env)
│   ├── state.py               Objects shared by all routes (AI, reviews, search cache)
│   ├── schemas.py             Shape of the data the browser sends
│   ├── cache.py               Small in-memory cache
│   ├── routes/                Web addresses (what the browser calls)
│   │   ├── pages.py             the search page and the restaurant page
│   │   ├── search.py            search by food, by name and by occasion
│   │   ├── reviews.py           ratings and customer reviews
│   │   └── system.py            /health and /ai-check
│   ├── services/              The real work (no web code in here)
│   │   ├── osm_places.py        free OpenStreetMap search
│   │   ├── occasion_service.py  ranks restaurants for an occasion
│   │   ├── reviews_service.py   Google reviews through OpenWeb Ninja
│   │   ├── ai_enrichment.py     Tavily + Groq: ratings, cravings, recommendations
│   │   ├── dishes.py            best / worst dishes from reviews
│   │   └── google_places.py     optional paid Google Places search
│   ├── templates/             HTML pages (index.html, restaurant.html)
│   └── static/
│       ├── css/style.css      All styling
│       └── js/                The browser code, one small file per job
│           ├── common.js, state.js, cards.js, filters.js, compare.js …
│           ├── sidebar.js       the side menu and quick finds
│           └── restaurant.js    the single-restaurant page
│
├── tests/                     Automated tests
└── docs/                      Guides and screenshots
```

---

## 🧪 Running the tests

```bash
python -m unittest
```

The tests use fake services, so they need **no keys, no internet and no quota**, and they ignore your personal `.env`. They also guard the project layout (for example, that every script a page loads exists and loads in a safe order).

---

## ⚠️ Limitations

Being honest about the data helps people use the app well:

- **OpenStreetMap is volunteer-edited.** A restaurant appears only if it's on the map. You can add missing places at [openstreetmap.org](https://www.openstreetmap.org/).
- **Open / closed status is not guaranteed.** A listing with no closure tag has an *unknown* status. With a reviews key, *Rank by customer reviews* also removes places Google lists as permanently closed. Always check before travelling.
- **The map has no prices or ambience data.** Occasion "fit" and budget matching are estimates based on the type of place, name and tags.
- **Ratings and reviews are written by the public** on Google Maps and can be incomplete or delayed.
- **Distances are straight-line**, not road distance.
- **Veg / non-veg is often unlisted.** The app shows *"not listed"* rather than guessing.

---

## 💡 Ideas for the future

- [ ] "Open now" filter (needs reliable opening-hours data)
- [ ] Budget-per-person filter on the main search
- [ ] Map view of results
- [ ] Save favourite restaurants
- [ ] More cities and areas beyond Gujarat

Have another idea? Open an issue!

---

## 🤝 Contributing

Contributions, bug reports and ideas are welcome.

1. Fork the repository
2. Create a branch: `git checkout -b feature/my-idea`
3. Make your change and run `python -m unittest`
4. Commit and push: `git commit -m "Add my idea"` then `git push origin feature/my-idea`
5. Open a Pull Request

See **[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)** for how the code fits together and how to add a feature.

More guides: **[Features](docs/FEATURES.md)** · **[Configuration](docs/CONFIGURATION.md)** · **[Troubleshooting](docs/TROUBLESHOOTING.md)**

---

## 📄 License

Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for details.

---

## 🙏 Credits

- Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL), served through [Nominatim](https://nominatim.org/) and the [Overpass API](https://overpass-api.de/)
- Customer ratings and reviews from Google Maps via [OpenWeb Ninja](https://www.openwebninja.com/)
- Web search by [Tavily](https://tavily.com/) and language models by [Groq](https://groq.com/)
- Built with [FastAPI](https://fastapi.tiangolo.com/)

---

## 👩‍💻 Author

**Aesha Kheni**
GitHub: [@your-username](https://github.com/your-username)

If you find this project useful, consider giving it a ⭐ on GitHub!

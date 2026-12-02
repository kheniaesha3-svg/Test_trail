# Configuration

All settings live in the `.env` file in the project folder. `python run.py` creates it from
`.env.example` on the first start. **Every setting is optional.** A blank line or a value that is not a
number simply means "use the default". After editing `.env`, stop the app (`Ctrl+C`) and start it again.

## API keys

| Setting | What it unlocks | Where to get it |
|---|---|---|
| `OPENWEBNINJA_API_KEY` | Customer reviews, *Rank by customer reviews*, best dishes | <https://app.openwebninja.com/api/local-business-data> – free, 500 credits/month, no card. Subscribe to the **Local Business Data** API. |
| `TAVILY_API_KEY` | Ratings found on the web, veg / non-veg hints, web recommendations for occasions | <https://tavily.com> (free plan) |
| `GROQ_API_KEY` | Understands free-text cravings ("something spicy"), reads web pages for ratings and recommendations | <https://console.groq.com> (free plan) |
| `GOOGLE_PLACES_API_KEY` | *Not needed.* Switches the food search to Google Places (paid). Name search and the Occasion finder always use OpenStreetMap. | Google Cloud Console |

The Tavily and Groq features need **both** keys. Keys stay on the server and are never sent to the browser.
When the app starts, `run.py` prints which features are on. `http://127.0.0.1:8000/health` shows the same.

## Limits that protect your free plans

| Setting | Default | Meaning |
|---|---|---|
| `MAX_RATING_LOOKUPS_PER_DAY` | `100` | Daily cap on Tavily / Groq lookups (ratings, dishes, occasion recommendations). |
| `MAX_REVIEW_CREDITS_PER_MONTH` | `450` | The app stops calling OpenWeb Ninja at this many credits (the free plan has 500). The count is saved in `.cache/review_usage.json`, so restarting does not reset it. |
| `REVIEWS_PER_RESTAURANT` | `5` | Written reviews fetched per restaurant (1 credit each, 3–5 allowed). Lower it to save credits. |
| `REVIEW_MATCH_CANDIDATES` | `3` | Google listings checked to find the right restaurant (1 credit each). |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | The Groq model used. |

## How much of the map is searched

| Setting | Default | Meaning |
|---|---|---|
| `OSM_MAX_RADIUS_M` | `10000` | Search radius (metres) around the middle of a city or area. Larger finds more but is slower. |
| `OSM_NEARBY_RADIUS_M` | `4000` | Search radius around you when you press *Use my location* and you are inside the chosen area. |
| `OSM_MAX_RESULTS` | `100` | Most restaurants returned by one search. |

## Other

| Setting | Meaning |
|---|---|
| `HIDE_PLACE_NAMES` | Comma-separated name parts of places that are not restaurants but are tagged as one on the map, e.g. `Zibrata,Raj Mobile`. Skipped places are logged as `Skipped non-food place`. |
| `REVIEWS_TRANSLATE` | `true` to ask the reviews API to translate reviews. Default `false`. |

To change the port, use `python run.py --port 8001` (it is a command option, not a setting).

## Where the app saves data

`.cache/` in the project folder holds downloaded map data (fresh for 6 hours) and the review-credit counter.
It is rebuilt automatically, so you can delete it at any time. It is in `.gitignore`.

# Troubleshooting

## The app will not start

| What you see | What to do |
|---|---|
| `Some packages are missing …` | Run `pip install -r requirements.txt` (activate your virtual environment first). |
| `TasteTrail needs Python 3.10 or newer` | Install a newer Python from python.org. |
| `Port 8000 is already in use` | TasteTrail may already be running. Close it, or use `python run.py --port 8001`. |
| `Could not import module "main"` | The project was reorganised: the old `uvicorn main:app` command no longer exists. Use `python run.py`, or `uvicorn app.main:app --reload`. |
| You edited `.env` but nothing changed | `.env` is read only at start. Stop the app (`Ctrl+C`) and start it again. |

## Ratings or veg / non-veg are not appearing

1. Open <http://127.0.0.1:8000/ai-check>. It makes one tiny Tavily search and one tiny Groq call and prints the real error (wrong key, model not allowed, rate limit…).
2. Open <http://127.0.0.1:8000/health>. `tavily_ready` and `groq_ready` must be `true`, and `lookups_used_today` must be below `lookup_limit_per_day` (raise `MAX_RATING_LOOKUPS_PER_DAY` if you hit it while testing).
3. Hover the rating badge on a card: the tooltip says why there is no rating (no page found, no rating published, AI did not answer…).
4. The first 8 cards are looked up automatically; the others have a **Find rating & veg/non-veg** button.
5. After a code update, hard-refresh the browser (`Ctrl+F5`).

Failed lookups are never cached, so just search again.

## "The free map servers are busy"

The public Overpass servers are shared and often overloaded. The app handles this in layers:

1. Area data is saved in `.cache/` (fresh for 6 hours) and the food filter runs locally, so changing the food never re-downloads.
2. Four public Overpass servers are tried in turn; the next starts if the current one is slow.
3. If all fail, older saved data is shown with a notice.
4. If nothing is saved, a smaller list is fetched from Nominatim (a different server).

The very first search for a new area can take up to about a minute when the servers are struggling. Try again after a minute, or search an area you used before.
The server list is `OVERPASS_URLS` in `app/services/osm_places.py`.

## Customer reviews

* *"Switched off"*: `reviews_ready` in `/health` is `false`. Check `OPENWEBNINJA_API_KEY` in `.env`, then restart.
* *"Key was rejected"*: wrong key, not subscribed to the **Local Business Data** API, or no credits left on the plan.
* *"Monthly review credit limit"*: raise `MAX_REVIEW_CREDITS_PER_MONTH` (only if your plan allows it) or wait for next month.
* *"No matching Google Maps listing"*: the restaurant is not on Google Maps under a similar name within 1 km (map names are sometimes different or in another script).
* The review panel shows only a sample (3–5 reviews); the link at the bottom opens all reviews on Google Maps.

## Occasion finder

* *"Web recommendations are off"*: add both `TAVILY_API_KEY` and `GROQ_API_KEY` to `.env` and restart. The ranking from map data still works without them.
* *"We couldn't find a place called …"*: type a city or area the map knows, for example `Gandhinagar` or `Satellite, Ahmedabad`.
* Few "Great fit" results: the map often lacks seating or reservation tags, so many places can only score from their type and name. Web recommendations (when enabled) add the strongest signal.

## A place that is not a restaurant shows up

OpenStreetMap is edited by volunteers, so a shop is sometimes tagged as a restaurant. The app already skips places whose type is not food and names with shop words
(collection, boutique, garments, jewellers…). If one still slips through, add part of its name to `HIDE_PLACE_NAMES` in `.env` (e.g. `HIDE_PLACE_NAMES=Zibrata,Raj Mobile`) and restart.

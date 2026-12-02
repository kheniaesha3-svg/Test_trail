# Features

How each part of TasteTrail works, in plain language.

## Find by food

Choose a city and area and type what you crave. Leave it on **Any cuisine** to see everything.

1. **Nominatim** turns "Sargasan, Gandhinagar, Gujarat" into coordinates.
2. **Overpass (OpenStreetMap)** returns the restaurants, cafes, fast-food places and bakeries around it. This is the trusted list of *which places exist*.
3. Only places that match your food are shown (cuisine tag, type of place, or a word in the name). Places whose cuisine is **not recorded at all** are shown afterwards, under *"Other places that may serve …"*, with a dashed card. Places with a *different* recorded cuisine stay hidden.
4. With a Groq key, free-text cravings the keyword list does not know ("something spicy") are translated into cuisines, and the page shows how it understood you.
5. Distances use real coordinates if you press **Use my location**. If you are inside the chosen area, the search is centred on you.

## Find by name

Type part of a restaurant's name in **Restaurant name** and search. It finds full names, partial names and
close spellings ("Dominos" finds "Domino's Pizza"), ignores the cuisine filter, and lists every outlet of a chain
(nearest first if you shared your location).

## Side menu

The **Menu** on the left (the **☰ Menu** button on a phone) puts every way of searching in one place. It does not search by itself: it fills in the normal forms and filters and then uses the same search code, so cards, filters, reviews and compare behave exactly as before. The code is `app/static/js/sidebar.js`.

* **Search your way:** By cuisine & area, By restaurant name, For your occasion (each scrolls to its form and focuses the first field).
* **Quick finds** (one click, in the city and area chosen at the top):
  * **Nearest restaurants** asks for your location and sorts the results nearest first.
  * **Top rated** sets the minimum rating to 4.0★ and runs *Rank by customer reviews* once (10 restaurants, up to 30 review credits). Without an OpenWeb Ninja key it only sorts by the ratings already found.
  * **Veg friendly** hides places known to be non-veg.
  * **Surprise me** highlights one random restaurant from the results.
* **Popular cravings:** one-tap cuisines (Gujarati thali, street food, cafés & bakery, pizza, South Indian, Chinese, fast food, Italian).
* **Tools:** Compare restaurants (opens the comparison once 2–3 cards are ticked) and Reset filters.

On wide screens the menu starts open and remembers if you hide it. A reloaded "Nearest" search keeps its order (`sort=distance` in the address).

## Occasion finder

Fill in the **Find restaurants for your occasion** panel: occasion, city or area, optional food preference,
budget per person and number of people.

The results are real restaurants from the map, shown as the normal cards (address, veg sign, reviews, Compare,
Filters), each with a **fit badge** (Great fit, Good fit, Possible fit, Basic match) and the reasons in plain English.

How the ranking works (`app/services/occasion_service.py`):

* **Map signals:** the kind of place (restaurant, cafe, fast food…), words in its name (rooftop, banquet, lounge…) and tags (outdoor seating, reservations, capacity, Wi-Fi, air conditioning…). Each occasion has its own rules, so a rooftop lounge scores well for a date and a fast-food stall does not.
* **Number of people:** from 8 people, places with enough seats and banquet / buffet / family-style places rank higher; places that are too small rank lower.
* **Budget per person:** the map has no prices, so this is an estimate from the type of place and its name (below about ₹400 favours casual places; from about ₹1500 favours upscale-sounding ones). The card says so.
* **Web recommendations** (needs `TAVILY_API_KEY` and `GROQ_API_KEY`): Tavily finds pages that recommend places for the occasion; Groq may only copy restaurant names out of them, and a name is kept only if it is written word for word in that page. A recommended restaurant that is also on the map gets a bonus and a source link. Names that are not on the map appear under *"Also suggested on the web"* with a **Search by name** button. This uses one lookup credit and is cached for 6 hours.

The fit is an **estimate**: OpenStreetMap does not describe ambience or prices, so always confirm with the restaurant.
Your search is kept in the page address, so reloading repeats it.

## Filters

One panel under the search box. Choose values, then press **Apply filters** (pressing a Find button applies them too; **Reset** clears them).
The list says how many places were hidden and why, and the choices are kept in the page address.

* **Minimum rating:** 3.5 / 4.0 / 4.5 ★ and above (uses customer ratings; press *Rank by customer reviews* to fetch them).
* **Distance:** within 1 / 3 / 5 / 10 km. It needs your location: choosing it asks the browser for permission. If you refuse, the filter is not applied and the page says so.
* **Food preference:** *Veg friendly* hides places known to be non-veg; *Non-veg available* hides pure-veg places.
* A place whose value is unknown (no rating yet, no distance, food type not listed) is never hidden by that filter, and the status line says how many.
* There is no budget filter because the map has no price data.

## Compare

Tick **Compare** on 2–3 cards and press **Compare restaurants**. The table shows Google rating, verdict, number of
reviews, distance, food type, cuisine, best dishes, dishes to skip and what diners say (plus occasion fit when you
came from the Occasion finder). Green cells mark the best rating and the nearest place. It reuses the reviews
cache, so restaurants you already opened cost no extra credits.

## Customer reviews (OpenWeb Ninja)

* **⭐ Customer reviews** on a card opens that restaurant's page in a new tab: Google rating, a verdict (Excellent / Very good / Good / Mixed / Poor), the number of reviews, a star mix and written reviews (sortable).
* **⭐ Rank by customer reviews** looks up the Google rating of 10 restaurants at a time and puts the best first. The score is *weighted*, so 4.8 from 3 reviews does not beat 4.5 from 2,000 reviews. Ratings based on fewer than 10 reviews get a "few reviews" warning.
* **The match is verified.** The Google listing must have a similar name and be within 1 km of the map location; otherwise the app says "no matching listing" instead of showing another restaurant's reviews.
* **Credits:** the API bills 1 credit per business or review returned. Nothing is called automatically; only your clicks use credits. Opening a restaurant's reviews costs up to `REVIEW_MATCH_CANDIDATES` + `REVIEWS_PER_RESTAURANT` (8 by default), once, then it is cached (restaurant 24 h, reviews 6 h). Ranking 10 restaurants costs up to 30. The app stops at `MAX_REVIEW_CREDITS_PER_MONTH`.

## Best dishes

On a restaurant's page, **🍽 Best dishes** lists the dishes customers name and whether they liked them: 👍 Loved, 😐 Mixed or 👎 Skip, with how many reviews mention each dish and the sentence it is based on.

* It uses reviews already fetched, so it costs **no extra credits**.
* Dishes come from a built-in dictionary (`app/services/dishes.py`, about 200 Indian, street-food, Chinese, fast-food, dessert and drink names). Add your own to `DISH_NAMES`.
* With a Groq key, AI also finds dishes missing from the dictionary, but a dish is accepted only if its name is written word for word in a review.
* Only 3–5 reviews are fetched per restaurant, so many restaurants will show only a few dishes or none.

## Veg / Non-veg sign

Every card shows a sign like Indian food packaging: green = **Pure Veg**, red = **Non-Veg**, both = **Veg & Non-Veg**, grey `?` = **not listed**.

* **Veg options available** (one green sign): the map says vegetarian dishes are served, but not whether the place is pure veg.
* A **dashed** sign labelled **"Likely …"** means typical for that food (dosa, ice cream, tandoori…) but not confirmed.
* **"Veg & Non-Veg" needs positive evidence of non-veg food**: a chicken / seafood / kebab cuisine tag, "Non-Veg" or "Veg & Non-Veg" in the name, or a web page naming meat dishes next to "veg & non-veg".

Evidence order: **1. Confirmed** (map tags or explicit words in the name) → **2. Likely** (typical for the food type) → **3. From the web** (Tavily, only for places still unknown). Hover a sign to see its source. Many places publish nothing, so "not listed" is common and is shown instead of guessing.

## Ratings on the cards

OpenStreetMap has no ratings, so they come from public web pages found by Tavily. Groq may only copy a rating that is
explicitly written in a snippet naming that restaurant, and the code re-checks that the number literally appears in the
snippet. Many restaurants simply have no rating in a snippet; those cards stay on *Rating: see Google Maps*, deliberately (no guessing).
The first 8 cards are looked up automatically; the others have a **Find rating & veg/non-veg** button to save your free quota.

## How complete are the results?

OpenStreetMap is edited by volunteers, so a restaurant appears only if it is on the map. To get as much as the free data
allows, the app searches up to 10 km around a city centre (`OSM_MAX_RADIUS_M`), shows places with unlisted cuisine after the
confirmed matches, centres the search on you when you share your location, and returns up to 100 results (`OSM_MAX_RESULTS`).
Saved map data is reused for 6 hours, and four public map servers are tried in turn (see Troubleshooting).

## The restaurant page

`/restaurant?name=…&location=…` (opened by **⭐ Customer reviews**) shows one restaurant: its name as the page title, the
Google rating, best dishes, star mix, sortable reviews and a link to Google Maps. It opens in a new tab, so your search results stay where they were.


## Permanently closed restaurant filtering

The OpenStreetMap search pipeline now rejects listings carrying explicit closure/lifecycle tags such as `closed=yes`, `permanently_closed=yes`, `disused:amenity`, `abandoned:amenity`, or `lifecycle=closed`. This shared filter is used by searches by food, by name, and by occasion.

The Occasion finder also checks Tavily source snippets before accepting a Groq-extracted web recommendation. It rejects a restaurant when a source mentions that exact name close to an explicit permanent-closure statement. The existing source/name validation remains in place, and unsupported AI-generated reasons are omitted.

This is an evidence-based filter, not a live business registry. OpenStreetMap records may be incomplete or stale, and an unmarked listing is not proof that the restaurant is currently open.

### Google Maps closure check

OpenStreetMap often has no closure information, so a restaurant that shut down can still appear in the list. When an OpenWeb Ninja key is set, every Google lookup (*Rank by customer reviews*, a card's *Customer reviews*, *Compare*) also reads the listing's business status. A restaurant that Google Maps lists as **permanently closed** (`CLOSED_PERMANENTLY` / "Permanently closed") is removed from the results and no review credits are spent on it. Temporarily closed places are not removed. The check runs only for restaurants you look up, so press *Rank by customer reviews* (10 at a time) to clean the list.

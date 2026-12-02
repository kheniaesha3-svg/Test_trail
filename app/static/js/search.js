// Search helpers shared by every search, and the main search form (food / name).
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

// ---------------------------------------------------------------------------
// Pieces shared by every kind of search (cuisine, restaurant name, occasion), so all of them
// show the same restaurant cards, filters, customer reviews, ranking and compare.
// ---------------------------------------------------------------------------

// Small hook list: the side menu uses it to do something (sort, rank) once the next search has
// drawn its cards. A hook that is not used within 90 seconds is dropped.
const resultsHooks = [];
function afterNextResults(callback) {
    resultsHooks.length = 0;
    resultsHooks.push({ callback, at: Date.now() });
}
function runResultsHooks() {
    for (const { callback, at } of resultsHooks.splice(0)) {
        if (Date.now() - at > 90000) continue;
        try {
            Promise.resolve(callback()).catch((error) => console.error("Results hook failed:", error));
        } catch (error) {
            console.error("Results hook failed:", error);
        }
    }
}

// A readable message from an API error (FastAPI sends validation problems as a list).
function apiErrorMessage(data, fallback) {
    const detail = data && data.detail;
    if (Array.isArray(detail)) {
        const text = detail.map((item) => item && item.msg).filter(Boolean).join("; ");
        return text || fallback;
    }
    return typeof detail === "string" && detail ? detail : fallback;
}

function locationHeaders() {
    return userCoordinates
        ? { "X-User-Latitude": String(userCoordinates.latitude), "X-User-Longitude": String(userCoordinates.longitude) }
        : {};
}

// Take the filter dropdowns as the applied filters. A distance filter needs the visitor's
// location, so ask for it first. -> a notice to show when the distance filter had to be dropped.
async function commitFiltersBeforeSearch(busyButton) {
    const wantedFilters = readFilterInputs();
    let filterNotice = "";
    if (wantedFilters.distance > 0 && !userCoordinates) {
        busyButton.disabled = true;
        filterStatus.classList.remove("warn");
        filterStatus.textContent = "The distance filter needs your location. Please allow location access…";
        const located = await requestLocation();
        busyButton.disabled = false;
        if (!located) {
            wantedFilters.distance = 0;
            distanceFilter.value = "0";
            filterNotice = "Distance filter not applied: your location is not available.";
        }
    }
    appliedFilters = wantedFilters;
    applyFiltersButton.classList.remove("is-dirty");
    return filterNotice;
}

function resetResultsView(title, statusText, filterNotice = "") {
    resultsContainer.replaceChildren();
    webPicks.replaceChildren();
    webPicks.hidden = true;
    reviewTools.hidden = true;
    filterStatus.textContent = filterNotice;
    filterStatus.classList.toggle("warn", Boolean(filterNotice));
    clearCompare();
    rankButton.textContent = "⭐ Rank by customer reviews";
    rankButton.disabled = false;
    resultCount.textContent = "";
    resultsTitle.textContent = title;
    statusMessage.className = "status";
    statusMessage.textContent = statusText;
}

function scrollToResults() {
    document.querySelector(".results-section")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

// Draw a /search-style response: cards, filters, ratings and the status line.
// -> true when at least one restaurant was shown.
function showSearchResults(data, { title, filterNotice = "", emptyMessage = "No restaurants found. Try another location or cuisine." }) {
    const results = Array.isArray(data.results) ? data.results : [];

    resultsTitle.textContent = title;
    resultCount.textContent = `${results.length} restaurant(s) found`;

    if (results.length === 0) {
        resultsHooks.length = 0;
        statusMessage.textContent = data.message || emptyMessage;
        return false;
    }

    reviewsEnabled = true;                       // always show the buttons...
    reviewsConfigured = Boolean(data.reviews_enabled);   // ...and explain if the API key is missing
    currentLocation = data.location;

    const fragment = document.createDocumentFragment();
    const cards = [];

    for (const restaurant of results) {
        const card = renderRestaurant(restaurant, data.location);
        cards.push(card);
        fragment.appendChild(card);
    }

    resultsContainer.appendChild(fragment);
    placePossibleDivider();
    reviewTools.hidden = false;
    resultsHaveDistance = Boolean(userCoordinates);
    applyFilters();   // apply the chosen filters to the fresh results
    if (filterNotice) {
        filterStatus.textContent = filterNotice + " " + filterStatus.textContent;
        filterStatus.classList.add("warn");
    }
    if (!reviewsConfigured) {
        rankButton.disabled = true;
        reviewToolsStatus.textContent = REVIEW_REASON_TEXT.not_configured;
    }

    if (data.ai && data.ai.lookup) {
        enrichRatings(cards, data.location);       // fills ratings in as they arrive
    }

    const hiddenNote = data.message && data.message !== "Restaurant search completed."
        ? " " + data.message.replace("Restaurant search completed. ", "")
        : "";
    const aiNote = data.ai && data.ai.understood_as
        ? ` AI understood "${data.food}" as: ${data.ai.understood_as.join(", ")}.`
        : "";
    const notice = (data.notice ? ` ${data.notice}` : "") + (data.area_note ? ` ${data.area_note}` : "");
    const note = notice + aiNote + hiddenNote + (data.source === "openstreetmap"
        ? " Click a restaurant name to see its rating on Google Maps."
        : "");
    statusMessage.textContent =
        (userCoordinates
            ? "Distances are approximate, straight-line estimates. Verify restaurant details before visiting."
            : "Search completed. Verify restaurant details before visiting.") + note;
    runResultsHooks();
    return true;
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();

    const filterNotice = await commitFiltersBeforeSearch(searchButton);
    repeatSearch = () => form.requestSubmit();

    const locationParts = [areaInput.value, cityInput.value, "Gujarat"]
        .filter(Boolean);
    const location = locationParts.join(", ");
    const restaurantName = restaurantNameInput?.value.trim() || "";
    const food = restaurantName ? "any cuisine" : (foodInput.value || "any cuisine");
    currentFood = food;

    const params = new URLSearchParams({ location });
    if (restaurantName) {
        params.set("name", restaurantName);
    } else {
        params.set("food", food);
    }
    const endpoint = restaurantName
        ? `/search-by-name?${params.toString()}`
        : `/search?${params.toString()}`;
    const headers = locationHeaders();

    // The URL is the bookmarkable state of this search. Returning to it reruns
    // the same API request and rebuilds the restaurant cards.
    const pageParams = new URLSearchParams({
        city: cityInput.value,
        area: areaInput.value,
        food: foodInput.value,
    });
    if (restaurantName) pageParams.set("name", restaurantName);
    if (appliedFilters.minRating) pageParams.set("minr", String(appliedFilters.minRating));
    if (appliedFilters.distance) pageParams.set("dist", String(appliedFilters.distance));
    if (appliedFilters.diet !== "all") pageParams.set("diet", appliedFilters.diet);
    if (userCoordinates) {
        pageParams.set("lat", String(userCoordinates.latitude));
        pageParams.set("lng", String(userCoordinates.longitude));
    }
    window.history.replaceState({}, "", `/?${pageParams.toString()}`);

    searchButton.disabled = true;

    const buttonText = searchButton.querySelector("span");

    if (buttonText) {
        buttonText.textContent = "Searching...";
    }

    resetResultsView("Finding restaurants...", "Searching for restaurants...", filterNotice);

    try {
        const response = await fetch(endpoint, { headers });
        const data = await response.json();

        if (!response.ok) {
            throw new Error(apiErrorMessage(data, "Restaurant search failed."));
        }

        showSearchResults(data, {
            title: restaurantName
                ? `Search results for “${restaurantName}”`
                : (userCoordinates ? "Nearby Restaurants" : `Restaurants in ${data.location}`),
            filterNotice,
            emptyMessage: restaurantName
                ? "No matching restaurant found. Try a shorter name or check the spelling."
                : "No restaurants found. Try another location or cuisine.",
        });
    } catch (error) {
        console.error("Restaurant search error:", error);
        resultsHooks.length = 0;

        statusMessage.className = "status error";
        statusMessage.textContent = error.message;
        resultsTitle.textContent = "Search unsuccessful";

    } finally {
        searchButton.disabled = false;

        if (buttonText) {
            buttonText.textContent = "Find restaurants";
        }
    }
});

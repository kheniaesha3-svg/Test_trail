// Result order and the Filters panel (rating, distance, food preference).
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

// Restaurants whose cuisine is not listed on the map ("possible" matches) always stay below
// the confirmed matches, whatever the sort order.
function matchGroup(card) {
    return card.dataset.match === "possible" ? 1 : 0;
}

function placePossibleDivider() {
    resultsContainer.querySelector(".possible-divider")?.remove();
    const first = resultsContainer.querySelector('.restaurant-card[data-match="possible"]');
    if (!first) return;
    const divider = createElement("div", "possible-divider");
    divider.append(
        createElement("strong", "", `Other places that may serve "${currentFood}"`),
        createElement("span", "", "Their cuisine is not listed on the map, so please check with the restaurant.")
    );
    resultsContainer.insertBefore(divider, first);
}

function sortCardsByScore() {
    const cards = [...resultsContainer.querySelectorAll(".restaurant-card")];
    const ordered = [];
    for (const group of [0, 1]) {
        const inGroup = cards.filter((card) => matchGroup(card) === group);
        const rated = inGroup
            .filter((card) => card.dataset.score)
            .sort((a, b) => Number(b.dataset.score) - Number(a.dataset.score) ||
                            Number(b.dataset.rating) - Number(a.dataset.rating));
        const rest = inGroup.filter((card) => !card.dataset.score);   // keeps the original order
        ordered.push(...rated, ...rest);
    }
    resultsContainer.append(...ordered);
    placePossibleDivider();
}

// Nearest first (needs the visitor's location, because only then do cards have a distance).
// Places without a distance stay at the end of their group. -> true when any card had a distance.
function sortCardsByDistance() {
    const cards = [...resultsContainer.querySelectorAll(".restaurant-card")];
    const ordered = [];
    for (const group of [0, 1]) {
        const inGroup = cards.filter((card) => matchGroup(card) === group);
        const near = inGroup
            .filter((card) => card.dataset.distance)
            .sort((a, b) => Number(a.dataset.distance) - Number(b.dataset.distance));
        const rest = inGroup.filter((card) => !card.dataset.distance);
        ordered.push(...near, ...rest);
    }
    resultsContainer.append(...ordered);
    placePossibleDivider();
    return cards.some((card) => card.dataset.distance);
}

// Filters: minimum rating, distance and food preference work together.
// A restaurant whose value is unknown (no rating yet, no distance, food type not listed)
// stays visible, because "unknown" is not the same as "does not match".
function applyFilters() {
    const minimum = appliedFilters.minRating;
    const maxDistance = appliedFilters.distance;
    const diet = appliedFilters.diet;
    const counts = { rating: 0, distance: 0, diet: 0, hidden: 0, unknownDistance: 0, unknownDiet: 0 };
    const cards = [...resultsContainer.querySelectorAll(".restaurant-card")];
    if (!cards.length) return counts;   // cards are still being built (applyDiet runs while rendering)

    for (const card of cards) {
        const rating = card.dataset.rating ? Number(card.dataset.rating) : null;
        const distance = card.dataset.distance ? Number(card.dataset.distance) : null;
        const type = card.querySelector(".diet-badge")?.dataset.type || "unknown";

        const failsRating = minimum > 0 && rating !== null && rating < minimum;
        const failsDistance = maxDistance > 0 && distance !== null && distance > maxDistance;
        // Veg friendly hides only places known to be non-veg; Non-veg hides only pure-veg places.
        const failsDiet = (diet === "veg" && type === "nonveg") || (diet === "nonveg" && type === "veg");

        if (maxDistance > 0 && distance === null) counts.unknownDistance += 1;
        if (diet !== "all" && (type === "unknown" || type === "vegopt")) counts.unknownDiet += 1;
        if (failsRating) counts.rating += 1;
        if (failsDistance) counts.distance += 1;
        if (failsDiet) counts.diet += 1;

        const hide = failsRating || failsDistance || failsDiet;
        card.hidden = hide;
        if (hide) counts.hidden += 1;
    }

    const divider = resultsContainer.querySelector(".possible-divider");
    if (divider) {
        divider.hidden = !cards.some((card) => card.dataset.match === "possible" && !card.hidden);
    }

    const anyFilter = minimum > 0 || maxDistance > 0 || diet !== "all";
    resultCount.textContent = cards.length
        ? (counts.hidden ? `${cards.length - counts.hidden} of ${cards.length} shown` : `${cards.length} restaurant(s) found`)
        : "";

    if (!anyFilter) {
        filterStatus.textContent = "";
    } else {
        const parts = [];
        if (counts.rating) parts.push(`${counts.rating} by rating`);
        if (counts.distance) parts.push(`${counts.distance} by distance`);
        if (counts.diet) parts.push(`${counts.diet} by food preference`);
        let text = counts.hidden ? `${counts.hidden} hidden (${parts.join(", ")}).` : "Filters applied: no restaurant is hidden.";
        if (counts.hidden === cards.length) text = "No restaurant matches these filters. Press Reset to see all of them again.";
        if (counts.unknownDistance) {
            text += resultsHaveDistance
                ? ` ${counts.unknownDistance} with no distance information stay visible.`
                : ` ${counts.unknownDistance} without a distance stay visible (they were searched without your location).`;
        }
        if (counts.unknownDiet) text += ` ${counts.unknownDiet} with an unlisted or "veg options" food type stay visible; confirm with the restaurant.`;
        filterStatus.textContent = text;
    }
    filterStatus.classList.toggle("warn", anyFilter && counts.hidden === cards.length);
    return counts;
}

function applyMinRating() {
    return applyFilters().rating;
}

// Keep the applied filters in the page address so a refresh or a bookmark restores them.
function syncFiltersToUrl() {
    const params = new URLSearchParams(window.location.search);
    if (!params.has("city") && !params.has("occasion")) return;          // no search on screen yet
    const set = (key, value, empty) => (value === empty ? params.delete(key) : params.set(key, String(value)));
    set("minr", appliedFilters.minRating, 0);
    set("dist", appliedFilters.distance, 0);
    set("diet", appliedFilters.diet, "all");
    window.history.replaceState({}, "", `/?${params.toString()}`);
}

function readFilterInputs() {
    return {
        minRating: Number(minRatingSelect.value) || 0,
        distance: Number(distanceFilter.value) || 0,
        diet: dietFilter.value || "all",
    };
}

function filtersDiffer(a, b) {
    return a.minRating !== b.minRating || a.distance !== b.distance || a.diet !== b.diet;
}

function hasResults() {
    return resultsContainer.querySelector(".restaurant-card") !== null;
}

// Highlight "Apply filters" when the dropdowns no longer match what is applied.
function markFiltersDirty() {
    const dirty = filtersDiffer(readFilterInputs(), appliedFilters);
    applyFiltersButton.classList.toggle("is-dirty", dirty);
    if (dirty && hasResults()) {
        filterStatus.classList.remove("warn");
        filterStatus.textContent = "Press Apply filters to update the list.";
    }
}

for (const select of [minRatingSelect, distanceFilter, dietFilter]) {
    select.addEventListener("change", markFiltersDirty);
}

async function onApplyFilters() {
    const wanted = readFilterInputs();
    applyFiltersButton.disabled = true;
    try {
        // Distance needs the visitor's location, and the server only sends distances when it has it.
        if (wanted.distance > 0 && !userCoordinates) {
            filterStatus.classList.remove("warn");
            filterStatus.textContent = "The distance filter needs your location. Please allow location access…";
            const ok = await requestLocation();
            if (!ok) {
                wanted.distance = 0;
                distanceFilter.value = "0";
                appliedFilters = wanted;
                applyFiltersButton.classList.remove("is-dirty");
                syncFiltersToUrl();
                if (hasResults()) applyFilters();
                filterStatus.classList.add("warn");
                filterStatus.textContent = "Distance filter not applied: your location is not available. " +
                    "Allow location access in the browser and try again.";
                return;
            }
        }
        if (wanted.distance > 0 && hasResults() && !resultsHaveDistance) {
            // Results were searched without a location, so they have no distances yet: search again.
            filterStatus.textContent = "Getting distances…";
            repeatSearch();     // the search applies the dropdown values again
            return;
        }
        appliedFilters = wanted;
        applyFiltersButton.classList.remove("is-dirty");
        syncFiltersToUrl();
        if (hasResults()) {
            applyFilters();
        } else {
            filterStatus.classList.remove("warn");
            filterStatus.textContent = "Filters saved. They will be applied when you press Find restaurants.";
        }
    } finally {
        applyFiltersButton.disabled = false;
    }
}

applyFiltersButton.addEventListener("click", onApplyFilters);
clearFiltersButton.addEventListener("click", () => {
    distanceFilter.value = "0";
    dietFilter.value = "all";
    minRatingSelect.value = "0";
    appliedFilters = readFilterInputs();
    applyFiltersButton.classList.remove("is-dirty");
    syncFiltersToUrl();
    if (hasResults()) {
        applyFilters();
        filterStatus.textContent = "Filters reset. Showing all restaurants.";
    } else {
        filterStatus.textContent = "";
    }
});

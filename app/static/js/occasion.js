// Occasion finder: its form, result badges and web suggestions.
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

// ---- occasion finder: how a result card and the web suggestions are drawn ----
function safeUrl(url) {
    return typeof url === "string" && /^https?:\/\//i.test(url) ? url : null;
}

function buildOccasionBlock(restaurant) {
    const fit = restaurant["Occasion Fit"];
    const block = createElement("div", "occasion-fit");
    block.appendChild(createElement(
        "span", `occasion-badge fit-${String(fit).toLowerCase().replace(/[^a-z]+/g, "-")}`, fit));
    const reasons = Array.isArray(restaurant["Occasion Reasons"]) ? restaurant["Occasion Reasons"] : [];
    if (reasons.length) {
        const list = createElement("ul", "occasion-reasons");
        for (const reason of reasons) list.appendChild(createElement("li", "", reason));
        block.appendChild(list);
    } else {
        block.appendChild(createElement("p", "occasion-none",
            "No special signals on the map for this occasion. Listed because it matches your search."));
    }
    const source = restaurant["Occasion Source"];
    const url = source && safeUrl(source.url);
    if (url) {
        const link = createElement("a", "occasion-source-link", `Source: ${source.name || "web page"} ↗`);
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        block.appendChild(link);
    }
    return block;
}

// A web page named a restaurant that is not on the map: look it up by name instead.
async function searchNameFromPick(name, location) {
    repeatSearch = () => searchNameFromPick(name, location);
    resetResultsView(`Looking up “${name}”...`, "Searching for restaurants...");
    scrollToResults();
    try {
        const params = new URLSearchParams({ name, location });
        const response = await fetch(`/search-by-name?${params.toString()}`, { headers: locationHeaders() });
        const data = await response.json();
        if (!response.ok) throw new Error(apiErrorMessage(data, "Restaurant search failed."));
        currentFood = "any cuisine";
        showSearchResults(data, {
            title: `Search results for “${name}”`,
            emptyMessage: "No matching restaurant found on the map. Check the source page for its address.",
        });
    } catch (error) {
        console.error("Restaurant search error:", error);
        statusMessage.className = "status error";
        statusMessage.textContent = error.message;
        resultsTitle.textContent = "Search unsuccessful";
    }
}

function renderWebPicks(data) {
    webPicks.replaceChildren();
    const picks = Array.isArray(data.web_picks) ? data.web_picks : [];
    if (!picks.length) {
        webPicks.hidden = true;
        return;
    }
    const list = createElement("ul", "web-pick-list");
    for (const pick of picks) {
        const item = createElement("li", "web-pick");
        const head = createElement("div", "web-pick-head");
        head.appendChild(createElement("strong", "", pick.name));
        const lookup = createElement("button", "link-button", "Search by name");
        lookup.type = "button";
        lookup.addEventListener("click", () => searchNameFromPick(pick.name, data.location));
        head.appendChild(lookup);
        item.appendChild(head);
        if (pick.reason) item.appendChild(createElement("p", "web-pick-reason", pick.reason));
        const url = safeUrl(pick.source_url);
        if (url) {
            const link = createElement("a", "occasion-source-link", `Source: ${pick.source_name || "web page"} ↗`);
            link.href = url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            item.appendChild(link);
        }
        list.appendChild(item);
    }
    webPicks.append(
        createElement("h3", "", `Also suggested on the web for your ${String(data.occasion || "occasion").toLowerCase()}`),
        createElement("p", "web-picks-note",
            "These names come from web pages, not from the map, so no address is shown here. " +
            "Press Search by name to look one up."),
        list
    );
    webPicks.hidden = false;
}

// ---------------------------------------------------------------------------
// Occasion finder: real restaurants ranked for an occasion, group size and budget.
// ---------------------------------------------------------------------------
const occasionForm = document.getElementById("occasion-form");
const occasionSelect = document.getElementById("occasion");
const occasionLocationInput = document.getElementById("occasion-location");
const occasionFoodInput = document.getElementById("occasion-food");
const occasionBudgetInput = document.getElementById("occasion-budget");
const occasionPeopleInput = document.getElementById("occasion-people");
const occasionButton = document.getElementById("occasion-search-button");
const OCCASION_BUTTON_TEXT = "Find occasion restaurants";

// Start with the city picked in the main search, and follow it until the visitor types their own.
let occasionLocationEdited = false;
occasionLocationInput.value = cityInput.value;
occasionLocationInput.addEventListener("input", () => { occasionLocationEdited = true; });
cityInput.addEventListener("change", () => {
    if (!occasionLocationEdited) occasionLocationInput.value = cityInput.value;
});

occasionForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const occasion = occasionSelect.value;
    const location = occasionLocationInput.value.replace(/\s+/g, " ").trim();
    const food = occasionFoodInput.value.replace(/\s+/g, " ").trim();
    const budget = Math.round(Number(occasionBudgetInput.value)) || null;
    const people = Math.round(Number(occasionPeopleInput.value)) || null;

    if (!occasion || location.length < 2) {
        statusMessage.className = "status error";
        statusMessage.textContent = "Please choose an occasion and type a city or area.";
        scrollToResults();
        return;
    }

    const filterNotice = await commitFiltersBeforeSearch(occasionButton);
    repeatSearch = () => occasionForm.requestSubmit();
    currentFood = food || "any cuisine";

    // Bookmarkable state, like the main search: reloading the page repeats this search.
    const pageParams = new URLSearchParams({ occasion, occ_location: location });
    if (food) pageParams.set("occ_food", food);
    if (budget) pageParams.set("occ_budget", String(budget));
    if (people) pageParams.set("occ_people", String(people));
    if (appliedFilters.minRating) pageParams.set("minr", String(appliedFilters.minRating));
    if (appliedFilters.distance) pageParams.set("dist", String(appliedFilters.distance));
    if (appliedFilters.diet !== "all") pageParams.set("diet", appliedFilters.diet);
    if (userCoordinates) {
        pageParams.set("lat", String(userCoordinates.latitude));
        pageParams.set("lng", String(userCoordinates.longitude));
    }
    window.history.replaceState({}, "", `/?${pageParams.toString()}`);

    occasionButton.disabled = true;
    occasionButton.querySelector("span").textContent = "Searching...";
    resetResultsView(
        `Finding places for your ${occasion.toLowerCase()}...`,
        "Ranking restaurants for your occasion. This can take a few seconds…",
        filterNotice
    );
    scrollToResults();

    try {
        const response = await fetch("/occasion-search", {
            method: "POST",
            headers: { ...locationHeaders(), "Content-Type": "application/json" },
            body: JSON.stringify({ occasion, location, food: food || null, budget, people }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(apiErrorMessage(data, "Occasion search failed."));

        const nearYou = typeof data.area_note === "string" && data.area_note.includes("of your location");
        showSearchResults(data, {
            title: nearYou ? `${occasion}: top picks near you` : `${occasion}: top picks in ${data.location}`,
            filterNotice,
            emptyMessage: "No restaurants found. Try a nearby area or leave the food preference empty.",
        });
        renderWebPicks(data);
    } catch (error) {
        console.error("Occasion search error:", error);
        statusMessage.className = "status error";
        statusMessage.textContent = error.message;
        resultsTitle.textContent = "Occasion search unsuccessful";
    } finally {
        occasionButton.disabled = false;
        occasionButton.querySelector("span").textContent = OCCASION_BUTTON_TEXT;
    }
});

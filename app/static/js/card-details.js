// How a card's rating, veg / non-veg sign and web lookups work.
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

// Convert different rating formats into a consistent format.

function formatRating(value) {
    if (value === null || value === undefined) {
        return null;
    }

    const text = String(value).trim();

    if (
        !text ||
        ["not found", "none", "null", "n/a", "unknown"].includes(
            text.toLowerCase()
        )
    ) {
        return null;
    }

    // The backend should send ratings in the format 4.6/5.
    const match = text.match(
        /^([1-5](?:\.\d{1,2})?)\s*\/\s*5$/i
    );

    if (!match) {
        return null;
    }

    const ratingNumber = Number(match[1]);

    if (
        !Number.isFinite(ratingNumber) ||
        ratingNumber <= 0 ||
        ratingNumber > 5
    ) {
        return null;
    }

    return `${ratingNumber}`;
}


// Veg / non-veg sign (green = veg, red = non-veg, like Indian food packaging).
// A dashed sign with "Likely" means typical for this kind of food, but not confirmed.
const DIET_INFO = {
    veg: { marks: ["veg"], label: "Pure Veg" },
    nonveg: { marks: ["nonveg"], label: "Non-Veg" },
    both: { marks: ["veg", "nonveg"], label: "Veg & Non-Veg" },
    vegopt: { marks: ["veg"], label: "Veg options available" },
    unknown: { marks: ["unknown"], label: "Veg / Non-veg not listed" },
};
const DIET_SOURCE_TEXT = {
    map: "From map data",
    name: "Hint from the restaurant's name",
    type: "Typical for this kind of food, not confirmed",
    web: "Found on a web page",
};

function applyDiet(card, type, source, confidence) {
    const badge = card.querySelector(".diet-badge");
    if (!badge) return;

    const key = Object.prototype.hasOwnProperty.call(DIET_INFO, type) ? type : "unknown";
    const info = DIET_INFO[key];
    const likely = confidence === "likely" && key !== "unknown";

    badge.dataset.type = key;
    badge.dataset.confidence = likely ? "likely" : "confirmed";
    badge.replaceChildren();

    for (const mark of info.marks) {
        const box = createElement("span", `diet-mark ${mark}${likely ? " likely" : ""}`);
        box.appendChild(createElement("i"));
        box.setAttribute("aria-hidden", "true");
        badge.appendChild(box);
    }
    badge.appendChild(createElement("span", "diet-label", (likely ? "Likely " : "") + info.label));

    if (key === "unknown") {
        badge.title = "This restaurant has not listed whether it is veg or non-veg. Please confirm with the restaurant.";
    } else if (key === "vegopt") {
        badge.title = "Offers vegetarian dishes. Whether it is pure veg or also serves non-veg is not listed. Please confirm with the restaurant.";
    } else {
        badge.title = `${DIET_SOURCE_TEXT[source] || "Source unknown"}. Please confirm with the restaurant.`;
    }
    applyFilters();   // the sign can change after the web lookup, so re-check the diet filter
}


// Ask the server (Tavily web search + Groq AI) for a rating and veg/non-veg info.
const MAX_AUTO_LOOKUPS = 8;     // the first cards are looked up automatically
const REASON_TEXT = {
    daily_limit: "Lookups paused: today's limit was reached.",
    search_failed: "The web search failed. Try again later.",
    model_failed: "The AI service did not answer. Try again later.",
    no_matching_results: "No web page about this restaurant was found.",
    no_rating_published: "No rating was published in the search results.",
    not_configured: "Web lookup is not set up (missing API key).",
    groq_not_configured: "AI key missing, so ratings cannot be read.",
};
let lookupLimitHit = false;

async function enrichCard(card, searchedLocation) {
    if (!card.isConnected || card.dataset.lookup === "busy" || card.dataset.lookup === "done") return;
    card.dataset.lookup = "busy";

    const badge = card.querySelector(".rating");
    const idle = badge ? badge.textContent : "";
    if (badge) {
        badge.textContent = "Checking…";
        badge.classList.add("loading");
    }

    let finished = false;
    try {
        const params = new URLSearchParams({ name: card.dataset.name, location: searchedLocation });
        const response = await fetch(`/rating?${params}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();

        // Veg / non-veg: fill in or improve the sign (never overrides a confirmed sign).
        const diet = card.querySelector(".diet-badge");
        if (data.food_type && diet) {
            const current = diet.dataset.type;
            const canImprove = current === "unknown" || current === "vegopt" ||
                (diet.dataset.confidence === "likely" && data.food_confidence === "confirmed");
            if (canImprove) {
                // The map said "has veg dishes"; a web page saying it serves non-veg means both.
                const merged = current === "vegopt" && data.food_type === "nonveg" ? "both" : data.food_type;
                applyDiet(card, merged, "web", data.food_confidence);
            }
        }

        // Rating.
        const match = String(data.rating || "").match(/^([1-5](?:\.\d)?)\/5$/);
        if (badge && badge.dataset.source === "reviews") {
            // A Google customer rating (OpenWeb Ninja) is already shown: it is more reliable, keep it.
        } else if (data.found && match && badge) {
            badge.textContent = `${match[1]} ★`;
            badge.title = "Rating found by web search and read by AI. Verify on Google Maps.";
            const note = createElement("p", "card-detail rating-source");
            const link = createElement("a", "source-link",
                `Rating from ${data.source_name || "web"}` +
                (data.review_count ? ` (${data.review_count} reviews)` : ""));
            link.href = data.source_url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            note.appendChild(link);
            addToCard(card, note);
        } else if (badge) {
            badge.textContent = idle;
            badge.title = REASON_TEXT[data.reason] || "";
        }

        if (data.reason === "daily_limit") lookupLimitHit = true;
        finished = !["daily_limit", "search_failed", "model_failed"].includes(data.reason);
    } catch (error) {
        if (badge) {
            badge.textContent = idle;
            badge.title = "The lookup failed. Try again later.";
        }
    } finally {
        if (badge) {
            badge.classList.remove("loading");
            if (badge.dataset.reviewText) badge.textContent = badge.dataset.reviewText;
        }
        card.dataset.lookup = finished ? "done" : "";
    }
}

async function enrichRatings(cards, searchedLocation) {
    lookupLimitHit = false;
    const queue = cards.slice(0, MAX_AUTO_LOOKUPS);

    // Cards beyond the automatic ones get a button, so free quota is not wasted.
    for (const card of cards.slice(MAX_AUTO_LOOKUPS)) {
        const button = createElement("button", "find-info-btn", "Find rating & veg/non-veg");
        button.type = "button";
        button.addEventListener("click", async () => {
            button.disabled = true;
            button.textContent = "Checking…";
            await enrichCard(card, searchedLocation);
            button.remove();
        });
        addToCard(card, button);
    }

    async function worker() {
        while (queue.length) {
            await enrichCard(queue.shift(), searchedLocation);
        }
    }
    await Promise.all([worker(), worker()]);

    if (lookupLimitHit) {
        statusMessage.textContent +=
            " Web lookups are paused because today's limit was reached (raise MAX_RATING_LOOKUPS_PER_DAY in .env).";
    }
}

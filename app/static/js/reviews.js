// Customer ratings on the cards (Google reviews through our server).
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

// ---------------------------------------------------------------------------------
// Customer reviews (Google Maps data through the OpenWeb Ninja API, via our server)
// Nothing here runs automatically: every API call starts from a click, because each
// business / review returned uses one of the plan's monthly credits.
// ---------------------------------------------------------------------------------
const RANK_BATCH = 10;           // restaurants checked per "Rank" click
const TERMINAL_REASONS = ["no_match", "no_rating", "permanently_closed"];      // retrying would not change the answer

// Restaurants that Google Maps lists as permanently closed are taken off the results.
let closedRemovedCount = 0;

function removePermanentlyClosed(card) {
    if (!card || !card.isConnected) return;
    card.remove();
    closedRemovedCount += 1;
    // The restaurant must not stay in the compare list either.
    if (typeof compareSelected !== "undefined" && compareSelected.delete(card)) updateCompareBar();
    if (typeof applyFilters === "function") applyFilters();   // refreshes the "N restaurant(s) found" count
}

function addToCard(card, element) {
    // Keep the reviews box last on the card, whatever else is added later.
    const box = card.querySelector(".review-box");
    if (box) card.insertBefore(element, box);
    else card.appendChild(element);
}

function reviewParams(card, location, extra = {}) {
    const params = new URLSearchParams({ name: card.dataset.name, location, ...extra });
    // Keep a restorable URL for the current search when the user opens a review page.
    params.set("return_url", window.location.pathname + window.location.search);
    if (card.dataset.lat && card.dataset.lng) {
        params.set("lat", card.dataset.lat);
        params.set("lng", card.dataset.lng);
    }
    return params;
}

function setCustomerRating(card, info) {
    const badge = card.querySelector(".rating");
    if (!badge || !info || typeof info.rating !== "number") return;

    const count = Number.isFinite(info.review_count) ? ` (${info.review_count.toLocaleString()})` : "";
    const text = `${info.rating} ★${count}`;
    badge.dataset.source = "reviews";
    badge.dataset.reviewText = text;
    // A great-looking rating from only a handful of reviews gets a neutral colour, not a green one.
    badge.dataset.tone = info.few_reviews ? "few"
        : info.label ? info.label.toLowerCase().replace(/\s+/g, "-") : "";
    badge.textContent = text;
    badge.title = `Google customer rating${info.label ? ": " + info.label : ""}` +
        `${info.few_reviews ? " (few reviews, so treat it with care)" : ""}. Source: Google Maps via OpenWeb Ninja.`;
    badge.classList.remove("loading");

    card.dataset.rating = String(info.rating);
    if (typeof info.score === "number") card.dataset.score = String(info.score);
    card.dataset.reviewChecked = "1";
}

async function fetchScore(card, location) {
    if (card.dataset.rating) return { found: true };          // already known
    if (card.dataset.scoreState === "busy") return { found: false, reason: "busy" };
    card.dataset.scoreState = "busy";

    const badge = card.querySelector(".rating");
    try {
        const response = await fetch(`/review-score?${reviewParams(card, location)}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (data.found) {
            setCustomerRating(card, data);
        } else if (data.reason === "permanently_closed") {
            removePermanentlyClosed(card);
        } else if (TERMINAL_REASONS.includes(data.reason)) {
            card.dataset.reviewChecked = "1";
            if (badge) badge.title = REVIEW_REASON_TEXT[data.reason];
        }
        return data;
    } catch (error) {
        return { found: false, reason: "network" };
    } finally {
        card.dataset.scoreState = "";
    }
}

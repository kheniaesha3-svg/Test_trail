// Helpers shared by the search page (script.js) and the restaurant page (restaurant.js).

function createElement(tag, className, text) {
    const element = document.createElement(tag);

    if (className) {
        element.className = className;
    }

    if (text !== undefined) {
        element.textContent = text;
    }

    return element;
}

function starText(rating) {
    const full = Math.max(0, Math.min(5, Math.round(rating)));
    return "★".repeat(full) + "☆".repeat(5 - full);
}

const REVIEW_REASON_TEXT = {
    not_configured: "Customer reviews are switched off: the server has no OpenWeb Ninja key. Add OPENWEBNINJA_API_KEY=your_key to the .env file, then stop the server (Ctrl+C) and start it again.",
    invalid_key: "The OpenWeb Ninja API key was rejected, or the plan has no credits left.",
    rate_limited: "The reviews service is rate-limiting requests. Try again in a minute.",
    limit_reached: "This app's monthly review credit limit was reached (MAX_REVIEW_CREDITS_PER_MONTH in .env).",
    api_unreachable: "Could not reach the reviews service. Check your internet connection.",
    api_error: "The reviews service returned an error. Try again later.",
    no_match: "No matching Google Maps listing was found for this restaurant, so no reviews are shown.",
    permanently_closed: "Google Maps lists this restaurant as permanently closed.",
    no_rating: "This restaurant is on Google Maps but has no customer rating yet.",
    network: "The request failed. Try again.",
};

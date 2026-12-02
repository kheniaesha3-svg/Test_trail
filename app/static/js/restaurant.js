// Restaurant page: customer reviews + best dishes for ONE restaurant (/restaurant?name=...&location=...).
// Needs common.js (createElement, starText, REVIEW_REASON_TEXT) to be loaded first.

const REVIEW_SORTS = [
    ["most_relevant", "Most relevant"],
    ["newest", "Newest"],
    ["highest_ranking", "Highest rated"],
    ["lowest_ranking", "Lowest rated"],
];

function ratingBars(distribution, sampleSize) {
    const wrap = createElement("div", "review-bars");
    wrap.setAttribute("aria-label", `Star mix of the ${sampleSize} reviews shown`);
    for (const star of ["5", "4", "3", "2", "1"]) {
        const count = Number(distribution[star]) || 0;
        const row = createElement("div", "review-bar-row");
        const track = createElement("div", "review-bar-track");
        const fill = createElement("div", "review-bar-fill");
        fill.style.width = `${sampleSize ? Math.round((count / sampleSize) * 100) : 0}%`;
        track.appendChild(fill);
        row.append(createElement("span", "review-bar-label", `${star}★`), track,
                   createElement("span", "review-bar-count", String(count)));
        wrap.appendChild(row);
    }
    return wrap;
}

function reviewItem(review) {
    const item = createElement("article", "review-item");

    const head = createElement("div", "review-head");
    head.appendChild(createElement("strong", "review-author", review.author || "Google user"));
    if (typeof review.rating === "number") {
        const stars = createElement("span", "review-stars", starText(review.rating));
        stars.setAttribute("aria-label", `${review.rating} out of 5 stars`);
        head.appendChild(stars);
    }
    if (review.date) head.appendChild(createElement("span", "review-date", review.date));
    item.appendChild(head);

    if (review.text) {
        const text = createElement("p", "review-text", review.text);
        item.appendChild(text);
        if (review.text.length > 220) {
            text.classList.add("clamped");
            const more = createElement("button", "review-more", "Read more");
            more.type = "button";
            more.addEventListener("click", () => {
                const open = text.classList.toggle("clamped");
                more.textContent = open ? "Read more" : "Show less";
            });
            item.appendChild(more);
        }
    } else {
        item.appendChild(createElement("p", "review-text review-empty", "Rating only, no written review."));
    }

    if (review.owner_reply) {
        const reply = createElement("blockquote", "review-reply");
        reply.appendChild(createElement("strong", "", "Owner's reply: "));
        reply.appendChild(document.createTextNode(review.owner_reply));
        item.appendChild(reply);
    }
    if (review.link && /^https:\/\//i.test(review.link)) {
        const link = createElement("a", "source-link review-link", "View on Google");
        link.href = review.link;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        item.appendChild(link);
    }
    return item;
}

const DISH_VERDICTS = {
    loved: { label: "Loved", icon: "👍" },
    mixed: { label: "Mixed", icon: "😐" },
    skip: { label: "Skip", icon: "👎" },
};

function dishRow(dish) {
    const verdict = DISH_VERDICTS[dish.verdict] || DISH_VERDICTS.mixed;
    const row = createElement("li", "dish-row");
    row.dataset.verdict = dish.verdict;
    const head = createElement("div", "dish-head");
    head.append(
        createElement("span", "dish-name", dish.name),
        createElement("span", "dish-verdict", `${verdict.icon} ${verdict.label}`),
    );
    const bits = [`mentioned in ${dish.mentions} review${dish.mentions === 1 ? "" : "s"}`];
    if (typeof dish.avg_rating === "number") bits.push(`those reviewers gave ${dish.avg_rating} ★ on average`);
    row.append(head, createElement("div", "dish-meta", bits.join(" · ")));
    if (dish.quote) row.appendChild(createElement("div", "dish-quote", `“${dish.quote}”`));
    return row;
}

function dishSection(data, biasedSort) {
    const section = createElement("section", "dish-section");
    section.appendChild(createElement("h4", "dish-title", "🍽 Best dishes, from customer reviews"));
    const info = data.dishes;
    if (!info || !info.dishes || !info.dishes.length) {
        section.appendChild(createElement("p", "review-note",
            info && info.reviews_used
                ? "No specific dish is named in these reviews, so no dish can be recommended yet."
                : "No review text is available to find dishes."));
        return section;
    }
    if (info.best && info.best.length) {
        section.appendChild(createElement("p", "dish-best", `Customers praise: ${info.best.join(", ")}`));
    }
    const list = createElement("ul", "dish-list");
    for (const dish of info.dishes) list.appendChild(dishRow(dish));
    section.appendChild(list);
    let caption = `Based only on the ${info.reviews_used} review${info.reviews_used === 1 ? "" : "s"} shown below `
        + "(a small sample): a dish named by several reviewers is more reliable than one named once.";
    if (biasedSort) {
        caption += " You sorted by highest/lowest rating, so verdicts lean one way: pick “Most relevant” for a fairer view.";
    }
    if (info.ai_assisted) caption += " Some dishes were found with AI and checked against the review text.";
    section.appendChild(createElement("p", "review-caption", caption));
    return section;
}

function renderReviewPanel(panel, info, data, onSort) {
    panel.replaceChildren();

    if (!data.found) {
        const message = createElement("p", "review-note", REVIEW_REASON_TEXT[data.reason] || "No reviews are available.");
        panel.appendChild(message);
        return false;
    }

    const summary = createElement("div", "review-summary");
    const score = createElement("div", "review-score");
    const hasRating = typeof data.rating === "number";
    score.append(
        createElement("span", "review-score-number", hasRating ? String(data.rating) : "–"),
        createElement("span", "review-score-stars", hasRating ? starText(data.rating) : ""),
    );
    const meta = createElement("div", "review-meta");
    if (data.label) {
        const chip = createElement("span", "review-chip", data.label);
        chip.dataset.tone = data.label.toLowerCase().replace(/\s+/g, "-");
        meta.appendChild(chip);
    }
    const countText = Number.isFinite(data.review_count)
        ? `${data.review_count.toLocaleString()} Google reviews` : "Number of reviews unknown";
    meta.appendChild(createElement("span", "review-count", countText));
    if (data.few_reviews) {
        meta.appendChild(createElement("span", "review-warning", "Few reviews: treat this rating with care."));
    }
    summary.append(score, meta);
    panel.appendChild(summary);

    // Sorting by highest / lowest rating makes the sample one-sided, so a star mix would mislead.
    const biasedSort = ["highest_ranking", "lowest_ranking"].includes(data.sort);
    if (data.dishes) panel.appendChild(dishSection(data, biasedSort));
    if (data.sample_size && !biasedSort) {
        panel.appendChild(ratingBars(data.distribution || {}, data.sample_size));
        panel.appendChild(createElement("p", "review-caption",
            `Star mix of the ${data.sample_size} reviews shown below (a sample, not all reviews).`));
    }

    const sorter = createElement("div", "review-sorts");
    sorter.setAttribute("role", "group");
    sorter.setAttribute("aria-label", "Sort reviews");
    for (const [value, label] of REVIEW_SORTS) {
        const chip = createElement("button", "review-sort", label);
        chip.type = "button";
        chip.setAttribute("aria-pressed", String(value === data.sort));
        chip.addEventListener("click", () => onSort(value));
        sorter.appendChild(chip);
    }
    panel.appendChild(sorter);

    if (!data.reviews || !data.reviews.length) {
        panel.appendChild(createElement("p", "review-note", "No written reviews were returned for this restaurant."));
    } else {
        const list = createElement("div", "review-list");
        for (const review of data.reviews) list.appendChild(reviewItem(review));
        panel.appendChild(list);
    }

    const foot = createElement("p", "review-foot");
    foot.append("Matched to ");
    foot.appendChild(createElement("strong", "", data.matched_name || info.name));
    foot.append(" on Google Maps. ");
    if (data.place_link && /^https:\/\//i.test(data.place_link)) {
        const link = createElement("a", "source-link", "See all reviews on Google Maps");
        link.href = data.place_link;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        foot.appendChild(link);
    }
    if (Number.isFinite(data.credits_used) && Number.isFinite(data.credit_limit)) {
        foot.appendChild(createElement("span", "review-credits",
            ` API credits used this month: ${data.credits_used} of ${data.credit_limit}.`));
    }
    panel.appendChild(foot);
    return true;
}

async function loadReviews(panel, info, sort) {
    panel.replaceChildren(createElement("p", "review-note", "Loading customer reviews…"));
    const params = new URLSearchParams({ name: info.name, location: info.location, sort });
    if (info.lat && info.lng) {
        params.set("lat", info.lat);
        params.set("lng", info.lng);
    }
    let data;
    try {
        const response = await fetch(`/reviews?${params}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        data = await response.json();
    } catch (error) {
        data = { found: false, reason: "network" };
    }
    return renderReviewPanel(panel, info, data, (next) => loadReviews(panel, info, next));
}

const pageParams = new URLSearchParams(window.location.search);
const restaurantInfo = {
    name: (pageParams.get("name") || "").trim(),
    location: (pageParams.get("location") || "").trim(),
    lat: pageParams.get("lat"),
    lng: pageParams.get("lng"),
};
const reviewPanel = document.getElementById("review-panel");

if (!restaurantInfo.name || !restaurantInfo.location) {
    reviewPanel.replaceChildren(createElement("p", "review-note",
        "This page needs a restaurant name and location. Go back to the search and click “Customer reviews” on a restaurant."));
} else {
    loadReviews(reviewPanel, restaurantInfo, "most_relevant");
}


// When this page is displayed inside the search-page slide-over, Back to search
// closes the panel and reveals the existing results instead of navigating away.
const backToSearch = document.querySelector(".back-link");
backToSearch?.addEventListener("click", (event) => {
    if (window.parent !== window) {
        event.preventDefault();
        window.parent.postMessage("close-reviews-panel", window.location.origin);
    }
});

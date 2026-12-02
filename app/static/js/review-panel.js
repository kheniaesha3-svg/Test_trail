// 'Rank by customer reviews' and the customer-reviews panel.
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

async function rankByReviews() {
    const cards = [...resultsContainer.querySelectorAll(".restaurant-card")];
    const todo = cards.filter((card) => card.dataset.reviewChecked !== "1").slice(0, RANK_BATCH);
    if (!todo.length) {
        sortCardsByScore();
        reviewToolsStatus.textContent = "Every restaurant in this list has already been checked.";
        return;
    }

    rankButton.disabled = true;
    const queue = [...todo];
    const closedBefore = closedRemovedCount;
    let checked = 0;
    let failure = null;

    async function worker() {
        while (queue.length && !failure) {
            const data = await fetchScore(queue.shift(), currentLocation);
            checked += 1;
            if (data && !data.found && !TERMINAL_REASONS.includes(data.reason) && data.reason !== "busy") {
                failure = data.reason;
            }
            reviewToolsStatus.textContent = `Checking Google customer ratings… ${checked}/${todo.length}`;
        }
    }
    await Promise.all([worker(), worker()]);

    sortCardsByScore();
    const hidden = applyMinRating();
    const live = cards.filter((card) => card.isConnected);        // closed places were removed
    const closedNow = closedRemovedCount - closedBefore;
    const rated = live.filter((card) => card.dataset.rating).length;
    const remaining = live.filter((card) => card.dataset.reviewChecked !== "1").length;

    let message = failure
        ? `${REVIEW_REASON_TEXT[failure] || "The reviews lookup stopped."} `
        : "";
    if (closedNow) {
        message += `${closedNow} restaurant${closedNow === 1 ? " was" : "s were"} removed because Google Maps lists ` +
            `${closedNow === 1 ? "it" : "them"} as permanently closed. `;
    }
    message += `${rated} of ${live.length} restaurants have a Google customer rating so far. ` +
        "Best-reviewed first: the order also considers how many reviews back each rating, " +
        "so 4.5 from 2,000 diners ranks above 4.8 from 3.";
    if (hidden) message += ` ${hidden} below your minimum rating are hidden.`;
    reviewToolsStatus.textContent = message;

    rankButton.textContent = remaining ? `⭐ Check ${Math.min(RANK_BATCH, remaining)} more` : "⭐ Re-rank";
    rankButton.disabled = false;
}

rankButton.addEventListener("click", rankByReviews);
function buildReviewBox(card, location) {
    // Show reviews in a slide-over panel so the search results remain visible underneath.
    const box = createElement("div", "review-box");
    const link = createElement("a", "reviews-btn", "⭐ Customer reviews");
    link.href = `/restaurant?${reviewParams(card, location)}`;
    link.title = "Show this restaurant's customer reviews in a side panel";
    link.addEventListener("click", (event) => {
        event.preventDefault();
        openReviewsPanel(link.href);
    });
    box.appendChild(link);
    return box;
}

const reviewsModal = document.getElementById("reviews-modal");
const reviewsFrame = document.getElementById("reviews-frame");
const closeReviewsButton = document.getElementById("close-reviews");

function openReviewsPanel(url) {
    if (!reviewsModal || !reviewsFrame) return;
    reviewsFrame.src = url;
    reviewsModal.classList.add("is-open");
    reviewsModal.setAttribute("aria-hidden", "false");
    document.body.classList.add("reviews-modal-open");
    closeReviewsButton?.focus();
}

function closeReviewsPanel() {
    if (!reviewsModal || !reviewsFrame) return;
    reviewsModal.classList.remove("is-open");
    reviewsModal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("reviews-modal-open");
    reviewsFrame.src = "about:blank";
}

closeReviewsButton?.addEventListener("click", closeReviewsPanel);
reviewsModal?.addEventListener("click", (event) => {
    if (event.target === reviewsModal) closeReviewsPanel();
});
document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && reviewsModal?.classList.contains("is-open")) closeReviewsPanel();
});
window.addEventListener("message", (event) => {
    if (event.origin === window.location.origin && event.data === "close-reviews-panel") closeReviewsPanel();
});

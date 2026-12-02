// Compare 2-3 restaurants side by side.
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

// ---------------------------------------------------------------------------
// Compare restaurants (2-3 side by side). Uses the same /reviews data as the review
// page, which the server caches, so a restaurant you already opened costs no extra credits.
// ---------------------------------------------------------------------------
const MAX_COMPARE = 3;
const compareSelected = new Set();   // card elements

function updateCompareBar() {
    const count = compareSelected.size;
    compareBar.hidden = count === 0;
    compareCount.textContent = `Compare: ${count}/${MAX_COMPARE} selected`;
    compareOpenButton.disabled = count < 2;
    compareOpenButton.title = count < 2 ? "Select at least 2 restaurants" : "";
}

function clearCompare() {
    for (const card of compareSelected) {
        const box = card.querySelector(".compare-toggle input");
        if (box) box.checked = false;
        card.classList.remove("is-compared");
    }
    compareSelected.clear();
    updateCompareBar();
}

function buildCompareToggle(card) {
    const label = createElement("label", "compare-toggle");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.addEventListener("change", () => {
        if (box.checked) {
            if (compareSelected.size >= MAX_COMPARE) {
                box.checked = false;
                compareCount.textContent = `You can compare up to ${MAX_COMPARE} restaurants. Untick one first.`;
                compareBar.hidden = false;
                setTimeout(updateCompareBar, 2500);   // put the normal "x/3 selected" text back
                return;
            }
            compareSelected.add(card);
            card.classList.add("is-compared");
        } else {
            compareSelected.delete(card);
            card.classList.remove("is-compared");
        }
        updateCompareBar();
    });
    label.append(box, createElement("span", "", "Compare"));
    return label;
}

async function loadCompareData(card) {
    if (!reviewsConfigured) return { found: false, reason: "not_configured" };
    const params = new URLSearchParams({ name: card.dataset.name, location: currentLocation });
    if (card.dataset.lat && card.dataset.lng) {
        params.set("lat", card.dataset.lat);
        params.set("lng", card.dataset.lng);
    }
    try {
        const response = await fetch(`/reviews?${params}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return await response.json();
    } catch (error) {
        return { found: false, reason: "network" };
    }
}

function shortText(text, limit = 140) {
    const clean = String(text || "").replace(/\s+/g, " ").trim();
    return clean.length > limit ? clean.slice(0, limit - 1).trimEnd() + "…" : clean;
}

function compareColumn(card, data) {
    const found = Boolean(data && data.found);
    const distance = card.dataset.distance ? Number(card.dataset.distance) : null;
    const cardRating = card.dataset.rating ? Number(card.dataset.rating) : null;
    const rating = found && typeof data.rating === "number" ? data.rating : cardRating;
    const reasonText = !found ? (REVIEW_REASON_TEXT[data.reason] || "Customer reviews are not available.") : "";

    let opinion = "Not available";
    if (found && data.sample_size) {
        const dist = data.distribution || {};
        const positive = (Number(dist["5"]) || 0) + (Number(dist["4"]) || 0);
        opinion = `${positive} of ${data.sample_size} sampled reviews give 4★ or 5★.`;
        const firstText = (data.reviews || []).find((r) => r.text);
        if (firstText) opinion += ` “${shortText(firstText.text)}”`;
    }

    const best = found && data.dishes && data.dishes.best && data.dishes.best.length
        ? data.dishes.best.join(", ") : "Not enough review mentions";
    const skip = found && data.dishes && data.dishes.skip && data.dishes.skip.length
        ? data.dishes.skip.join(", ") : "None found";

    const occasionRows = card.dataset.occasionFit
        ? { "Occasion fit": card.dataset.occasionFit, "Why it fits": card.dataset.occasionWhy || "No special signals on the map" }
        : {};

    return {
        name: card.dataset.name,
        rating,
        distance,
        rows: {
            ...occasionRows,
            "Customer rating": rating !== null ? `${rating} ★` : (reasonText || "Not rated yet"),
            "Verdict": found ? (data.label || "—") + (data.few_reviews ? " (few reviews)" : "") : "—",
            "Number of reviews": found && Number.isFinite(data.review_count) ? data.review_count.toLocaleString() : "—",
            "Distance": distance !== null ? `~${distance.toFixed(1)} km away` : "Use my location to see distance",
            "Food type": card.querySelector(".diet-label")?.textContent || "Not listed",
            "Cuisine": card.querySelector(".cuisine")?.textContent || "—",
            "Best dishes": best,
            "Dishes to skip": skip,
            "What diners say": opinion,
        },
        note: reasonText,
    };
}

function renderCompareTable(columns) {
    const wrap = createElement("div", "compare-scroll");
    const table = createElement("table", "compare-table");

    const head = createElement("tr");
    head.appendChild(createElement("th", "compare-corner", ""));
    for (const col of columns) head.appendChild(createElement("th", "", col.name));
    const thead = createElement("thead");
    thead.appendChild(head);
    table.appendChild(thead);

    const bestRating = Math.max(...columns.map((c) => (c.rating === null ? -1 : c.rating)));
    const nearest = Math.min(...columns.map((c) => (c.distance === null ? Infinity : c.distance)));

    const tbody = createElement("tbody");
    const labels = [...new Set(columns.flatMap((col) => Object.keys(col.rows)))];
    for (const label of labels) {
        const tr = createElement("tr");
        tr.appendChild(createElement("th", "", label));
        for (const col of columns) {
            const cell = createElement("td", "", col.rows[label] ?? "—");
            if (label === "Customer rating" && bestRating > 0 && col.rating === bestRating && columns.length > 1) {
                cell.classList.add("best");
            }
            if (label === "Distance" && Number.isFinite(nearest) && col.distance === nearest && columns.length > 1) {
                cell.classList.add("best");
            }
            tr.appendChild(cell);
        }
        tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
}

async function openCompare() {
    const cards = [...compareSelected];
    if (cards.length < 2) return;

    compareBody.replaceChildren(createElement("p", "compare-loading", "Loading customer reviews for the selected restaurants…"));
    compareModal.classList.add("is-open");
    compareModal.setAttribute("aria-hidden", "false");
    document.body.classList.add("reviews-modal-open");
    compareCloseButton.focus();

    const results = await Promise.all(cards.map((card) => loadCompareData(card)));
    const columns = cards.map((card, i) => compareColumn(card, results[i]));

    const children = [renderCompareTable(columns)];
    const problems = [...new Set(columns.map((c) => c.note).filter(Boolean))];
    for (const text of problems) children.push(createElement("p", "compare-note", text));
    children.push(createElement("p", "compare-note",
        "Green cells mark the best rating and the nearest restaurant. Ratings and reviews are Google Maps data written by the public " +
        "(only a sample of reviews is read). Dishes come from those sampled reviews. A restaurant that was not opened before uses a few " +
        "review credits the first time it is compared; the result is then cached."));
    compareBody.replaceChildren(...children);
}

function closeCompare() {
    compareModal.classList.remove("is-open");
    compareModal.setAttribute("aria-hidden", "true");
    if (!reviewsModal?.classList.contains("is-open")) document.body.classList.remove("reviews-modal-open");
}

compareOpenButton.addEventListener("click", openCompare);
compareClearButton.addEventListener("click", clearCompare);
compareCloseButton.addEventListener("click", closeCompare);
compareModal.addEventListener("click", (event) => {
    if (event.target === compareModal) closeCompare();
});
document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && compareModal.classList.contains("is-open")) closeCompare();
});

// The side menu: shortcuts to every way of searching, plus one-click "quick finds".
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.
//
// The menu does not search by itself: it fills in the existing forms and filters and then uses the
// same search code as the buttons on the page, so cards, filters, reviews and compare all work the same.

(function setUpSideMenu() {
    const panel = document.getElementById("side-panel");
    if (!panel) return;

    const openButton = document.getElementById("side-open");
    const closeButton = document.getElementById("side-close");
    const backdrop = document.getElementById("side-backdrop");
    const whereText = document.getElementById("side-where-text");
    const changeWhere = document.getElementById("side-change-where");
    const noteBox = document.getElementById("side-note");
    const WIDE_SCREEN = window.matchMedia("(min-width: 1100px)");
    const STORAGE_KEY = "tastetrail-menu";

    // Staggered entrance: each item gets its position for the CSS animation delay.
    panel.querySelectorAll(".side-item, .side-chips").forEach((element, index) => element.style.setProperty("--i", index));

    // ---- open / close -------------------------------------------------------------
    function savedChoice() {
        try { return localStorage.getItem(STORAGE_KEY); } catch (error) { return null; }
    }

    function setMenu(open, remember = true) {
        document.body.classList.toggle("side-open", open);
        openButton.setAttribute("aria-expanded", String(open));
        backdrop.hidden = !(open && !WIDE_SCREEN.matches);
        if (remember && WIDE_SCREEN.matches) {
            try { localStorage.setItem(STORAGE_KEY, open ? "open" : "closed"); } catch (error) { /* private mode */ }
        }
    }

    // Wide screens start with the menu open (unless the visitor hid it); phones start closed.
    setMenu(WIDE_SCREEN.matches && savedChoice() !== "closed", false);
    requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.add("side-ready")));
    WIDE_SCREEN.addEventListener("change", () => setMenu(WIDE_SCREEN.matches && savedChoice() !== "closed", false));

    openButton.addEventListener("click", () => setMenu(!document.body.classList.contains("side-open")));
    closeButton.addEventListener("click", () => { setMenu(false); openButton.focus(); });
    backdrop.addEventListener("click", () => setMenu(false));
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && document.body.classList.contains("side-open") && !WIDE_SCREEN.matches) {
            setMenu(false);
            openButton.focus();
        }
    });

    function closeOnPhone() {
        if (!WIDE_SCREEN.matches) setMenu(false);
    }

    // ---- helpers ------------------------------------------------------------------
    function sideNote(text) {
        noteBox.textContent = text || "";
    }

    function markActive(item) {
        for (const other of panel.querySelectorAll("[aria-current]")) other.removeAttribute("aria-current");
        if (item) item.setAttribute("aria-current", "true");
    }

    function updateWhere() {
        whereText.textContent = [areaInput.value, cityInput.value].filter(Boolean).join(", ");
    }
    cityInput.addEventListener("change", updateWhere);
    areaInput.addEventListener("change", updateWhere);
    updateWhere();

    function goTo(element, focusElement) {
        element?.scrollIntoView({ behavior: "smooth", block: "center" });
        if (focusElement) setTimeout(() => focusElement.focus({ preventScroll: true }), 350);
    }

    // Start the normal search form: any cuisine unless a food is given, never a name search.
    function runMainSearch(food = "Any cuisine") {
        restaurantNameInput.value = "";
        foodInput.value = food;
        enteringOtherFood = false;
        foodInput.setCustomValidity("");
        scrollToResults();
        form.requestSubmit();
    }

    function setSortParam(value) {
        const params = new URLSearchParams(window.location.search);
        if (value) params.set("sort", value); else params.delete("sort");
        window.history.replaceState({}, "", `/?${params.toString()}`);
    }

    function showNearestFirst() {
        const sorted = sortCardsByDistance();
        if (sorted) {
            setSortParam("distance");
            statusMessage.textContent += " Sorted nearest first.";
        } else {
            statusMessage.textContent += " No distances are available for these results.";
        }
    }

    // ---- the menu items -----------------------------------------------------------
    const actions = {
        cuisine() {
            goTo(form, foodInput);
            sideNote("Choose a city, area and cuisine, then press Find restaurants.");
        },

        name() {
            goTo(form, restaurantNameInput);
            sideNote("Type part of the restaurant's name, then press Find restaurants.");
        },

        occasion() {
            goTo(document.querySelector(".occasion-panel"), occasionSelect);
            sideNote("Pick the occasion, then add the number of people and your budget.");
        },

        async nearest() {
            sideNote("Asking for your location…");
            const located = userCoordinates ? true : await requestLocation();
            if (!located) {
                sideNote("Nearest needs your location. Allow location access in the browser and try again.");
                return;
            }
            sideNote("Showing the closest restaurants in your chosen city, nearest first.");
            afterNextResults(showNearestFirst);
            runMainSearch();
        },

        toprated() {
            minRatingSelect.value = "4";
            sideNote("Finding restaurants, then checking Google ratings for the first 10 (uses review credits).");
            afterNextResults(async () => {
                if (reviewsConfigured) {
                    await rankByReviews();
                } else {
                    sortCardsByScore();
                    statusMessage.textContent += " Add an OpenWeb Ninja key in .env to rank by Google customer reviews.";
                }
            });
            runMainSearch();
        },

        veg() {
            dietFilter.value = "veg";
            sideNote("Showing places that are not known to be non-veg. Always confirm with the restaurant.");
            runMainSearch();
        },

        surprise() {
            const pick = () => {
                const cards = [...resultsContainer.querySelectorAll(".restaurant-card:not([hidden])")];
                const confirmed = cards.filter((card) => card.dataset.match !== "possible");
                const pool = confirmed.length ? confirmed : cards;
                if (!pool.length) {
                    sideNote("No restaurants to pick from yet. Try another city or area.");
                    return;
                }
                const card = pool[Math.floor(Math.random() * pool.length)];
                card.scrollIntoView({ behavior: "smooth", block: "center" });
                card.classList.add("is-surprise");
                setTimeout(() => card.classList.remove("is-surprise"), 4000);
                statusMessage.textContent = `How about ${card.dataset.name}? Press Surprise me again for another pick.`;
                sideNote(`Today's pick: ${card.dataset.name}.`);
            };
            if (hasResults()) {
                pick();
            } else {
                sideNote("Finding restaurants first…");
                afterNextResults(pick);
                runMainSearch();
            }
        },

        compare() {
            if (compareSelected.size >= 2) {
                compareOpenButton.click();
                return;
            }
            if (hasResults()) {
                scrollToResults();
                sideNote("Tick the Compare box on 2 or 3 restaurant cards, then choose Compare again.");
            } else {
                goTo(form, foodInput);
                sideNote("Search first, then tick Compare on 2 or 3 restaurant cards.");
            }
        },

        reset() {
            clearFiltersButton.click();
            setSortParam(null);
            sideNote("Filters reset. Every restaurant is showing again.");
        },
    };

    panel.addEventListener("click", (event) => {
        const chip = event.target.closest(".side-chip");
        if (chip) {
            markActive(chip);
            sideNote(`Searching for ${chip.textContent.trim()}…`);
            runMainSearch(chip.dataset.food);
            closeOnPhone();
            return;
        }

        const item = event.target.closest(".side-item");
        if (!item) return;
        const action = actions[item.dataset.action];
        if (!action) return;
        markActive(item);
        sideNote("");
        Promise.resolve(action()).catch((error) => console.error("Menu action failed:", error));
        closeOnPhone();
    });

    changeWhere.addEventListener("click", () => {
        goTo(form, cityInput);
        closeOnPhone();
    });

    // A reload of a "nearest first" search keeps its order.
    if (new URLSearchParams(window.location.search).get("sort") === "distance") {
        afterNextResults(showNearestFirst);
    }
})();

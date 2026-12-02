// Page elements, shared state and the city / area dropdowns.
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

const form = document.getElementById("search-form");
const cityInput = document.getElementById("city");
const areaInput = document.getElementById("area");
const foodInput = document.getElementById("food");
const restaurantNameInput = document.getElementById("restaurant-name");
const searchButton = document.getElementById("search-button");
const locationButton = document.getElementById("location-button");
const locationStatus = document.getElementById("location-status");
const resultsContainer = document.getElementById("results");
const statusMessage = document.getElementById("status");
const resultsTitle = document.getElementById("results-title");
const resultCount = document.getElementById("result-count");
const reviewTools = document.getElementById("review-tools");
const rankButton = document.getElementById("rank-button");
const minRatingSelect = document.getElementById("min-rating");
const reviewToolsStatus = document.getElementById("review-tools-status");
const filterTools = document.getElementById("filter-tools");
const distanceFilter = document.getElementById("distance-filter");
const dietFilter = document.getElementById("diet-filter");
const clearFiltersButton = document.getElementById("clear-filters");
const applyFiltersButton = document.getElementById("apply-filters");
const filterStatus = document.getElementById("filter-status");
const compareBar = document.getElementById("compare-bar");
const compareCount = document.getElementById("compare-count");
const compareOpenButton = document.getElementById("compare-open");
const compareClearButton = document.getElementById("compare-clear");
const compareModal = document.getElementById("compare-modal");
const compareBody = document.getElementById("compare-body");
const compareCloseButton = document.getElementById("compare-close");
const webPicks = document.getElementById("web-picks");
let userCoordinates = null;
let enteringOtherFood = false;
let reviewsEnabled = false;      // review buttons are drawn
let reviewsConfigured = false;   // true when the server has an OpenWeb Ninja key
let resultsHaveDistance = false; // the displayed results were searched with the visitor's location
let appliedFilters = { minRating: 0, distance: 0, diet: "all" };   // what is really filtering the list
let currentLocation = "";        // the location text of the latest search
let currentFood = "";            // the food the latest search asked for
// How to repeat the search that is on screen (a distance filter needs the search run again with the
// visitor's location). Each kind of search sets this when it starts.
let repeatSearch = () => form.requestSubmit();

foodInput.addEventListener("input", () => {
    if (foodInput.value.trim().toLowerCase() === "other") {
        enteringOtherFood = true;
        foodInput.value = "";
        foodInput.placeholder = "Type what you'd like to eat";
    } else if (foodInput.value.trim()) {
        enteringOtherFood = false;
        foodInput.placeholder = "Choose or type a cuisine";
    }

    foodInput.setCustomValidity(
        enteringOtherFood && !foodInput.value.trim()
            ? "Please enter what you would like to eat."
            : ""
    );
});

const areasByCity = {
    Ahmedabad: [
        "Bopal", "Maninagar", "Navrangpura", "Prahlad Nagar",
        "Satellite", "Thaltej", "Vastrapur",
    ],
    Anand: ["Anand town", "Vallabh Vidyanagar"],
    Bharuch: ["Bharuch town", "Ankleshwar", "Dahej"],
    Bhavnagar: ["Bhavnagar city", "Ghogha Circle", "Waghawadi Road"],
    Bhuj: ["Bhuj town", "Madhapar"],
    Gandhinagar: [
        "Infocity", "Kudasan", "Raysan", "Sector 1",
        "Sector 21", "Sargasan",
    ],
    Jamnagar: ["Jamnagar city", "Patel Colony", "Park Colony"],
    Junagadh: ["Junagadh city", "Zanzarda Road"],
    Mehsana: ["Mehsana town", "Modhera Road"],
    Morbi: ["Morbi town", "Ravapar Road"],
    Nadiad: ["Nadiad town", "College Road"],
    Porbandar: ["Porbandar city", "Chhaya"],
    Rajkot: [
        "Kalawad Road", "Mavdi", "Race Course", "University Road",
    ],
    Surat: [
        "Adajan", "Athwa", "City Light", "Piplod",
        "Vesu", "Varachha",
    ],
    Vadodara: [
        "Alkapuri", "Fatehgunj", "Gotri", "Manjalpur",
        "Sama", "Vasna-Bhayli",
    ],
    Vapi: ["Vapi town", "GIDC", "Chala"],
};

function updateAreaOptions() {
    const areas = areasByCity[cityInput.value] || [];
    areaInput.replaceChildren(new Option("Any area", ""));

    for (const area of areas) {
        areaInput.add(new Option(area, area));
    }
}

cityInput.addEventListener("change", updateAreaOptions);
updateAreaOptions();

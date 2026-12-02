// Repeats the previous search when the page is reloaded.
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

// Restore a previous search when the user returns from the customer-reviews page,
// refreshes the tab, or opens a bookmarked search URL.
(function restorePreviousSearch() {
    const saved = new URLSearchParams(window.location.search);

    const restoreSelect = (select, value) => {
        if (value !== null && [...select.options].some((o) => o.value === value)) select.value = value;
    };
    const restoreFiltersAndLocation = () => {
        restoreSelect(minRatingSelect, saved.get("minr"));
        restoreSelect(distanceFilter, saved.get("dist"));
        restoreSelect(dietFilter, saved.get("diet"));

        const latitude = Number(saved.get("lat"));
        const longitude = Number(saved.get("lng"));
        if (saved.has("lat") && saved.has("lng") &&
            Number.isFinite(latitude) && Number.isFinite(longitude) &&
            latitude >= -90 && latitude <= 90 &&
            longitude >= -180 && longitude <= 180) {
            userCoordinates = { latitude, longitude };
            locationButton.textContent = "Location enabled";
            locationStatus.textContent =
                "Previous location restored. Distances will be shown with your search.";
        }
    };

    // An occasion search: refill the occasion form and run it again.
    if (saved.get("occasion") && saved.get("occ_location")) {
        restoreSelect(occasionSelect, saved.get("occasion"));
        occasionLocationInput.value = saved.get("occ_location");
        occasionLocationEdited = true;
        occasionFoodInput.value = saved.get("occ_food") || "";
        occasionBudgetInput.value = saved.get("occ_budget") || "";
        occasionPeopleInput.value = saved.get("occ_people") || "";
        restoreFiltersAndLocation();
        occasionForm.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
        return;
    }

    const savedCity = saved.get("city");
    const savedFood = saved.get("food");
    if (!savedCity || !savedFood) return;

    if ([...cityInput.options].some((option) => option.value === savedCity)) {
        cityInput.value = savedCity;
        updateAreaOptions();
    }
    const savedArea = saved.get("area") || "";
    if ([...areaInput.options].some((option) => option.value === savedArea)) {
        areaInput.value = savedArea;
    }
    foodInput.value = savedFood;
    if (restaurantNameInput) restaurantNameInput.value = saved.get("name") || "";
    restoreFiltersAndLocation();

    // Let the existing submit handler perform the normal search and render flow.
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
})();

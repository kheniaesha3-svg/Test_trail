// The 'Use my location' button.
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

// Asks the browser for the visitor's location. Resolves true when it worked.
function requestLocation() {
    return new Promise((resolve) => {
        if (!navigator.geolocation) {
            locationStatus.textContent =
                "Location is not supported by this browser. You can still search by city or area.";
            resolve(false);
            return;
        }

        locationButton.disabled = true;
        locationStatus.textContent = "Requesting your location...";

        navigator.geolocation.getCurrentPosition(
            (position) => {
                userCoordinates = {
                    latitude: position.coords.latitude,
                    longitude: position.coords.longitude,
                };
                locationStatus.textContent =
                    "Location enabled. Distances will be shown with your search.";
                locationButton.textContent = "Location enabled";
                locationButton.disabled = false;
                resolve(true);
            },
            (error) => {
                const messages = {
                    1: "Location permission was denied. You can still search without distances.",
                    2: "Your location could not be determined. Try again or search without distances.",
                    3: "Location request timed out. Try again or search without distances.",
                };
                locationStatus.textContent =
                    messages[error.code] ||
                    "Could not get your location. You can still search without distances.";
                locationButton.disabled = false;
                resolve(false);
            },
            { enableHighAccuracy: false, maximumAge: 60000, timeout: 10000 }
        );
    });
}

locationButton.addEventListener("click", async () => {
    const ok = await requestLocation();
    // Results are already on screen without distances: search again so they appear.
    if (ok && hasResults() && !resultsHaveDistance) repeatSearch();
});

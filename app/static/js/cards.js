// Draws one restaurant card.
// Part of the search page. The files in app/static/js/ are plain scripts that share one
// global scope and load in the order listed in templates/index.html.

function renderRestaurant(restaurant, searchedLocation) {
    const card = createElement("article", "restaurant-card");

    const restaurantName = restaurant["Restaurant Name"] || "Name not found";
    card.dataset.name = restaurantName;
    const addressValue = restaurant["Restaurant Address"];
    const mapQuery = [restaurantName, searchedLocation]
        .filter(Boolean)
        .join(", ");
    const heading = createElement("h3");
    const mapLink = createElement("a", "restaurant-name-link", restaurantName);

    mapLink.href =
        `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(mapQuery)}`;
    mapLink.target = "_blank";
    mapLink.rel = "noopener noreferrer";
    mapLink.setAttribute("aria-label", `See ${restaurantName} and its Google rating on Google Maps`);
    heading.appendChild(mapLink);

    const ratingValue = restaurant["Restaurant Rating"];
    const formattedRating = formatRating(ratingValue);
    const rating = createElement(
        "span",
        "rating",
        formattedRating ? `${formattedRating} ★` : "Rating: see Google Maps"
    );
    const titleRow = createElement("div", "card-heading");
    titleRow.append(heading, rating);
    card.appendChild(titleRow);

    card.appendChild(createElement("div", "diet-badge"));
    applyDiet(card, restaurant["Food Type"], restaurant["Food Type Source"], restaurant["Food Type Confidence"]);

    const cuisine = createElement(
        "p",
        "cuisine",
        restaurant["Type of Cuisine"] || "Cuisine unavailable"
    );
    card.appendChild(cuisine);

    card.dataset.match = restaurant["Match"] === "possible" ? "possible" : "match";
    if (card.dataset.match === "possible") {
        card.appendChild(createElement(
            "p", "possible-note",
            `Cuisine not listed on the map, so it may serve "${currentFood}". Please check with the restaurant.`
        ));
    }

    if (restaurant["Occasion Fit"]) {
        card.dataset.occasionFit = restaurant["Occasion Fit"];
        card.dataset.occasionWhy = (Array.isArray(restaurant["Occasion Reasons"]) ? restaurant["Occasion Reasons"] : []).join(" • ");
        card.appendChild(buildOccasionBlock(restaurant));
    }

    const address = createElement("p", "card-detail");
    address.append(
        createElement("span", "detail-icon", "📍"),
        createElement("span", "", addressValue || "Address unavailable")
    );
    card.appendChild(address);

    const distance = restaurant["Distance km"];
    if (Number.isFinite(distance)) card.dataset.distance = String(distance);
    const distanceLabel = Number.isFinite(distance)
        ? `~${distance.toFixed(1)} km away`
        : userCoordinates
            ? "Distance unavailable"
            : "Use my location to see distance";
    const distanceDetail = createElement("p", "card-detail distance-detail");
    distanceDetail.append(
        createElement("span", "detail-icon", "📏"),
        createElement("span", "", distanceLabel)
    );
    card.appendChild(distanceDetail);

    if (restaurant["Opening Hours"]) {
        const hours = createElement("p", "card-detail");
        hours.append(
            createElement("span", "detail-icon", "🕒"),
            createElement("span", "", restaurant["Opening Hours"])
        );
        card.appendChild(hours);
    }

    if (restaurant["Phone"]) {
        const phone = createElement("p", "card-detail");
        phone.append(
            createElement("span", "detail-icon", "📞"),
            createElement("span", "", restaurant["Phone"])
        );
        card.appendChild(phone);
    }

    // Source link, if supplied by the API
    const sourceUrl = restaurant["Source URL"];

    if (
        typeof sourceUrl === "string" &&
        /^https?:\/\//i.test(sourceUrl)
    ) {
        const sourceLink = createElement(
            "a",
            "source-link",
            /openstreetmap\.org/i.test(sourceUrl)
                ? "View on OpenStreetMap"
                : "Website / source"
        );

        sourceLink.href = sourceUrl;
        sourceLink.target = "_blank";
        sourceLink.rel = "noopener noreferrer";

        card.appendChild(sourceLink);
    }

    // Coordinates let the server match the right branch on Google Maps.
    const lat = restaurant["Latitude"], lng = restaurant["Longitude"];
    if (lat !== null && lat !== undefined && lng !== null && lng !== undefined &&
        Number.isFinite(Number(lat)) && Number.isFinite(Number(lng))) {
        card.dataset.lat = String(lat);
        card.dataset.lng = String(lng);
    }
    if (reviewsEnabled) {
        card.appendChild(buildReviewBox(card, searchedLocation));
    }
    card.appendChild(buildCompareToggle(card));

    return card;
}

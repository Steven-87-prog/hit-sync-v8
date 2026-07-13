document.addEventListener("DOMContentLoaded", () => {
  const typeSelect = document.getElementById("availability-type");
  const weekdayField = document.getElementById("weekday-field");
  const dateField = document.getElementById("date-field");

  function updateAvailabilityFields() {
    if (!typeSelect) return;
    const isDaily = typeSelect.value === "daily";
    weekdayField?.classList.toggle("hidden", isDaily);
    dateField?.classList.toggle("hidden", !isDaily);
  }

  typeSelect?.addEventListener("change", updateAvailabilityFields);
  updateAvailabilityFields();

  const menuButton = document.getElementById("mobile-menu-button");
  const navigation = document.getElementById("main-navigation");
  const menuIcon = menuButton?.querySelector(".menu-icon");

  if (menuButton && navigation) {
    menuButton.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      const isOpen = navigation.classList.toggle("mobile-open");
      menuButton.setAttribute("aria-expanded", isOpen ? "true" : "false");
      if (menuIcon) menuIcon.textContent = isOpen ? "✕" : "☰";
    });
  }

  // Preserve an unfinished practice request before leaving for Court Finder.
  const suggestCourtButton = document.getElementById("suggest-court-button");
  suggestCourtButton?.addEventListener("click", () => {
    const baseUrl = suggestCourtButton.dataset.courtsUrl;
    if (!baseUrl) return;

    const params = new URLSearchParams({
      date: document.getElementById("proposed-date")?.value || "",
      start: document.getElementById("start-time")?.value || "",
      end: document.getElementById("end-time")?.value || "",
      note: document.getElementById("practice-note")?.value || "",
    });

    window.location.href = `${baseUrl}&${params.toString()}`;
  });

  // Court Finder
  const findCourtsButton = document.getElementById("find-courts-button");
  const courtStatus = document.getElementById("court-status");
  const courtResults = document.getElementById("court-results");
  const courtRadius = document.getElementById("court-radius");
  const courtLimit = document.getElementById("court-limit");

  function setCourtStatus(message, isError = false) {
    if (!courtStatus) return;
    courtStatus.textContent = message;
    courtStatus.classList.toggle("error-text", isError);
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function distanceMiles(lat1, lon1, lat2, lon2) {
    const earthRadiusMiles = 3958.8;
    const toRadians = (degrees) => degrees * Math.PI / 180;
    const dLat = toRadians(lat2 - lat1);
    const dLon = toRadians(lon2 - lon1);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRadians(lat1)) *
      Math.cos(toRadians(lat2)) *
      Math.sin(dLon / 2) ** 2;
    return earthRadiusMiles * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function distanceMeters(lat1, lon1, lat2, lon2) {
    return distanceMiles(lat1, lon1, lat2, lon2) * 1609.344;
  }

  function firstMeaningfulValue(tags, keys) {
    for (const key of keys) {
      const value = tags?.[key];
      if (value && String(value).trim()) return String(value).trim();
    }
    return "";
  }

  function elementCoordinates(element) {
    return {
      lat: element.lat ?? element.center?.lat,
      lon: element.lon ?? element.center?.lon,
    };
  }

  function directCourtName(tags) {
    return firstMeaningfulValue(tags, [
      "name",
      "name:en",
      "official_name",
      "short_name",
      "operator",
      "club",
      "brand",
    ]);
  }

  function facilityName(tags) {
    return firstMeaningfulValue(tags, [
      "name",
      "name:en",
      "official_name",
      "short_name",
      "operator",
      "club",
      "brand",
    ]);
  }

  function readableCourtName(baseName) {
    if (!baseName) return "";

    const normalized = baseName.toLowerCase();
    if (
      normalized.includes("tennis") ||
      normalized.includes("racquet") ||
      normalized.includes("racket")
    ) {
      return baseName;
    }

    return `${baseName} Tennis Courts`;
  }

  function courtAddress(tags, matchedFacilityTags = {}) {
    const combined = {...matchedFacilityTags, ...tags};

    const street = [
      combined["addr:housenumber"],
      combined["addr:street"],
    ].filter(Boolean).join(" ");

    return [
      street,
      combined["addr:place"],
      combined["addr:suburb"],
      combined["addr:city"],
      combined["addr:state"],
      combined["addr:postcode"],
    ].filter(Boolean).join(", ") || "Open the map for the exact location";
  }

  function findNearestNamedFacility(court, facilities) {
    const courtCoords = elementCoordinates(court);
    if (courtCoords.lat == null || courtCoords.lon == null) return null;

    let best = null;

    for (const facility of facilities) {
      const name = facilityName(facility.tags);
      const coords = elementCoordinates(facility);
      if (!name || coords.lat == null || coords.lon == null) continue;

      const meters = distanceMeters(
        courtCoords.lat,
        courtCoords.lon,
        coords.lat,
        coords.lon
      );

      // Keep the match strict enough that the named place is very likely
      // to be the park, school, club, or recreation facility containing
      // the verified tennis court.
      if (meters <= 350 && (!best || meters < best.distanceMeters)) {
        best = {
          facility,
          distanceMeters: meters,
        };
      }
    }

    return best;
  }

  function buildVerifiedCourtRecords(courts, facilities) {
    const records = [];

    for (const court of courts) {
      const coords = elementCoordinates(court);
      if (coords.lat == null || coords.lon == null) continue;

      const ownName = directCourtName(court.tags);
      const nearby = ownName ? null : findNearestNamedFacility(court, facilities);

      const baseName = ownName || facilityName(nearby?.facility?.tags);
      if (!baseName) continue;

      records.push({
        court,
        matchedFacility: nearby?.facility || null,
        displayName: readableCourtName(baseName),
        lat: coords.lat,
        lon: coords.lon,
        address: courtAddress(
          court.tags,
          nearby?.facility?.tags || {}
        ),
      });
    }

    // Merge multiple individual courts that belong to the same named place.
    const unique = new Map();

    for (const record of records) {
      const key = `${record.displayName.toLowerCase()}-${record.lat.toFixed(3)}-${record.lon.toFixed(3)}`;
      if (!unique.has(key)) unique.set(key, record);
    }

    return [...unique.values()];
  }

  function buildReturnUrl(returnUserId, courtNameValue) {
    const currentParams = new URLSearchParams(window.location.search);
    const params = new URLSearchParams({
      court: courtNameValue,
      date: currentParams.get("date") || "",
      start: currentParams.get("start") || "",
      end: currentParams.get("end") || "",
      note: currentParams.get("note") || "",
    });
    return `/practice/request/${returnUserId}?${params.toString()}`;
  }

  function renderCourts(records, userLat, userLon) {
    if (!courtResults) return;
    courtResults.innerHTML = "";

    if (!records.length) {
      courtResults.innerHTML =
        '<section class="panel"><h3>No verified named courts found</h3><p class="muted">Try a larger radius. Hit Sync only shows a result when a real tennis court is present and a reliable nearby facility name can be assigned.</p></section>';
      return;
    }

    const returnUserId = window.HIT_SYNC_COURT_RETURN_USER;

    records.forEach((record) => {
      const distance = distanceMiles(
        userLat,
        userLon,
        record.lat,
        record.lon
      );
      const encodedMapQuery = encodeURIComponent(
        `${record.lat},${record.lon}`
      );

      let selectAction = "";
      if (returnUserId) {
        selectAction = `
          <a class="button small"
             href="${buildReturnUrl(returnUserId, record.displayName)}">
            Use this court
          </a>`;
      }

      courtResults.insertAdjacentHTML(
        "beforeend",
        `<article class="player-card court-card">
          <div class="court-icon">🎾</div>
          <h3>${escapeHtml(record.displayName)}</h3>
          <p>${escapeHtml(record.address)}</p>
          <p><strong>${distance.toFixed(1)} miles away</strong></p>
          <div class="card-actions">
            ${selectAction}
            <a class="button small outline"
               target="_blank"
               rel="noopener noreferrer"
               href="https://www.google.com/maps/search/?api=1&query=${encodedMapQuery}">
              Open exact location
            </a>
          </div>
        </article>`
      );
    });
  }

  async function fetchNearbyCourtData(latitude, longitude) {
    const radius = Number(courtRadius?.value || 8047);
    const limit = Number(courtLimit?.value || 12);

    const query = `
      [out:json][timeout:30];

      (
        node["leisure"="pitch"]["sport"="tennis"](around:${radius},${latitude},${longitude});
        way["leisure"="pitch"]["sport"="tennis"](around:${radius},${latitude},${longitude});
        relation["leisure"="pitch"]["sport"="tennis"](around:${radius},${latitude},${longitude});

        node["leisure"="sports_centre"]["sport"~"tennis"](around:${radius},${latitude},${longitude});
        way["leisure"="sports_centre"]["sport"~"tennis"](around:${radius},${latitude},${longitude});
        relation["leisure"="sports_centre"]["sport"~"tennis"](around:${radius},${latitude},${longitude});
      )->.courts;

      (
        node["leisure"="park"]["name"](around:${radius},${latitude},${longitude});
        way["leisure"="park"]["name"](around:${radius},${latitude},${longitude});
        relation["leisure"="park"]["name"](around:${radius},${latitude},${longitude});

        node["amenity"="school"]["name"](around:${radius},${latitude},${longitude});
        way["amenity"="school"]["name"](around:${radius},${latitude},${longitude});
        relation["amenity"="school"]["name"](around:${radius},${latitude},${longitude});

        node["leisure"="sports_centre"]["name"](around:${radius},${latitude},${longitude});
        way["leisure"="sports_centre"]["name"](around:${radius},${latitude},${longitude});
        relation["leisure"="sports_centre"]["name"](around:${radius},${latitude},${longitude});

        node["leisure"="recreation_ground"]["name"](around:${radius},${latitude},${longitude});
        way["leisure"="recreation_ground"]["name"](around:${radius},${latitude},${longitude});
        relation["leisure"="recreation_ground"]["name"](around:${radius},${latitude},${longitude});

        node["club"="sport"]["name"](around:${radius},${latitude},${longitude});
        way["club"="sport"]["name"](around:${radius},${latitude},${longitude});
        relation["club"="sport"]["name"](around:${radius},${latitude},${longitude});

        node["sport"~"tennis"]["name"](around:${radius},${latitude},${longitude});
        way["sport"~"tennis"]["name"](around:${radius},${latitude},${longitude});
        relation["sport"~"tennis"]["name"](around:${radius},${latitude},${longitude});
      )->.facilities;

      (.courts; .facilities;);
      out center tags;
    `;

    const response = await fetch(
      "https://overpass-api.de/api/interpreter",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        },
        body: `data=${encodeURIComponent(query)}`,
      }
    );

    if (!response.ok) {
      throw new Error(`Court service returned ${response.status}`);
    }

    const data = await response.json();
    const all = data.elements || [];

    const courts = all.filter((element) => {
      const tags = element.tags || {};
      return (
        tags.sport === "tennis" &&
        (
          tags.leisure === "pitch" ||
          tags.leisure === "sports_centre"
        )
      );
    });

    const facilities = all.filter((element) => {
      const tags = element.tags || {};
      return Boolean(
        facilityName(tags) &&
        (
          tags.leisure === "park" ||
          tags.amenity === "school" ||
          tags.leisure === "sports_centre" ||
          tags.leisure === "recreation_ground" ||
          tags.club === "sport" ||
          String(tags.sport || "").includes("tennis")
        )
      );
    });

    return buildVerifiedCourtRecords(courts, facilities)
      .sort((a, b) => {
        return (
          distanceMiles(latitude, longitude, a.lat, a.lon) -
          distanceMiles(latitude, longitude, b.lat, b.lon)
        );
      })
      .slice(0, limit);
  }

  findCourtsButton?.addEventListener("click", () => {
    if (!navigator.geolocation) {
      setCourtStatus(
        "This browser does not support location services.",
        true
      );
      return;
    }

    findCourtsButton.disabled = true;
    setCourtStatus("Requesting location permission…");

    navigator.geolocation.getCurrentPosition(
      async (position) => {
        const {latitude, longitude} = position.coords;
        setCourtStatus(
          "Finding verified tennis courts and matching them to nearby named parks, schools, clubs, and recreation facilities…"
        );

        try {
          const records = await fetchNearbyCourtData(
            latitude,
            longitude
          );

          renderCourts(records, latitude, longitude);

          setCourtStatus(
            records.length
              ? `Found ${records.length} verified named tennis locations.`
              : "No verified named tennis locations were found in this radius."
          );
        } catch (error) {
          console.error(error);
          setCourtStatus(
            "The court-search service could not respond. Try again shortly.",
            true
          );
        } finally {
          findCourtsButton.disabled = false;
        }
      },
      (error) => {
        const messages = {
          1: "Location permission was denied. Enable location access in your browser settings.",
          2: "Your location could not be determined.",
          3: "The location request timed out.",
        };

        setCourtStatus(
          messages[error.code] || "Location could not be accessed.",
          true
        );
        findCourtsButton.disabled = false;
      },
      {
        enableHighAccuracy: false,
        timeout: 12000,
        maximumAge: 300000,
      }
    );
  });

});

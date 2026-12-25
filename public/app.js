import { renderLiveRouteMap } from "./map.js";

/* ---------------- State ---------------- */
const state = {
  tab: "find",
  user: null,
  adminEmail: "dvaraprasad@eyelinestudios.com",
  adminRequests: [],
  stats: {},
  today: "",
  rides: [],
  highlightedRideId: null,
  search: {
    pickup: "",
    pickupLat: null,
    pickupLng: null,
    drop: "",
    dropLat: null,
    dropLng: null,
    date: "",
    women_only: false,
    vehicle_type: "",
  },
  trips: {
    subtab: "bookings",
    offered_rides: [],
    my_bookings: [],
    penalties: [],
    loaded: false,
  },
  offerDraft: {
    start_location_text: "",
    start_lat: null,
    start_lng: null,
    dest_location_text: "",
    dest_lat: null,
    dest_lng: null,
    ride_date: "",
    departure_time: "08:45",
    recurring_days: ["Mon", "Tue", "Wed", "Thu", "Fri"],
    vehicle_type: "car",
    vehicle_model: "",
    vehicle_number: "",
    total_seats: 3,
    price_per_seat: 40,
    max_wait_mins: 3,
    penalty_inr: 30,
    women_only: false,
    instant_book: false,
    ac_available: true,
    notes: "",
    estimate: null,
  },
  regOtpPending: null, // { corp_email, company_name }
  gmailPrefill: "",
};

/* ---------------- Helpers ---------------- */
function esc(v) {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function api(url, options = {}) {
  const opts = {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  };
  if (opts.body && typeof opts.body !== "string") {
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || "Something went wrong");
    err.status = res.status;
    err.code = data.code || "ERROR";
    throw err;
  }
  return data;
}

function toast(msg, type = "info") {
  const root = document.getElementById("toastRoot");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  root.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.25s ease";
    setTimeout(() => el.remove(), 260);
  }, 3800);
}

function formatTime12(hhmm) {
  if (!hhmm) return "";
  const [hStr, mStr] = hhmm.split(":");
  let h = parseInt(hStr, 10);
  const ampm = h >= 12 ? "PM" : "AM";
  h = h % 12 || 12;
  return `${h}:${mStr} ${ampm}`;
}

function formatDateFriendly(isoDate) {
  if (!isoDate) return "";
  if (isoDate === state.today) return "Today";
  const dt = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(dt.getTime())) return isoDate;
  return dt.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
}

function toIsoDate(dt) {
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, "0");
  const d = String(dt.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function addDaysIso(isoDate, days) {
  const base = isoDate ? new Date(`${isoDate}T00:00:00`) : new Date();
  base.setDate(base.getDate() + days);
  return toIsoDate(base);
}

/* Interactive Visual Calendar Date Picker (zero manual typing!) */
function attachCalendarPicker(wrapEl, { value, allowClear = false, placeholder = "Select date on calendar", onChange }) {
  if (!wrapEl) return;
  const todayIso = state.today || toIsoDate(new Date());
  const tomorrowIso = addDaysIso(todayIso, 1);
  let selectedIso = value || "";
  const initDate = selectedIso ? new Date(`${selectedIso}T00:00:00`) : new Date(`${todayIso}T00:00:00`);
  let viewYear = initDate.getFullYear();
  let viewMonth = initDate.getMonth();
  let isOpen = false;

  const renderPicker = () => {
    const labelText = selectedIso
      ? `📅 ${formatDateFriendly(selectedIso)} (${selectedIso})`
      : `<span class="cal-placeholder">📅 ${esc(placeholder)}</span>`;

    const monthName = new Date(viewYear, viewMonth, 1).toLocaleDateString("en-IN", {
      month: "long",
      year: "numeric",
    });
    const firstDow = new Date(viewYear, viewMonth, 1).getDay();
    const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();

    let dayCells = "";
    for (let i = 0; i < firstDow; i++) {
      dayCells += `<span></span>`;
    }
    for (let d = 1; d <= daysInMonth; d++) {
      const iso = `${viewYear}-${String(viewMonth + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
      const isPast = iso < todayIso;
      const isToday = iso === todayIso;
      const isSelected = iso === selectedIso;
      dayCells += `<button type="button" class="cal-day ${isToday ? "today" : ""} ${isSelected ? "selected" : ""}" data-cal-iso="${iso}" ${isPast ? "disabled" : ""}>${d}</button>`;
    }

    wrapEl.innerHTML = `
      <button type="button" class="cal-trigger ${isOpen ? "open" : ""}" data-cal-toggle>
        <span>${labelText}</span>
        <span style="font-size:0.75rem;color:var(--text-light);">${isOpen ? "▲" : "▼"}</span>
      </button>
      ${
        isOpen
          ? `
        <div class="cal-popover" data-cal-popover>
          <div class="cal-quick-row">
            <button type="button" class="cal-quick-btn" data-cal-iso="${todayIso}">Today</button>
            <button type="button" class="cal-quick-btn" data-cal-iso="${tomorrowIso}">Tomorrow</button>
            ${allowClear ? `<button type="button" class="cal-quick-btn" data-cal-clear>Any Date</button>` : ""}
          </div>
          <div class="cal-nav">
            <button type="button" class="cal-nav-btn" data-cal-prev aria-label="Previous Month">‹</button>
            <span class="cal-month-label">${esc(monthName)}</span>
            <button type="button" class="cal-nav-btn" data-cal-next aria-label="Next Month">›</button>
          </div>
          <div class="cal-weekdays">
            <span>Su</span><span>Mo</span><span>Tu</span><span>We</span><span>Th</span><span>Fr</span><span>Sa</span>
          </div>
          <div class="cal-days">${dayCells}</div>
        </div>`
          : ""
      }
    `;

    wrapEl.querySelector("[data-cal-toggle]").addEventListener("click", (e) => {
      e.stopPropagation();
      isOpen = !isOpen;
      renderPicker();
    });

    if (isOpen) {
      const pop = wrapEl.querySelector("[data-cal-popover]");
      pop.addEventListener("click", (e) => e.stopPropagation());

      wrapEl.querySelector("[data-cal-prev]").addEventListener("click", () => {
        viewMonth -= 1;
        if (viewMonth < 0) {
          viewMonth = 11;
          viewYear -= 1;
        }
        renderPicker();
      });

      wrapEl.querySelector("[data-cal-next]").addEventListener("click", () => {
        viewMonth += 1;
        if (viewMonth > 11) {
          viewMonth = 0;
          viewYear += 1;
        }
        renderPicker();
      });

      wrapEl.querySelectorAll("[data-cal-iso]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectedIso = btn.getAttribute("data-cal-iso");
          isOpen = false;
          renderPicker();
          if (onChange) onChange(selectedIso);
        });
      });

      const clr = wrapEl.querySelector("[data-cal-clear]");
      if (clr) {
        clr.addEventListener("click", () => {
          selectedIso = "";
          isOpen = false;
          renderPicker();
          if (onChange) onChange("");
        });
      }
    }
  };

  // Close popover on outside click (self-cleans when view re-renders)
  const onDocClick = (e) => {
    if (!document.body.contains(wrapEl)) {
      document.removeEventListener("click", onDocClick);
      return;
    }
    if (isOpen && !wrapEl.contains(e.target)) {
      isOpen = false;
      renderPicker();
    }
  };
  document.addEventListener("click", onDocClick);

  renderPicker();
}

function shieldBadgeHtml(user) {
  if (!user) return "";
  const label = user.corp_company ? `Verified · ${user.corp_company}` : "Company Verified";
  return `<span class="badge badge-verified" title="Official Company Email OTP Verified">✓ ${esc(label)}</span>`;
}

/* Free Live Location Autocomplete helper */
function attachPlaceAutocomplete(inputEl, dropdownEl, onSelect, onLiveType) {
  let timer = null;
  inputEl.addEventListener("input", () => {
    const val = inputEl.value;
    if (onLiveType) onLiveType(val);
    clearTimeout(timer);
    if (val.trim().length < 2) {
      dropdownEl.innerHTML = "";
      dropdownEl.classList.add("hidden");
      return;
    }
    timer = setTimeout(async () => {
      try {
        const res = await api(`/api/places/search?q=${encodeURIComponent(val.trim())}`);
        const places = res.places || [];
        if (!places.length) {
          dropdownEl.innerHTML = "";
          dropdownEl.classList.add("hidden");
          return;
        }
        dropdownEl.innerHTML = places
          .map(
            (p, idx) =>
              `<button type="button" class="autocomplete-item" data-ac-idx="${idx}"><span>📍</span><span>${esc(p.label)}</span></button>`
          )
          .join("");
        dropdownEl.classList.remove("hidden");
        dropdownEl.querySelectorAll("[data-ac-idx]").forEach((btn) => {
          btn.addEventListener("mousedown", (e) => {
            e.preventDefault();
            const chosen = places[Number(btn.getAttribute("data-ac-idx"))];
            inputEl.value = chosen.label;
            dropdownEl.innerHTML = "";
            dropdownEl.classList.add("hidden");
            if (onSelect) onSelect(chosen);
          });
        });
      } catch (_) {}
    }, 180);
  });

  inputEl.addEventListener("blur", () => {
    setTimeout(() => {
      dropdownEl.classList.add("hidden");
    }, 150);
  });
}

function detectBrowserGps(onSuccess, onFallback) {
  if (!navigator.geolocation) {
    toast("Browser GPS is unavailable — please type your current location.", "info");
    if (onFallback) onFallback();
    return;
  }
  navigator.geolocation.getCurrentPosition(
    async (pos) => {
      const lat = Number(pos.coords.latitude.toFixed(5));
      const lng = Number(pos.coords.longitude.toFixed(5));
      try {
        const rev = await api(`/api/places/reverse?lat=${lat}&lng=${lng}`);
        onSuccess({ label: rev.label, lat, lng });
      } catch (_) {
        onSuccess({ label: `Current GPS (${lat}, ${lng})`, lat, lng });
      }
    },
    () => {
      toast("Location permission denied — type your current location manually.", "info");
      if (onFallback) onFallback();
    },
    { timeout: 8000 }
  );
}

/* ---------------- Topbar & Navigation ---------------- */
function syncNavUI() {
  document.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-tab") === state.tab);
  });

  const pendingCount = (state.trips.offered_rides || []).reduce(
    (sum, r) => sum + (r.bookings || []).filter((b) => b.status === "pending").length,
    0
  );
  const dBadge = document.getElementById("desktopTripsBadge");
  const mBadge = document.getElementById("mobileTripsBadge");
  if (pendingCount > 0) {
    dBadge.textContent = String(pendingCount);
    dBadge.classList.remove("hidden");
    mBadge.textContent = String(pendingCount);
    mBadge.classList.remove("hidden");
  } else {
    dBadge.classList.add("hidden");
    mBadge.classList.add("hidden");
  }

  const area = document.getElementById("topbarUserArea");
  if (state.user) {
    area.innerHTML = `
      <button class="user-chip" id="topbarProfileChip">
        <span class="avatar" style="background:${esc(state.user.avatar_color)}">${esc(state.user.initials)}</span>
        <span>${esc(state.user.full_name.split(" ")[0])}</span>
        <span class="badge badge-verified" style="padding:2px 6px;font-size:0.68rem;">✓</span>
      </button>
    `;
    document.getElementById("topbarProfileChip").addEventListener("click", () => switchTab("profile"));
  } else {
    area.innerHTML = `<button class="btn btn-primary btn-sm" id="topbarSignInBtn">User Login</button>`;
    document.getElementById("topbarSignInBtn").addEventListener("click", () => openAuthModal("login"));
  }
}

async function switchTab(tab) {
  state.tab = tab;
  syncNavUI();
  if (tab === "find") {
    await loadRides();
  } else if (tab === "offer") {
    prefillOfferFromUser();
    await refreshOfferEstimate();
    renderMain();
  } else if (tab === "trips" || tab === "profile") {
    if (state.user) await loadMyTrips();
    renderMain();
  } else {
    renderMain();
  }
  window.scrollTo({ top: 0, behavior: "smooth" });
}

/* ---------------- Data Fetching ---------------- */
async function bootstrap() {
  const data = await api("/api/bootstrap");
  state.user = data.user;
  state.stats = data.stats;
  state.today = data.today;
  if (data.admin_email) state.adminEmail = data.admin_email;
  if (!state.offerDraft.ride_date) state.offerDraft.ride_date = data.today;
  prefillOfferFromUser();
  syncNavUI();
  await loadRides();
  if (state.user) {
    loadMyTrips().catch(() => {});
  }
}

function prefillOfferFromUser() {
  if (!state.user) return;
  if (!state.offerDraft.vehicle_model && state.user.vehicle_model) {
    state.offerDraft.vehicle_model = state.user.vehicle_model;
  }
  if (!state.offerDraft.vehicle_number && state.user.vehicle_number) {
    state.offerDraft.vehicle_number = state.user.vehicle_number;
  }
}

async function loadRides() {
  const p = new URLSearchParams();
  if (state.search.pickup) p.set("pickup", state.search.pickup);
  if (state.search.drop) p.set("drop", state.search.drop);
  if (state.search.pickupLat != null) p.set("lat", String(state.search.pickupLat));
  if (state.search.pickupLng != null) p.set("lng", String(state.search.pickupLng));
  if (state.search.date) p.set("date", state.search.date);
  if (state.search.women_only) p.set("women_only", "1");
  if (state.search.vehicle_type) p.set("vehicle_type", state.search.vehicle_type);
  const data = await api(`/api/rides?${p.toString()}`);
  state.rides = data.rides || [];
  if (state.tab === "find") renderMain();
}

async function loadMyTrips() {
  if (!state.user) {
    state.trips = { subtab: "bookings", offered_rides: [], my_bookings: [], penalties: [], loaded: false };
    syncNavUI();
    return;
  }
  const [tripsData, penData, meData] = await Promise.all([
    api("/api/my-trips"),
    api("/api/penalties"),
    api("/api/auth/me"),
  ]);
  state.trips.offered_rides = tripsData.offered_rides || [];
  state.trips.my_bookings = tripsData.my_bookings || [];
  state.trips.penalties = penData.penalties || [];
  state.trips.loaded = true;
  if (meData.user) state.user = meData.user;
  if (state.user?.is_admin) {
    try {
      const adm = await api("/api/admin/gmail-requests");
      state.adminRequests = adm.requests || [];
    } catch (_) {}
  } else {
    state.adminRequests = [];
  }
  syncNavUI();
}

async function refreshOfferEstimate() {
  try {
    const d = state.offerDraft;
    const p = new URLSearchParams({ vehicle_type: d.vehicle_type || "car" });
    if (d.start_lat != null && d.start_lng != null) {
      p.set("start_lat", String(d.start_lat));
      p.set("start_lng", String(d.start_lng));
    }
    if (d.dest_lat != null && d.dest_lng != null) {
      p.set("dest_lat", String(d.dest_lat));
      p.set("dest_lng", String(d.dest_lng));
    }
    const est = await api(`/api/estimate?${p.toString()}`);
    state.offerDraft.estimate = est;
    if (d.price_per_seat > est.max_price) d.price_per_seat = est.suggested_price;
  } catch (_) {}
}

/* ---------------- Render Router ---------------- */
function renderMain() {
  const root = document.getElementById("mainContent");
  if (state.tab === "find") renderFindView(root);
  else if (state.tab === "offer") renderOfferView(root);
  else if (state.tab === "trips") renderTripsView(root);
  else if (state.tab === "verify") renderVerifyView(root);
  else if (state.tab === "profile") renderProfileView(root);
}

/* ---------------- 1. FIND RIDES VIEW ---------------- */
function renderFindView(root) {
  const highlighted = state.rides.find((r) => r.id === state.highlightedRideId);
  const mapStart = highlighted
    ? { label: highlighted.start_location_text, lat: highlighted.start_lat, lng: highlighted.start_lng }
    : state.search.pickup
    ? { label: state.search.pickup, lat: state.search.pickupLat, lng: state.search.pickupLng }
    : null;
  const mapDrop = highlighted
    ? { label: highlighted.dest_location_text, lat: highlighted.dest_lat, lng: highlighted.dest_lng }
    : state.search.drop
    ? { label: state.search.drop, lat: state.search.dropLat, lng: state.search.dropLng }
    : null;

  root.innerHTML = `
    <section class="card-hero">
      <form class="search-panel" id="rideSearchForm">
        <div class="form-grid-2" style="grid-column:1 / -1;">
          <div class="field autocomplete-wrap">
            <label for="searchPickup">Current Location</label>
            <div class="input-with-btn">
              <input id="searchPickup" class="input" autocomplete="off" placeholder="Use GPS or enter location" value="${esc(state.search.pickup)}" />
              <button type="button" class="btn btn-secondary btn-sm" id="findGpsBtn" title="Use Current GPS">🎯 GPS</button>
            </div>
            <div id="searchPickupAc" class="autocomplete-list hidden"></div>
          </div>

          <div class="field autocomplete-wrap">
            <label for="searchDrop">Dropping Location</label>
            <input id="searchDrop" class="input" autocomplete="off" placeholder="Enter dropping location" value="${esc(state.search.drop)}" />
            <div id="searchDropAc" class="autocomplete-list hidden"></div>
          </div>
        </div>

        <div id="liveFindDropPreview" class="live-drop-pill ${state.search.drop ? "" : "hidden"}" style="grid-column:1 / -1;">
          <span>🏁 <strong id="liveFindDropText">${esc(state.search.drop)}</strong></span>
        </div>

        <div class="search-meta-row">
          <div class="field">
            <label>Travel Date</label>
            <div id="searchDateCal" class="cal-field-wrap"></div>
          </div>
          <div class="field">
            <label for="searchVtype">Vehicle</label>
            <select id="searchVtype" class="select">
              <option value="" ${!state.search.vehicle_type ? "selected" : ""}>Car &amp; Bike</option>
              <option value="car" ${state.search.vehicle_type === "car" ? "selected" : ""}>Car Pool</option>
              <option value="bike" ${state.search.vehicle_type === "bike" ? "selected" : ""}>Bike Pool</option>
            </select>
          </div>
        </div>

        <button type="submit" class="btn btn-primary">Find Matching Rides</button>
      </form>
    </section>

    ${
      state.user && state.user.unpaid_penalty_inr > 0
        ? `
      <div class="alert alert-danger" style="margin-top:14px;">
        <div>
          <strong>⚠️ Unpaid Penalty Due: ₹${esc(state.user.unpaid_penalty_inr)}</strong> — You have an unsettled late-cancel / no-show penalty after a driver reached pickup. Settle it to book rides again.
        </div>
        <button class="btn btn-primary btn-sm" id="bannerPayPenaltyBtn">Pay Penalty</button>
      </div>`
        : ""
    }

    <div class="chip-row" style="margin-top:14px;">
      <span class="badge badge-verified">🛡️ 100% Official Company Email Verified</span>
      <button class="chip ${state.search.women_only ? "active-rose" : ""}" id="filterWomenBtn">👩 Women-Only Rides</button>
      ${
        state.search.pickup || state.search.drop || state.search.date || state.search.women_only || state.search.vehicle_type
          ? `<button class="chip" id="resetFiltersBtn">✕ Clear Search</button>`
          : ""
      }
    </div>

    <!-- Stats Strip -->
    <section class="stats-strip">
      <div class="stat-tile"><span class="stat-val">${esc(state.stats.active_rides ?? 0)}</span><span class="stat-lbl">Active Rides</span></div>
      <div class="stat-tile"><span class="stat-val">${esc(state.stats.verified_commuters ?? 0)}</span><span class="stat-lbl">Verified Company Users</span></div>
      <div class="stat-tile"><span class="stat-val">${esc(state.stats.corporate_companies ?? 0)}</span><span class="stat-lbl">Companies Joined</span></div>
      <div class="stat-tile"><span class="stat-val">0%</span><span class="stat-lbl">Founder Commission</span></div>
    </section>

    <!-- Results + Live Route Map -->
    <div class="split-grid">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
          <h2 style="margin:0;font-size:1.05rem;">Available Rides (${state.rides.length})</h2>
          <button class="btn btn-secondary btn-sm" id="quickOfferCta">+ Offer a Ride</button>
        </div>
        <div class="rides-list" id="ridesList">
          ${
            state.rides.length === 0
              ? `
            <div class="empty-state">
              <div style="font-size:1.9rem;margin-bottom:8px;">🚗</div>
              <strong>No active rides posted yet for this route</strong>
              <p style="font-size:0.86rem;margin:6px 0 14px;">All hardcoded sample data has been removed. Sign in with your official company email (OTP verified), register your vehicle, and post the first real ride!</p>
              <button class="btn btn-primary btn-sm" id="emptyOfferBtn">Offer the First Ride</button>
            </div>`
              : state.rides.map((r) => renderRideCardHtml(r)).join("")
          }
        </div>
      </div>

      <aside class="sticky-col">
        <div class="map-card">
          <div class="map-header">
            <div>
              <h3 class="map-title">Live Route Visibility</h3>
              <span class="map-sub">Shows Current Location → Dropping Location</span>
            </div>
          </div>
          <div id="findHydMap"></div>
        </div>
      </aside>
    </div>
  `;

  // Wire live autocomplete for Current Location & Dropping Location
  const pickupInput = document.getElementById("searchPickup");
  const dropInput = document.getElementById("searchDrop");
  const updateFindMapLive = () => {
    const livePill = document.getElementById("liveFindDropPreview");
    const liveTxt = document.getElementById("liveFindDropText");
    if (state.search.drop.trim()) {
      livePill.classList.remove("hidden");
      liveTxt.textContent = state.search.drop;
    } else {
      livePill.classList.add("hidden");
    }
    renderLiveRouteMap(document.getElementById("findHydMap"), {
      start: state.search.pickup ? { label: state.search.pickup, lat: state.search.pickupLat, lng: state.search.pickupLng } : null,
      drop: state.search.drop ? { label: state.search.drop, lat: state.search.dropLat, lng: state.search.dropLng } : null,
      rides: state.rides,
    });
  };

  attachPlaceAutocomplete(
    pickupInput,
    document.getElementById("searchPickupAc"),
    (place) => {
      state.search.pickup = place.label;
      state.search.pickupLat = place.lat;
      state.search.pickupLng = place.lng;
      updateFindMapLive();
    },
    (val) => {
      state.search.pickup = val;
      updateFindMapLive();
    }
  );

  attachPlaceAutocomplete(
    dropInput,
    document.getElementById("searchDropAc"),
    (place) => {
      state.search.drop = place.label;
      state.search.dropLat = place.lat;
      state.search.dropLng = place.lng;
      updateFindMapLive();
    },
    (val) => {
      state.search.drop = val;
      updateFindMapLive();
    }
  );

  document.getElementById("findGpsBtn").addEventListener("click", () => {
    detectBrowserGps((loc) => {
      state.search.pickup = loc.label;
      state.search.pickupLat = loc.lat;
      state.search.pickupLng = loc.lng;
      pickupInput.value = loc.label;
      toast("Current GPS location captured!", "success");
      updateFindMapLive();
    });
  });

  attachCalendarPicker(document.getElementById("searchDateCal"), {
    value: state.search.date,
    allowClear: true,
    placeholder: "Any Date (Tap Calendar)",
    onChange: (iso) => {
      state.search.date = iso;
    },
  });

  document.getElementById("rideSearchForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    state.search.pickup = pickupInput.value.trim();
    state.search.drop = dropInput.value.trim();
    state.search.vehicle_type = document.getElementById("searchVtype").value;
    state.highlightedRideId = null;
    await loadRides();
    openSearchResultsModal();
  });

  document.getElementById("filterWomenBtn").addEventListener("click", async () => {
    state.search.women_only = !state.search.women_only;
    await loadRides();
  });

  const resetBtn = document.getElementById("resetFiltersBtn");
  if (resetBtn) {
    resetBtn.addEventListener("click", async () => {
      state.search = { pickup: "", pickupLat: null, pickupLng: null, drop: "", dropLat: null, dropLng: null, date: "", women_only: false, vehicle_type: "" };
      await loadRides();
    });
  }

  const payPenBtn = document.getElementById("bannerPayPenaltyBtn");
  if (payPenBtn) payPenBtn.addEventListener("click", () => switchTab("profile"));

  document.getElementById("quickOfferCta").addEventListener("click", () => switchTab("offer"));
  const emptyOffer = document.getElementById("emptyOfferBtn");
  if (emptyOffer) emptyOffer.addEventListener("click", () => switchTab("offer"));

  root.querySelectorAll("[data-ride-id]").forEach((card) => {
    const rid = Number(card.getAttribute("data-ride-id"));
    card.addEventListener("mouseenter", () => {
      const r = state.rides.find((x) => x.id === rid);
      if (r) {
        renderLiveRouteMap(document.getElementById("findHydMap"), {
          start: { label: r.start_location_text, lat: r.start_lat, lng: r.start_lng },
          drop: { label: r.dest_location_text, lat: r.dest_lat, lng: r.dest_lng },
          rides: state.rides,
        });
      }
    });
    card.addEventListener("click", () => openRideDetailModal(rid));
  });

  renderLiveRouteMap(document.getElementById("findHydMap"), {
    start: mapStart,
    drop: mapDrop,
    rides: state.rides,
  });
}

function renderRideCardHtml(r) {
  const isMine = state.user && state.user.id === r.driver_id;
  return `
    <article class="ride-card" data-ride-id="${r.id}">
      <div class="ride-top">
        <div>
          <div class="ride-time-block">
            <span class="ride-time">${esc(formatTime12(r.departure_time))}</span>
            <span class="ride-date-tag">${esc(formatDateFriendly(r.ride_date))}</span>
            ${r.vehicle_type === "bike" ? `<span class="badge badge-info">🏍️ Bike Pool</span>` : `<span class="badge badge-teal">🚗 Car Pool</span>`}
          </div>
          <div style="font-size:0.78rem;color:var(--text-light);margin-top:3px;">
            ${esc(r.distance_km)} km · ~${esc(r.est_minutes)} min · Max wait ${esc(r.max_wait_mins)} min · Late/No-show penalty ₹${esc(r.penalty_inr)}
          </div>
        </div>
        <div class="ride-price-block">
          <span class="ride-price">${Number(r.price_per_seat) === 0 ? "FREE" : `₹${esc(r.price_per_seat)}`}</span>
          <span class="ride-price-sub">${Number(r.price_per_seat) === 0 ? "helping hand" : "0% commission"}</span>
        </div>
      </div>

      <div class="route-visual">
        <div class="route-stop"><span class="route-dot start"></span><span>📍 Start: ${esc(r.start_location_text)}</span></div>
        <div class="route-stop"><span class="route-dot end"></span><span>🏁 Drop: ${esc(r.dest_location_text)}</span></div>
      </div>

      <div class="chip-row" style="margin-bottom:10px;">
        ${r.driver_arrived ? `<span class="badge badge-danger">📍 Driver Near Pickup · ₹${esc(r.penalty_inr)} Penalty Active</span>` : ""}
        ${r.instant_book ? `<span class="badge badge-teal">⚡ Instant Confirm</span>` : `<span class="badge badge-unverified">Approval Needed</span>`}
        ${r.women_only ? `<span class="badge badge-rose">👩 Women Only</span>` : ""}
        ${r.my_booking ? `<span class="badge badge-gold">Your Seat: ${esc(r.my_booking.status.toUpperCase())}</span>` : ""}
        ${isMine ? `<span class="badge badge-gold">Your Ride</span>` : ""}
      </div>

      <div class="driver-row">
        <div class="driver-info">
          <span class="avatar" style="background:${esc(r.driver.avatar_color)}">${esc(r.driver.initials)}</span>
          <div>
            <div class="driver-name">
              <span>${esc(r.driver.full_name)}</span>
              ${shieldBadgeHtml(r.driver)}
            </div>
            <div class="driver-sub">
              ★ ${esc(r.driver.rating_avg)} (${esc(r.driver.rating_count)}) · ${esc(r.vehicle_model)} · ${esc(r.vehicle_number)}
            </div>
          </div>
        </div>
        <span class="seats-pill">${esc(r.available_seats)}/${esc(r.total_seats)} seats</span>
      </div>
    </article>
  `;
}

/* ---------------- 2. OFFER RIDE VIEW ---------------- */
function renderOfferView(root) {
  const d = state.offerDraft;
  const est = d.estimate || { distance_km: 10, est_minutes: 28, suggested_price: 50, min_price: 0, max_price: 250 };
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const needsVehicleReg = state.user && !state.user.vehicle_verified;

  root.innerHTML = `
    <div style="margin-bottom:14px;">
      <h1 style="margin:0 0 4px;font-size:1.35rem;">Offer a Ride (Current Location → Dropping Location)</h1>
      <p style="margin:0;color:var(--text-muted);font-size:0.9rem;">Set your current starting point &amp; dropping location. Riders come to you — zero detours, 0% commission, protected by a no-show penalty once you arrive near pickup.</p>
    </div>

    ${
      !state.user
        ? `
      <div class="alert alert-warn" style="margin-bottom:14px;">
        <div><strong>Sign in to offer a ride</strong> with your company email or admin-approved Gmail.</div>
        <button class="btn btn-primary btn-sm" id="offerSignInBtn">User Login</button>
      </div>`
        : needsVehicleReg
        ? `
      <div class="card" style="margin-bottom:16px;border-color:#fcd34d;background:linear-gradient(180deg,#fffbeb 0%,#ffffff 100%);">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;margin-bottom:10px;">
          <div>
            <h2 style="margin:0 0 4px;font-size:1.08rem;">🚗 Mandatory Step: Register Your Vehicle First</h2>
            <p style="margin:0;font-size:0.86rem;color:var(--text-muted);">Anyone offering a ride must register their vehicle number plate &amp; Driving License once.</p>
          </div>
          <span class="badge badge-gold">Mandatory</span>
        </div>
        <form id="inlineVehicleRegForm" class="form-grid">
          <div class="form-grid-2">
            <div class="field">
              <label for="inlineVtype">Vehicle Type</label>
              <select id="inlineVtype" class="select">
                <option value="car">🚗 Car</option>
                <option value="bike">🏍️ Bike / Scooter</option>
              </select>
            </div>
            <div class="field">
              <label for="inlineVcolor">Color</label>
              <input id="inlineVcolor" class="input" placeholder="e.g., White / Silver" required />
            </div>
          </div>
          <div class="field">
            <label for="inlineVmodel">Vehicle Make &amp; Model</label>
            <input id="inlineVmodel" class="input" placeholder="e.g., Hyundai Creta / Maruti Swift / Honda Activa" required />
          </div>
          <div class="form-grid-2">
            <div class="field">
              <label for="inlinePlate">Telangana Plate No.</label>
              <input id="inlinePlate" class="input" placeholder="e.g., TG 07 AB 1234" required />
            </div>
            <div class="field">
              <label for="inlineDl">Driving License Last 4 Digits</label>
              <input id="inlineDl" class="input" maxlength="4" placeholder="e.g., 4821" required />
            </div>
          </div>
          <button type="submit" class="btn btn-primary">Register Vehicle &amp; Unlock Offer Ride</button>
        </form>
      </div>`
        : `
      <div class="alert alert-success" style="margin-bottom:14px;">
        <div><strong>✓ Registered Vehicle Ready:</strong> ${esc(state.user.vehicle_model)} (${esc(state.user.vehicle_number)}) · Verified at ${esc(state.user.corp_company)}</div>
      </div>`
    }

    <div class="split-grid" style="${needsVehicleReg ? "opacity:0.55;pointer-events:none;" : ""}">
      <form class="card form-grid" id="offerRideForm">
        <div class="form-grid">
          <div class="field autocomplete-wrap">
            <label for="offerStartLoc">Current / Starting Location</label>
            <div class="input-with-btn">
              <input id="offerStartLoc" class="input" autocomplete="off" placeholder="Use GPS or enter starting location" value="${esc(d.start_location_text)}" required />
              <button type="button" class="btn btn-secondary btn-sm" id="offerGpsBtn">🎯 GPS</button>
            </div>
            <div id="offerStartAc" class="autocomplete-list hidden"></div>
          </div>

          <div class="field autocomplete-wrap">
            <label for="offerDestLoc">Dropping Location</label>
            <input id="offerDestLoc" class="input" autocomplete="off" placeholder="Enter dropping location" value="${esc(d.dest_location_text)}" required />
            <div id="offerDestAc" class="autocomplete-list hidden"></div>
          </div>

          <div id="liveOfferDropPill" class="live-drop-pill ${d.dest_location_text ? "" : "hidden"}">
            <span>🏁 <strong id="liveOfferDropText">${esc(d.dest_location_text)}</strong></span>
          </div>
        </div>

        <div class="form-grid-2">
          <div class="field">
            <label>Commute Date (Tap Calendar)</label>
            <div id="offerDateCal" class="cal-field-wrap"></div>
          </div>
          <div class="field">
            <label for="offerTime">Departure Time</label>
            <input type="time" id="offerTime" class="input" value="${esc(d.departure_time)}" required />
          </div>
        </div>

        <div class="chip-row" style="margin-top:-4px;">
          ${["08:00", "08:30", "09:00", "09:30", "18:00", "18:30", "19:00"]
            .map(
              (t) =>
                `<button type="button" class="chip ${d.departure_time === t ? "active" : ""}" data-quick-time="${t}">${formatTime12(t)}</button>`
            )
            .join("")}
        </div>

        <div class="form-grid-2">
          <div class="field">
            <label for="offerMaxWait">Max Wait at Start Point</label>
            <select id="offerMaxWait" class="select">
              <option value="2" ${Number(d.max_wait_mins) === 2 ? "selected" : ""}>2 mins (Sharp start)</option>
              <option value="3" ${Number(d.max_wait_mins) === 3 ? "selected" : ""}>3 mins (Recommended)</option>
              <option value="5" ${Number(d.max_wait_mins) === 5 ? "selected" : ""}>5 mins max</option>
            </select>
          </div>
          <div class="field">
            <label for="offerPenalty">Near-Pickup No-Show / Late-Cancel Penalty</label>
            <select id="offerPenalty" class="select">
              <option value="25" ${Number(d.penalty_inr) === 25 ? "selected" : ""}>₹25 Penalty</option>
              <option value="30" ${Number(d.penalty_inr) === 30 ? "selected" : ""}>₹30 Penalty (Recommended)</option>
              <option value="50" ${Number(d.penalty_inr) === 50 ? "selected" : ""}>₹50 Penalty</option>
            </select>
          </div>
        </div>

        <div class="field">
          <label>Recurring Days (Optional)</label>
          <div class="chip-row">
            ${days.map((day) => `<button type="button" class="chip ${d.recurring_days.includes(day) ? "active" : ""}" data-day="${day}">${day}</button>`).join("")}
          </div>
        </div>

        <div class="form-grid-2">
          <div class="field">
            <label for="offerVtype">Vehicle Type</label>
            <select id="offerVtype" class="select">
              <option value="car" ${d.vehicle_type === "car" ? "selected" : ""}>🚗 Car Pool</option>
              <option value="bike" ${d.vehicle_type === "bike" ? "selected" : ""}>🏍️ Bike Pool</option>
            </select>
          </div>
          <div class="field">
            <label for="offerSeats">Available Seats</label>
            <select id="offerSeats" class="select">
              ${
                d.vehicle_type === "bike"
                  ? `<option value="1" selected>1 Pillion Seat</option>`
                  : [1, 2, 3, 4].map((n) => `<option value="${n}" ${Number(d.total_seats) === n ? "selected" : ""}>${n} Seat${n > 1 ? "s" : ""}</option>`).join("")
              }
            </select>
          </div>
        </div>

        <div class="estimate-box">
          <div><strong id="estDistVal">${esc(est.distance_km)} km</strong><span>Est. Distance</span></div>
          <div><strong id="estTimeVal">~${esc(est.est_minutes)} min</strong><span>Est. Time</span></div>
          <div><strong>0% Fee</strong><span>Founder Cut</span></div>
        </div>

        <div class="field">
          <label for="offerPrice">Reasonable Cost-Share per Seat: <strong id="priceReadout">${Number(d.price_per_seat) === 0 ? "₹0 (Free Helping Hand)" : `₹${esc(d.price_per_seat)}`}</strong> (Suggested ₹${esc(est.suggested_price)})</label>
          <input type="range" id="offerPrice" min="0" max="${est.max_price}" step="5" value="${d.price_per_seat}" />
        </div>

        <div class="form-grid">
          <div class="toggle-row">
            <label for="optInstantBook">⚡ Instant Confirm<small>Auto-confirm company-verified riders</small></label>
            <input type="checkbox" id="optInstantBook" ${d.instant_book ? "checked" : ""} />
          </div>
          <div class="toggle-row">
            <label for="optWomenOnly">👩 Women-Only Ride<small>Restrict bookings to women commuters</small></label>
            <input type="checkbox" id="optWomenOnly" ${d.women_only ? "checked" : ""} />
          </div>
        </div>

        <div class="field">
          <label for="offerNotes">Notes (Optional)</label>
          <textarea id="offerNotes" class="textarea" placeholder="e.g., Parked near main road entrance. Please arrive 5 mins early.">${esc(d.notes)}</textarea>
        </div>

        <button type="submit" class="btn btn-primary btn-block">Publish Ride (₹0 Commission)</button>
      </form>

      <aside class="sticky-col">
        <div class="map-card">
          <div class="map-header">
            <div>
              <h3 class="map-title">Live Start → Drop Preview</h3>
              <span class="map-sub">Updates instantly as you type dropping location</span>
            </div>
          </div>
          <div id="offerHydMap"></div>
        </div>
      </aside>
    </div>
  `;

  const offerSignIn = document.getElementById("offerSignInBtn");
  if (offerSignIn) offerSignIn.addEventListener("click", () => openAuthModal("register"));

  const inlineVehForm = document.getElementById("inlineVehicleRegForm");
  if (inlineVehForm) {
    inlineVehForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/verify/vehicle", {
          method: "POST",
          body: {
            vehicle_type: document.getElementById("inlineVtype").value,
            vehicle_color: document.getElementById("inlineVcolor").value.trim(),
            vehicle_model: document.getElementById("inlineVmodel").value.trim(),
            vehicle_number: document.getElementById("inlinePlate").value.trim(),
            dl_last4: document.getElementById("inlineDl").value.trim(),
          },
        });
        state.user = res.user;
        d.vehicle_type = res.user.vehicle_type || "car";
        d.vehicle_model = res.user.vehicle_model || "";
        d.vehicle_number = res.user.vehicle_number || "";
        syncNavUI();
        toast("Vehicle registered! You can now offer rides.", "success");
        renderMain();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  const startInput = document.getElementById("offerStartLoc");
  const destInput = document.getElementById("offerDestLoc");

  const updateOfferMapAndEstimate = async (reEstimate = false) => {
    const pill = document.getElementById("liveOfferDropPill");
    const pillTxt = document.getElementById("liveOfferDropText");
    if (d.dest_location_text.trim()) {
      pill.classList.remove("hidden");
      pillTxt.textContent = d.dest_location_text;
    } else {
      pill.classList.add("hidden");
    }
    renderLiveRouteMap(document.getElementById("offerHydMap"), {
      start: d.start_location_text ? { label: d.start_location_text, lat: d.start_lat, lng: d.start_lng } : null,
      drop: d.dest_location_text ? { label: d.dest_location_text, lat: d.dest_lat, lng: d.dest_lng } : null,
      rides: [],
    });
    if (reEstimate) {
      await refreshOfferEstimate();
      if (d.estimate) {
        document.getElementById("estDistVal").textContent = `${d.estimate.distance_km} km`;
        document.getElementById("estTimeVal").textContent = `~${d.estimate.est_minutes} min`;
      }
    }
  };

  attachPlaceAutocomplete(
    startInput,
    document.getElementById("offerStartAc"),
    (place) => {
      d.start_location_text = place.label;
      d.start_lat = place.lat;
      d.start_lng = place.lng;
      updateOfferMapAndEstimate(true);
    },
    (val) => {
      d.start_location_text = val;
      updateOfferMapAndEstimate(false);
    }
  );

  attachPlaceAutocomplete(
    destInput,
    document.getElementById("offerDestAc"),
    (place) => {
      d.dest_location_text = place.label;
      d.dest_lat = place.lat;
      d.dest_lng = place.lng;
      updateOfferMapAndEstimate(true);
    },
    (val) => {
      d.dest_location_text = val;
      updateOfferMapAndEstimate(false);
    }
  );

  document.getElementById("offerGpsBtn").addEventListener("click", () => {
    detectBrowserGps((loc) => {
      d.start_location_text = loc.label;
      d.start_lat = loc.lat;
      d.start_lng = loc.lng;
      startInput.value = loc.label;
      toast("Current GPS location set as your starting point!", "success");
      updateOfferMapAndEstimate(true);
    });
  });

  document.getElementById("offerVtype").addEventListener("change", async (e) => {
    d.vehicle_type = e.target.value;
    if (d.vehicle_type === "bike") d.total_seats = 1;
    await refreshOfferEstimate();
    renderMain();
  });

  document.getElementById("offerPrice").addEventListener("input", (e) => {
    d.price_per_seat = Number(e.target.value);
    document.getElementById("priceReadout").textContent =
      d.price_per_seat === 0 ? "₹0 (Free Helping Hand)" : `₹${d.price_per_seat}`;
  });

  root.querySelectorAll("[data-day]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const day = btn.getAttribute("data-day");
      if (d.recurring_days.includes(day)) d.recurring_days = d.recurring_days.filter((x) => x !== day);
      else d.recurring_days.push(day);
      renderMain();
    });
  });

  attachCalendarPicker(document.getElementById("offerDateCal"), {
    value: d.ride_date || state.today,
    allowClear: false,
    placeholder: "Pick commute date",
    onChange: (iso) => {
      d.ride_date = iso;
    },
  });

  root.querySelectorAll("[data-quick-time]").forEach((btn) => {
    btn.addEventListener("click", () => {
      d.departure_time = btn.getAttribute("data-quick-time");
      document.getElementById("offerTime").value = d.departure_time;
      root.querySelectorAll("[data-quick-time]").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  document.getElementById("offerRideForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.user) {
      openAuthModal("register");
      return;
    }
    d.start_location_text = startInput.value.trim();
    d.dest_location_text = destInput.value.trim();
    if (!d.ride_date) d.ride_date = state.today;
    d.departure_time = document.getElementById("offerTime").value;
    d.max_wait_mins = Number(document.getElementById("offerMaxWait").value);
    d.penalty_inr = Number(document.getElementById("offerPenalty").value);
    d.total_seats = Number(document.getElementById("offerSeats").value);
    d.instant_book = document.getElementById("optInstantBook").checked;
    d.women_only = document.getElementById("optWomenOnly").checked;
    d.notes = document.getElementById("offerNotes").value.trim();

    try {
      await api("/api/rides", {
        method: "POST",
        body: {
          start_location_text: d.start_location_text,
          start_lat: d.start_lat,
          start_lng: d.start_lng,
          dest_location_text: d.dest_location_text,
          dest_lat: d.dest_lat,
          dest_lng: d.dest_lng,
          ride_date: d.ride_date,
          departure_time: d.departure_time,
          recurring_days: d.recurring_days,
          vehicle_type: d.vehicle_type,
          vehicle_model: state.user.vehicle_model,
          vehicle_number: state.user.vehicle_number,
          total_seats: d.total_seats,
          price_per_seat: d.price_per_seat,
          max_wait_mins: d.max_wait_mins,
          penalty_inr: d.penalty_inr,
          women_only: d.women_only,
          instant_book: d.instant_book,
          ac_available: d.vehicle_type === "car",
          notes: d.notes,
        },
      });
      toast("Your ride is live! Mark 'Near Pickup' when you arrive to protect against no-shows.", "success");
      await loadMyTrips();
      state.trips.subtab = "offered";
      await switchTab("trips");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  renderLiveRouteMap(document.getElementById("offerHydMap"), {
    start: d.start_location_text ? { label: d.start_location_text, lat: d.start_lat, lng: d.start_lng } : null,
    drop: d.dest_location_text ? { label: d.dest_location_text, lat: d.dest_lat, lng: d.dest_lng } : null,
    rides: [],
  });
}

/* ---------------- 3. MY TRIPS VIEW (WITH DRIVER NEAR-PICKUP & NO-SHOW PENALTY) ---------------- */
function renderTripsView(root) {
  if (!state.user) {
    root.innerHTML = `
      <div class="empty-state">
        <div style="font-size:2rem;margin-bottom:8px;">🚘</div>
        <h3>Sign in to manage your commutes</h3>
        <p style="margin:6px 0 16px;">Manage booked seats, mark arrival near pickup, and coordinate in commuter chat.</p>
        <button class="btn btn-primary" id="tripsLoginBtn">User Login</button>
      </div>
    `;
    document.getElementById("tripsLoginBtn").addEventListener("click", () => openAuthModal("register"));
    return;
  }

  const sub = state.trips.subtab;
  const bookings = state.trips.my_bookings || [];
  const offered = state.trips.offered_rides || [];
  const pendingReqCount = offered.reduce(
    (s, r) => s + (r.bookings || []).filter((b) => b.status === "pending").length,
    0
  );

  root.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px;">
      <h1 style="margin:0;font-size:1.35rem;">My Commutes</h1>
      <div class="segmented" style="margin:0;">
        <button class="${sub === "bookings" ? "active" : ""}" id="subBookingsBtn">Booked Rides (${bookings.length})</button>
        <button class="${sub === "offered" ? "active" : ""}" id="subOfferedBtn">Offered Rides (${offered.length})${pendingReqCount ? ` · ${pendingReqCount} new` : ""}</button>
      </div>
    </div>
    <div class="rides-list" id="tripsList"></div>
  `;

  document.getElementById("subBookingsBtn").addEventListener("click", () => {
    state.trips.subtab = "bookings";
    renderMain();
  });
  document.getElementById("subOfferedBtn").addEventListener("click", () => {
    state.trips.subtab = "offered";
    renderMain();
  });

  const listEl = document.getElementById("tripsList");
  if (sub === "bookings") {
    if (!bookings.length) {
      listEl.innerHTML = `
        <div class="empty-state">
          <strong>No rides booked yet</strong>
          <p style="margin:6px 0 14px;">Search with your current location and dropping location to find a ride.</p>
          <button class="btn btn-primary btn-sm" id="goFindBtn">Find Rides</button>
        </div>`;
      document.getElementById("goFindBtn").addEventListener("click", () => switchTab("find"));
      return;
    }

    listEl.innerHTML = bookings
      .map((b) => {
        const r = b.ride;
        const statusClass =
          b.status === "confirmed" ? "badge-verified" : b.status === "pending" ? "badge-gold" : "badge-danger";
        return `
          <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;">
              <div>
                <strong>${esc(r.start_location_text)} → ${esc(r.dest_location_text)}</strong>
                <div style="font-size:0.8rem;color:var(--text-light);">${esc(formatDateFriendly(r.ride_date))} · ${esc(formatTime12(r.departure_time))} · ${esc(b.seats)} seat(s) · ${b.total_price === 0 ? "FREE" : `₹${esc(b.total_price)}`}</div>
              </div>
              <span class="badge ${statusClass}">${esc(b.status.toUpperCase())}</span>
            </div>

            ${
              r.driver_arrived && ["pending", "confirmed"].includes(b.status) && r.status === "active"
                ? `<div class="alert alert-danger" style="margin-bottom:10px;">
                     <div><strong>📍 Driver is near / arrived at the pickup point!</strong> Reach immediately — cancelling now or not showing up will apply a <strong>₹${esc(r.penalty_inr)} penalty</strong>.</div>
                   </div>`
                : ""
            }

            ${
              b.penalty_charged > 0
                ? `<div class="alert alert-danger" style="margin-bottom:10px;"><div>⚠️ Penalty applied on this booking: <strong>₹${esc(b.penalty_charged)}</strong> (settle in Profile).</div></div>`
                : ""
            }

            <div style="font-size:0.84rem;color:var(--text-muted);margin-bottom:10px;">
              Driver: <strong>${esc(r.driver.full_name)}</strong> ${shieldBadgeHtml(r.driver)}
              ${r.driver_phone ? `<div style="margin-top:4px;color:var(--primary);font-weight:700;">📞 Driver Contact: ${esc(r.driver_phone)}</div>` : ""}
            </div>

            <div class="chip-row">
              <button class="btn btn-secondary btn-sm" data-open-ride="${r.id}">💬 Details &amp; Chat</button>
              ${
                ["pending", "confirmed"].includes(b.status) && r.status === "active"
                  ? `<button class="btn btn-danger btn-sm" data-cancel-booking="${b.id}" data-will-penalize="${r.driver_arrived ? r.penalty_inr : 0}">
                       ${r.driver_arrived ? `Cancel Seat (₹${esc(r.penalty_inr)} Penalty)` : "Cancel Seat (Free)"}
                     </button>`
                  : ""
              }
              ${
                r.status === "completed" && b.status === "confirmed"
                  ? `<button class="btn btn-primary btn-sm" data-rate-ride="${r.id}" data-rate-target="${r.driver_id}" data-rate-name="${esc(r.driver.full_name)}">★ Rate Driver</button>`
                  : ""
              }
            </div>
          </div>`;
      })
      .join("");
  } else {
    if (!offered.length) {
      listEl.innerHTML = `
        <div class="empty-state">
          <strong>You haven't offered any rides yet</strong>
          <p style="margin:6px 0 14px;">Register your vehicle and post your current location → dropping location ride.</p>
          <button class="btn btn-primary btn-sm" id="goOfferBtn">Offer a Ride</button>
        </div>`;
      document.getElementById("goOfferBtn").addEventListener("click", () => switchTab("offer"));
      return;
    }

    listEl.innerHTML = offered
      .map((r) => {
        const stBadge = r.status === "active" ? "badge-verified" : r.status === "completed" ? "badge-info" : "badge-danger";
        const reqs = r.bookings || [];
        return `
          <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:10px;">
              <div>
                <strong>${esc(r.start_location_text)} → ${esc(r.dest_location_text)}</strong>
                <div style="font-size:0.8rem;color:var(--text-light);">${esc(formatDateFriendly(r.ride_date))} · ${esc(formatTime12(r.departure_time))} · ${r.price_per_seat === 0 ? "FREE" : `₹${esc(r.price_per_seat)}/seat`} · ${esc(r.available_seats)}/${esc(r.total_seats)} seats left</div>
              </div>
              <div class="chip-row">
                ${r.driver_arrived ? `<span class="badge badge-danger">📍 Near Pickup</span>` : ""}
                <span class="badge ${stBadge}">${esc(r.status.toUpperCase())}</span>
              </div>
            </div>

            ${
              reqs.length
                ? `
              <div style="display:flex;flex-direction:column;gap:8px;margin:10px 0;">
                ${reqs
                  .map(
                    (b) => `
                  <div style="padding:10px 12px;border-radius:12px;background:var(--surface-soft);border:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
                    <div>
                      <div style="font-weight:700;font-size:0.88rem;display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                        ${esc(b.rider.full_name)}
                        <span class="badge badge-verified">✓ ${esc(b.rider.corp_company)}</span>
                        <span class="badge ${b.status === "confirmed" ? "badge-verified" : b.status === "pending" ? "badge-gold" : "badge-danger"}">${esc(b.status)}</span>
                        ${b.penalty_charged > 0 ? `<span class="badge badge-danger">₹${esc(b.penalty_charged)} Penalty Charged</span>` : ""}
                      </div>
                      <div style="font-size:0.78rem;color:var(--text-light);margin-top:2px;">
                        ${esc(b.seats)} seat(s)${b.pickup_note ? ` · "${esc(b.pickup_note)}"` : ""}${b.rider.phone ? ` · 📞 ${esc(b.rider.phone)}` : ""}
                      </div>
                    </div>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;">
                      ${
                        b.status === "pending" && r.status === "active"
                          ? `<button class="btn btn-verified btn-sm" data-approve-booking="${b.id}">Approve</button>
                             <button class="btn btn-danger btn-sm" data-decline-booking="${b.id}">Decline</button>`
                          : ""
                      }
                      ${
                        b.status === "confirmed" && r.status === "active" && r.driver_arrived
                          ? `<button class="btn btn-danger btn-sm" data-noshow-booking="${b.id}">⚠️ Mark No-Show (₹${esc(r.penalty_inr)} Penalty)</button>`
                          : ""
                      }
                    </div>
                  </div>`
                  )
                  .join("")}
              </div>`
                : `<div style="font-size:0.82rem;color:var(--text-light);margin:6px 0 12px;">No seat requests yet.</div>`
            }

            <div class="chip-row">
              <button class="btn btn-secondary btn-sm" data-open-ride="${r.id}">💬 Chat &amp; Details</button>
              ${
                r.status === "active" && !r.driver_arrived
                  ? `<button class="btn btn-primary btn-sm" data-arrived-ride="${r.id}">📍 I'm Near / At Pickup Location</button>`
                  : ""
              }
              ${
                r.status === "active"
                  ? `<button class="btn btn-verified btn-sm" data-complete-ride="${r.id}">✓ Mark Completed</button>
                     <button class="btn btn-danger btn-sm" data-cancel-ride="${r.id}">Cancel Ride</button>`
                  : ""
              }
            </div>
          </div>`;
      })
      .join("");
  }

  listEl.querySelectorAll("[data-open-ride]").forEach((btn) =>
    btn.addEventListener("click", () => openRideDetailModal(Number(btn.getAttribute("data-open-ride"))))
  );
  listEl.querySelectorAll("[data-arrived-ride]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/rides/${btn.getAttribute("data-arrived-ride")}/arrived`, { method: "POST" });
        toast(res.message, "success");
        await loadMyTrips();
        await loadRides();
        renderMain();
      } catch (err) {
        toast(err.message, "error");
      }
    })
  );
  listEl.querySelectorAll("[data-cancel-booking]").forEach((btn) =>
    btn.addEventListener("click", () => runBookingAction(Number(btn.getAttribute("data-cancel-booking")), "cancel"))
  );
  listEl.querySelectorAll("[data-approve-booking]").forEach((btn) =>
    btn.addEventListener("click", () => runBookingAction(Number(btn.getAttribute("data-approve-booking")), "approve"))
  );
  listEl.querySelectorAll("[data-decline-booking]").forEach((btn) =>
    btn.addEventListener("click", () => runBookingAction(Number(btn.getAttribute("data-decline-booking")), "decline"))
  );
  listEl.querySelectorAll("[data-noshow-booking]").forEach((btn) =>
    btn.addEventListener("click", () => runBookingAction(Number(btn.getAttribute("data-noshow-booking")), "no_show"))
  );
  listEl.querySelectorAll("[data-complete-ride]").forEach((btn) =>
    btn.addEventListener("click", () => updateRideStatus(Number(btn.getAttribute("data-complete-ride")), "completed"))
  );
  listEl.querySelectorAll("[data-cancel-ride]").forEach((btn) =>
    btn.addEventListener("click", () => updateRideStatus(Number(btn.getAttribute("data-cancel-ride")), "cancelled"))
  );
  listEl.querySelectorAll("[data-rate-ride]").forEach((btn) =>
    btn.addEventListener("click", () =>
      openRatingModal(
        Number(btn.getAttribute("data-rate-ride")),
        Number(btn.getAttribute("data-rate-target")),
        btn.getAttribute("data-rate-name")
      )
    )
  );
}

async function runBookingAction(bookingId, action) {
  try {
    const res = await api(`/api/bookings/${bookingId}/action`, { method: "POST", body: { action } });
    toast(res.message || "Updated!", res.penalty_applied ? "error" : "success");
    await loadMyTrips();
    await loadRides();
    renderMain();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function updateRideStatus(rideId, status) {
  try {
    await api(`/api/rides/${rideId}/status`, { method: "POST", body: { status } });
    toast(status === "completed" ? "Ride completed! Stats updated." : "Ride cancelled.", "success");
    await loadMyTrips();
    await loadRides();
    renderMain();
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ---------------- 4. VERIFY / TRUST CENTER VIEW ---------------- */
function renderVerifyView(root) {
  if (!state.user) {
    root.innerHTML = `
      <div class="trust-banner">
        <span class="hero-eyebrow">🛡️ Verified Commuter Access</span>
        <h1 style="margin:6px 0 6px;font-size:1.4rem;">Company Email OTP or Admin-Approved Gmail</h1>
        <p style="margin:0 0 14px;color:#d1fae5;font-size:0.9rem;">
          Sign up directly with your <strong>official company email (OTP sent to inbox)</strong>, or if you use <strong>Gmail</strong>, submit your Company Name, Designation &amp; Employee ID for Admin approval.
        </p>
        <button class="btn btn-secondary" id="verifyLoginBtn">User Login / Register</button>
      </div>
    `;
    document.getElementById("verifyLoginBtn").addEventListener("click", () => openAuthModal("register"));
    return;
  }

  const u = state.user;
  root.innerHTML = `
    <section class="trust-banner">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
        <div>
          <span class="hero-eyebrow">🛡️ HydRide Verified Commuter</span>
          <h1 style="margin:4px 0 4px;font-size:1.38rem;">${esc(u.trust_tier)}</h1>
          <p style="margin:0;color:#d1fae5;font-size:0.88rem;">Official Company Email verified via OTP (${esc(u.corp_email)}).</p>
        </div>
        <div style="text-align:right;">
          <div style="font-size:1.85rem;font-weight:900;line-height:1;">${esc(u.trust_score)}%</div>
          <span style="font-size:0.75rem;color:#ccfbf1;">Trust Score</span>
        </div>
      </div>
      <div class="trust-meter-track"><div class="trust-meter-fill" style="width:${u.trust_score}%"></div></div>
      <div class="chip-row" style="margin-top:8px;">
        ${u.badges.map((b) => `<span class="badge badge-verified" style="background:rgba(255,255,255,0.18);color:#fff;">✓ ${esc(b)}</span>`).join("")}
      </div>
    </section>

    <div class="verify-grid">
      <section class="verify-step completed">
        <div class="verify-step-head">
          <div>
            <h2 class="verify-step-title">1. Official Company Email (OTP Verified)</h2>
            <p class="verify-step-desc">Verified at signup — gmail.com &amp; consumer domains are permanently blocked.</p>
          </div>
          <span class="badge badge-verified">✓ Verified</span>
        </div>
        <div class="alert alert-success">
          <div><strong>${esc(u.corp_company)}</strong><br/><span style="font-size:0.82rem;">${esc(u.corp_email)}</span></div>
        </div>
      </section>

      <section class="verify-step ${u.vehicle_verified ? "completed" : ""}">
        <div class="verify-step-head">
          <div>
            <h2 class="verify-step-title">2. Vehicle &amp; DL Registration (Mandatory to Offer Rides)</h2>
            <p class="verify-step-desc">Required before posting any Car or Bike carpool ride.</p>
          </div>
          <span class="badge ${u.vehicle_verified ? "badge-verified" : "badge-gold"}">${u.vehicle_verified ? "✓ Registered" : "Mandatory for Hosts"}</span>
        </div>
        <form id="vehicleVerifyForm" class="form-grid">
          <div class="form-grid-2">
            <div class="field">
              <label for="verVtype">Vehicle</label>
              <select id="verVtype" class="select">
                <option value="car" ${u.vehicle_type === "car" ? "selected" : ""}>Car</option>
                <option value="bike" ${u.vehicle_type === "bike" ? "selected" : ""}>Bike</option>
              </select>
            </div>
            <div class="field">
              <label for="verVcolor">Color</label>
              <input id="verVcolor" class="input" placeholder="White / Silver" value="${esc(u.vehicle_color || "")}" />
            </div>
          </div>
          <div class="field">
            <label for="verVmodel">Vehicle Make &amp; Model</label>
            <input id="verVmodel" class="input" placeholder="e.g., Maruti Swift / Hyundai Creta" value="${esc(u.vehicle_model || "")}" required />
          </div>
          <div class="form-grid-2">
            <div class="field">
              <label for="verPlate">Registration Plate</label>
              <input id="verPlate" class="input" placeholder="TG 07 AB 1234" value="${esc(u.vehicle_number || "")}" required />
            </div>
            <div class="field">
              <label for="verDl">DL Last 4 Digits</label>
              <input id="verDl" class="input" maxlength="4" placeholder="4821" value="${esc(u.dl_last4 || "")}" required />
            </div>
          </div>
          <button type="submit" class="btn btn-primary">${u.vehicle_verified ? "Update Vehicle Details" : "Register Vehicle & DL"}</button>
        </form>
      </section>

      <section class="verify-step ${u.checks.employee_id ? "completed" : ""}">
        <div class="verify-step-head">
          <div>
            <h2 class="verify-step-title">3. Employee ID &amp; Workplace (Optional Trust Boost)</h2>
            <p class="verify-step-desc">Boosts your profile to 100% Gold Trust.</p>
          </div>
          <span class="badge ${u.checks.employee_id ? "badge-verified" : "badge-gold"}">${u.checks.employee_id ? "✓ Added" : "+20% Trust"}</span>
        </div>
        <form id="officeVerifyForm" class="form-grid">
          <div class="field">
            <label for="empIdInput">Employee ID</label>
            <input id="empIdInput" class="input" placeholder="e.g., TCS-248910" value="${esc(u.employee_id || "")}" required />
          </div>
          <div class="field">
            <label for="campusInput">Office Campus / Tech Park</label>
            <input id="campusInput" class="input" placeholder="e.g., Mindspace Bldg 12 / Waverock" value="${esc(u.office_campus || "")}" required />
          </div>
          <button type="submit" class="btn btn-secondary">Save Office Details</button>
        </form>
      </section>
    </div>
  `;

  document.getElementById("officeVerifyForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/verify/office", {
        method: "POST",
        body: {
          employee_id: document.getElementById("empIdInput").value.trim(),
          office_campus: document.getElementById("campusInput").value.trim(),
        },
      });
      state.user = res.user;
      syncNavUI();
      toast("Office details saved!", "success");
      renderMain();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  document.getElementById("vehicleVerifyForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/verify/vehicle", {
        method: "POST",
        body: {
          vehicle_type: document.getElementById("verVtype").value,
          vehicle_color: document.getElementById("verVcolor").value.trim(),
          vehicle_model: document.getElementById("verVmodel").value.trim(),
          vehicle_number: document.getElementById("verPlate").value.trim(),
          dl_last4: document.getElementById("verDl").value.trim(),
        },
      });
      state.user = res.user;
      prefillOfferFromUser();
      syncNavUI();
      toast("Vehicle & DL registered! You can now offer rides.", "success");
      renderMain();
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

/* ---------------- 5. PROFILE & PENALTY SETTLEMENT VIEW ---------------- */
function renderProfileView(root) {
  if (!state.user) {
    root.innerHTML = `
      <div class="empty-state">
        <div style="font-size:2rem;margin-bottom:8px;">👋</div>
        <h3>Welcome to HydRide</h3>
        <p style="margin:6px 0 16px;">Log in or register with your company email (OTP sent to your inbox) or request Gmail employee approval.</p>
        <div class="chip-row" style="justify-content:center;">
          <button class="btn btn-primary" id="profSignInBtn">User Login</button>
          <button class="btn btn-secondary" id="profSignUpBtn">Register</button>
        </div>
      </div>
    `;
    document.getElementById("profSignUpBtn").addEventListener("click", () => openAuthModal("register"));
    document.getElementById("profSignInBtn").addEventListener("click", () => openAuthModal("login"));
    return;
  }

  const u = state.user;
  const penalties = state.trips.penalties || [];

  root.innerHTML = `
    <div class="split-grid">
      <div style="display:flex;flex-direction:column;gap:14px;">
        <div class="card">
          <div style="display:flex;align-items:center;gap:14px;margin-bottom:16px;">
            <span class="avatar avatar-xl" style="background:${esc(u.avatar_color)}">${esc(u.initials)}</span>
            <div>
              <h1 style="margin:0 0 4px;font-size:1.25rem;">${esc(u.full_name)}</h1>
              <div class="chip-row">
                ${shieldBadgeHtml(u)}
                <span class="badge badge-gold">Trust ${esc(u.trust_score)}%</span>
              </div>
              <div style="font-size:0.8rem;color:var(--text-light);margin-top:4px;">${esc(u.corp_email)}</div>
            </div>
          </div>

          <div class="estimate-box" style="margin-bottom:16px;">
            <div><strong>★ ${esc(u.rating_avg)}</strong><span>${esc(u.rating_count)} Ratings</span></div>
            <div><strong>${esc(u.rides_completed)}</strong><span>Rides Pooled</span></div>
            <div><strong>${esc(u.co2_saved_kg)} kg</strong><span>CO₂ Saved</span></div>
          </div>

          <form id="profileUpdateForm" class="form-grid">
            <div class="field">
              <label for="profName">Full Name</label>
              <input id="profName" class="input" value="${esc(u.full_name)}" required />
            </div>
            <div class="form-grid-2">
              <div class="field">
                <label for="profPhone">Mobile Number</label>
                <input id="profPhone" class="input" value="${esc(u.phone)}" required />
              </div>
              <div class="field">
                <label for="profGender">Gender</label>
                <select id="profGender" class="select">
                  ${["Male", "Female", "Other", "Prefer not to say"].map((g) => `<option value="${g}" ${u.gender === g ? "selected" : ""}>${g}</option>`).join("")}
                </select>
              </div>
            </div>
            <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:4px;">
              <button type="submit" class="btn btn-primary">Save Profile</button>
              <button type="button" class="btn btn-secondary" id="profVerifyBtn">Vehicle &amp; Badges</button>
              <button type="button" class="btn btn-danger" id="logoutBtn">Sign Out</button>
            </div>
          </form>
        </div>

        <!-- Penalty Ledger -->
        <div class="card">
          <h3 style="margin:0 0 8px;font-size:1rem;">⚖️ No-Show / Late-Cancel Penalties</h3>
          ${
            !penalties.length
              ? `<p style="margin:0;font-size:0.84rem;color:var(--text-muted);">Clean record — ₹0 penalties! Arrive on time at the driver's starting point to keep your record spotless.</p>`
              : `<div style="display:flex;flex-direction:column;gap:8px;">
                  ${penalties
                    .map(
                      (p) => `
                    <div style="padding:10px 12px;border-radius:12px;border:1px solid ${p.status === "unpaid" ? "#fca5a5" : "var(--border)"};background:${p.status === "unpaid" ? "#fef2f2" : "var(--surface-soft)"};display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
                      <div>
                        <div style="font-weight:700;font-size:0.86rem;">₹${esc(p.amount_inr)} — ${esc(p.reason)}</div>
                        <div style="font-size:0.76rem;color:var(--text-light);">${esc(p.start_location_text)} → ${esc(p.dest_location_text)} (${esc(p.ride_date)})</div>
                      </div>
                      ${
                        p.status === "unpaid"
                          ? `<button class="btn btn-primary btn-sm" data-pay-penalty="${p.id}">Pay ₹${esc(p.amount_inr)} Now</button>`
                          : `<span class="badge badge-verified">✓ Paid</span>`
                      }
                    </div>`
                    )
                    .join("")}
                 </div>`
          }
        </div>

        ${
          u.is_admin
            ? `
          <div class="card" style="border-color:var(--primary-soft);">
            <h3 style="margin:0 0 8px;font-size:1rem;color:var(--primary);">🛡️ Admin: Gmail Employee Confirmation Approvals (${state.adminRequests.length})</h3>
            ${
              !state.adminRequests.length
                ? `<p style="margin:0;font-size:0.84rem;color:var(--text-muted);">No Gmail approval requests yet.</p>`
                : `<div style="display:flex;flex-direction:column;gap:8px;">
                    ${state.adminRequests
                      .map(
                        (req) => `
                      <div style="padding:10px 12px;border-radius:12px;background:var(--surface-soft);border:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
                        <div>
                          <div style="font-weight:700;font-size:0.88rem;display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                            ${esc(req.full_name)} · <span style="color:var(--primary)">${esc(req.email)}</span>
                            <span class="badge ${req.status === "approved" ? "badge-verified" : req.status === "pending" ? "badge-gold" : "badge-danger"}">${esc(req.status.toUpperCase())}</span>
                          </div>
                          <div style="font-size:0.78rem;color:var(--text-muted);margin-top:3px;">
                            <strong>${esc(req.company_name)}</strong> · ${esc(req.designation)} · ID: <strong>${esc(req.employee_id)}</strong> · 📞 ${esc(req.phone)}
                          </div>
                        </div>
                        ${
                          req.status === "pending"
                            ? `<div style="display:flex;gap:6px;">
                                 <button class="btn btn-verified btn-sm" data-adm-approve="${req.id}">Approve Gmail</button>
                                 <button class="btn btn-danger btn-sm" data-adm-reject="${req.id}">Reject</button>
                               </div>`
                            : ""
                        }
                      </div>`
                      )
                      .join("")}
                  </div>`
            }
          </div>`
            : ""
        }
      </div>

      <aside style="display:flex;flex-direction:column;gap:12px;">
        <div class="card">
          <h3 style="margin:0 0 8px;font-size:1rem;">☕ Support Server Costs (0% Commission)</h3>
          <p style="margin:0 0 10px;font-size:0.84rem;color:var(--text-muted);">HydRide never charges commission on rides. Buy the founder a coffee only if you want to help keep servers online!</p>
          <button class="btn btn-coffee btn-block" id="profileCoffeeBtn">☕ Buy Founder a Coffee</button>
        </div>

        <div class="card">
          <h3 style="margin:0 0 8px;font-size:1rem;">🚨 Hyderabad Commuter SOS</h3>
          <div style="display:grid;gap:8px;font-size:0.86rem;">
            <div class="toggle-row"><span>Emergency Police</span><strong>100 / 112</strong></div>
            <div class="toggle-row"><span>Hyderabad SHE Teams</span><strong>181 / 9490616555</strong></div>
            <div class="toggle-row"><span>Traffic Helpline</span><strong>9010203626</strong></div>
          </div>
        </div>

        <div class="card">
          <h3 style="margin:0 0 8px;font-size:1rem;">🔒 Privacy &amp; Account Data</h3>
          <div style="display:flex;flex-direction:column;gap:8px;">
            <a href="/privacy" target="_blank" class="btn btn-secondary btn-sm">View Privacy Policy &amp; Terms</a>
            <button type="button" class="btn btn-danger btn-sm" id="deleteAccountBtn">Delete My Account Permanently</button>
          </div>
        </div>
      </aside>
    </div>
  `;

  document.getElementById("profVerifyBtn").addEventListener("click", () => switchTab("verify"));
  document.getElementById("profileCoffeeBtn").addEventListener("click", openCoffeeModal);

  root.querySelectorAll("[data-pay-penalty]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/penalties/${btn.getAttribute("data-pay-penalty")}/pay`, { method: "POST" });
        state.user = res.user;
        toast(res.message, "success");
        await loadMyTrips();
        renderMain();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });

  root.querySelectorAll("[data-adm-approve]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/admin/gmail-requests/${btn.getAttribute("data-adm-approve")}/decision`, {
          method: "POST",
          body: { decision: "approved" },
        });
        toast(res.message, "success");
        await loadMyTrips();
        renderMain();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });

  root.querySelectorAll("[data-adm-reject]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/admin/gmail-requests/${btn.getAttribute("data-adm-reject")}/decision`, {
          method: "POST",
          body: { decision: "rejected" },
        });
        toast(res.message, "info");
        await loadMyTrips();
        renderMain();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });

  document.getElementById("profileUpdateForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/profile/update", {
        method: "POST",
        body: {
          full_name: document.getElementById("profName").value.trim(),
          phone: document.getElementById("profPhone").value.trim(),
          gender: document.getElementById("profGender").value,
        },
      });
      state.user = res.user;
      syncNavUI();
      toast("Profile updated!", "success");
      renderMain();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  document.getElementById("logoutBtn").addEventListener("click", async () => {
    await api("/api/auth/logout", { method: "POST" });
    state.user = null;
    state.trips = { subtab: "bookings", offered_rides: [], my_bookings: [], penalties: [], loaded: false };
    syncNavUI();
    toast("Signed out cleanly.", "info");
    renderMain();
  });

  document.getElementById("deleteAccountBtn").addEventListener("click", async () => {
    if (!window.confirm("Permanently delete your HydRide account and all rides/bookings? This cannot be undone.")) return;
    try {
      const res = await api("/api/account/delete", { method: "POST" });
      state.user = null;
      state.trips = { subtab: "bookings", offered_rides: [], my_bookings: [], penalties: [], loaded: false };
      syncNavUI();
      toast(res.message, "info");
      switchTab("find");
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

/* ---------------- MODALS ---------------- */
function openModal(html) {
  const root = document.getElementById("modalRoot");
  root.innerHTML = `<div class="modal-sheet">${html}</div>`;
  root.classList.remove("hidden");
  root.onclick = (e) => {
    if (e.target === root) closeModal();
  };
  const closeBtn = root.querySelector("[data-close-modal]");
  if (closeBtn) closeBtn.addEventListener("click", closeModal);
}

function closeModal() {
  const root = document.getElementById("modalRoot");
  root.classList.add("hidden");
  root.innerHTML = "";
}

/* Search Results Popup Modal when clicking "Find Matching Rides" */
function openSearchResultsModal() {
  const fromLbl = state.search.pickup || "Any Current Location";
  const toLbl = state.search.drop || "Any Dropping Location";
  const rides = state.rides || [];

  openModal(`
    <div class="modal-header">
      <div>
        <h2 class="modal-title">Matching Rides (${rides.length})</h2>
        <div style="font-size:0.8rem;color:var(--text-light);">📍 ${esc(fromLbl)} → 🏁 ${esc(toLbl)}</div>
      </div>
      <button class="icon-close" data-close-modal aria-label="Close">✕</button>
    </div>

    ${
      rides.length === 0
        ? `
      <div class="empty-state" style="padding:24px 16px;">
        <div style="font-size:2rem;margin-bottom:8px;">🔍</div>
        <strong>No matching rides posted yet for this route</strong>
        <p style="font-size:0.86rem;margin:8px 0 16px;color:var(--text-muted);">
          No verified driver has offered a ride from <strong>${esc(fromLbl)}</strong> to <strong>${esc(toLbl)}</strong> yet.
          Are you driving this route? Post your ride so fellow office commuters can join!
        </p>
        <div class="chip-row" style="justify-content:center;">
          <button class="btn btn-primary" id="popupOfferThisRouteBtn">🚗 Offer This Ride</button>
          <button class="btn btn-secondary" id="popupClearSearchBtn">Show All Active Rides</button>
        </div>
      </div>`
        : `
      <div class="rides-list">
        ${rides.map((r) => renderRideCardHtml(r)).join("")}
      </div>`
    }
  `);

  const offerBtn = document.getElementById("popupOfferThisRouteBtn");
  if (offerBtn) {
    offerBtn.addEventListener("click", () => {
      if (state.search.pickup) {
        state.offerDraft.start_location_text = state.search.pickup;
        state.offerDraft.start_lat = state.search.pickupLat;
        state.offerDraft.start_lng = state.search.pickupLng;
      }
      if (state.search.drop) {
        state.offerDraft.dest_location_text = state.search.drop;
        state.offerDraft.dest_lat = state.search.dropLat;
        state.offerDraft.dest_lng = state.search.dropLng;
      }
      closeModal();
      switchTab("offer");
    });
  }

  const clearBtn = document.getElementById("popupClearSearchBtn");
  if (clearBtn) {
    clearBtn.addEventListener("click", async () => {
      state.search = { pickup: "", pickupLat: null, pickupLng: null, drop: "", dropLat: null, dropLng: null, date: "", women_only: false, vehicle_type: "" };
      closeModal();
      await loadRides();
      toast(`Showing all ${state.rides.length} active rides.`, "info");
    });
  }

  const modalRoot = document.getElementById("modalRoot");
  modalRoot.querySelectorAll("[data-ride-id]").forEach((card) => {
    card.addEventListener("click", () => openRideDetailModal(Number(card.getAttribute("data-ride-id"))));
  });
}

/* User Login / Signup Modal (Mandatory Email OTP + Gmail Employee Approval Workflow) */
function openAuthModal(mode = "login") {
  const pending = state.regOtpPending;
  const adminEmail = state.adminEmail || "dvaraprasad@eyelinestudios.com";
  const mailtoSubject = encodeURIComponent("HydRide Employee Confirmation Request (Gmail Login)");
  const mailtoBody = encodeURIComponent(
    `Hi HydRide Admin,\n\nI would like to register with my Gmail account. Here are my employee confirmation details:\n\nFull Name: \nGmail Address: ${state.gmailPrefill || ""}\nCompany Name: \nDesignation: \nEmployee ID: \nMobile Number: \n\nPlease approve my Gmail account for HydRide login.\nThank you!`
  );

  openModal(`
    <div class="modal-header">
      <h2 class="modal-title">${mode === "login" ? "User Login" : mode === "gmail_request" ? "Gmail Employee Confirmation" : "User Registration"}</h2>
      <button class="icon-close" data-close-modal aria-label="Close">✕</button>
    </div>

    <div class="segmented" style="width:100%;">
      <button style="flex:1;" class="${mode === "login" ? "active" : ""}" id="switchLoginTab">User Login</button>
      <button style="flex:1;" class="${mode === "register" ? "active" : ""}" id="switchRegTab">Register (OTP)</button>
      <button style="flex:1;" class="${mode === "gmail_request" ? "active" : ""}" id="switchGmailTab">Gmail Approval</button>
    </div>

    ${
      mode === "login"
        ? `
      <form id="authLoginForm" class="form-grid">
        <div class="field">
          <label for="loginEmail">Official Company Email (or Admin-Approved Gmail)</label>
          <input id="loginEmail" type="email" class="input" placeholder="you@company.com" required />
        </div>
        <div class="field">
          <label for="loginPass">Password</label>
          <input id="loginPass" type="password" class="input" placeholder="••••••••" required />
        </div>
        <button type="submit" class="btn btn-primary btn-block">User Login</button>
      </form>
      <div style="margin-top:12px;text-align:center;font-size:0.82rem;color:var(--text-muted);">
        Don't have a company email? <button type="button" class="btn btn-ghost btn-sm" id="linkToGmailReq" style="color:var(--primary);text-decoration:underline;padding:2px 4px;">Request Gmail Employee Approval</button>
      </div>`
        : mode === "gmail_request"
        ? `
      <div class="alert alert-warn" style="margin-bottom:12px;">
        <div>
          <strong>Using Gmail?</strong> Write us an email or submit your employee confirmation below with your <strong>Company Name</strong>, <strong>Designation</strong>, and <strong>Employee ID</strong>. Once Admin approves, you can register and log in with Gmail (via OTP sent to your Gmail).
        </div>
      </div>

      <a href="mailto:${esc(adminEmail)}?subject=${mailtoSubject}&body=${mailtoBody}" class="btn btn-secondary btn-block" style="margin-bottom:12px;">
        ✉️ Write Mail to Admin (${esc(adminEmail)})
      </a>

      <form id="gmailReqForm" class="form-grid">
        <div class="field">
          <label for="gmEmail">Your Gmail Address</label>
          <input id="gmEmail" type="email" class="input" placeholder="yourname@gmail.com" value="${esc(state.gmailPrefill || "")}" required />
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="gmName">Full Name</label>
            <input id="gmName" class="input" placeholder="Your full name" required />
          </div>
          <div class="field">
            <label for="gmPhone">Mobile Number</label>
            <input id="gmPhone" class="input" placeholder="+91 98480 00000" required />
          </div>
        </div>
        <div class="field">
          <label for="gmCompany">Company Name</label>
          <input id="gmCompany" class="input" placeholder="e.g., Infosys / Startup Name" required />
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="gmDesig">Designation</label>
            <input id="gmDesig" class="input" placeholder="e.g., Software Engineer" required />
          </div>
          <div class="field">
            <label for="gmEmpId">Employee ID</label>
            <input id="gmEmpId" class="input" placeholder="e.g., EMP-1042" required />
          </div>
        </div>
        <button type="submit" class="btn btn-primary btn-block">Submit Employee Confirmation to Admin</button>
      </form>`
        : pending
        ? `
      <div class="alert alert-success" style="margin-bottom:12px;">
        <div>
          <strong>📧 Check Your Email Inbox (${esc(pending.company_name)})</strong><br/>
          A 6-digit OTP has been sent directly to <strong>${esc(pending.corp_email)}</strong>. Please check your inbox (and spam folder) and enter the OTP below.
        </div>
      </div>
      <form id="authVerifyOtpForm" class="form-grid">
        <div class="field">
          <label for="regOtpInput">Enter 6-Digit Email OTP</label>
          <input id="regOtpInput" class="input" maxlength="6" placeholder="Enter 6-digit OTP from your email" value="" autocomplete="one-time-code" required />
        </div>
        <button type="submit" class="btn btn-verified btn-block">Verify Email OTP &amp; Create Account</button>
        <button type="button" class="btn btn-ghost btn-sm" id="resetOtpBtn">← Use Different Email</button>
      </form>`
        : `
      <div class="alert alert-warn" style="margin-bottom:12px;">
        <div>
          <strong>Email OTP Required:</strong> Official company emails receive a 6-digit OTP directly in their inbox. Using <strong>Gmail</strong>? Submit your employee confirmation in the <strong>Gmail Approval</strong> tab first.
        </div>
      </div>
      <form id="authReqOtpForm" class="form-grid">
        <div class="field">
          <label for="regEmail">Official Company Email (or Admin-Approved Gmail)</label>
          <input id="regEmail" type="email" class="input" placeholder="e.g., name@company.com" required />
        </div>
        <div class="field">
          <label for="regName">Full Name</label>
          <input id="regName" class="input" placeholder="Your full name" required />
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="regPhone">Mobile Number</label>
            <input id="regPhone" class="input" placeholder="+91 98480 00000" required />
          </div>
          <div class="field">
            <label for="regGender">Gender</label>
            <select id="regGender" class="select">
              <option value="Male">Male</option>
              <option value="Female">Female</option>
              <option value="Other">Other</option>
            </select>
          </div>
        </div>
        <div class="field">
          <label for="regPass">Password (min 6 chars)</label>
          <input id="regPass" type="password" class="input" minlength="6" required />
        </div>
        <button type="submit" class="btn btn-primary btn-block">Send 6-Digit OTP to My Email</button>
      </form>`
    }
  `);

  document.getElementById("switchLoginTab").addEventListener("click", () => openAuthModal("login"));
  document.getElementById("switchRegTab").addEventListener("click", () => openAuthModal("register"));
  document.getElementById("switchGmailTab").addEventListener("click", () => openAuthModal("gmail_request"));

  const linkToGm = document.getElementById("linkToGmailReq");
  if (linkToGm) linkToGm.addEventListener("click", () => openAuthModal("gmail_request"));

  const loginForm = document.getElementById("authLoginForm");
  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = document.getElementById("loginEmail").value.trim();
      try {
        const res = await api("/api/auth/login", {
          method: "POST",
          body: {
            email,
            password: document.getElementById("loginPass").value,
          },
        });
        state.user = res.user;
        prefillOfferFromUser();
        closeModal();
        syncNavUI();
        await loadMyTrips();
        await loadRides();
        renderMain();
        toast(`Welcome back, ${state.user.full_name.split(" ")[0]}!`, "success");
      } catch (err) {
        toast(err.message, "error");
        if (err.code === "GMAIL_APPROVAL_REQUIRED") {
          state.gmailPrefill = email;
          openAuthModal("gmail_request");
        }
      }
    });
  }

  const gmailReqForm = document.getElementById("gmailReqForm");
  if (gmailReqForm) {
    gmailReqForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/gmail-request", {
          method: "POST",
          body: {
            email: document.getElementById("gmEmail").value.trim(),
            full_name: document.getElementById("gmName").value.trim(),
            phone: document.getElementById("gmPhone").value.trim(),
            company_name: document.getElementById("gmCompany").value.trim(),
            designation: document.getElementById("gmDesig").value.trim(),
            employee_id: document.getElementById("gmEmpId").value.trim(),
          },
        });
        toast(res.message, "success");
        if (res.status === "approved") {
          openAuthModal("register");
        } else {
          closeModal();
        }
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  const reqOtpForm = document.getElementById("authReqOtpForm");
  if (reqOtpForm) {
    reqOtpForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = document.getElementById("regEmail").value.trim();
      try {
        const res = await api("/api/auth/register/request-otp", {
          method: "POST",
          body: {
            email,
            full_name: document.getElementById("regName").value.trim(),
            phone: document.getElementById("regPhone").value.trim(),
            gender: document.getElementById("regGender").value,
            password: document.getElementById("regPass").value,
          },
        });
        state.regOtpPending = {
          corp_email: res.corp_email,
          company_name: res.company_name,
        };
        toast(res.message, "success");
        openAuthModal("register");
      } catch (err) {
        toast(err.message, "error");
        if (err.code === "GMAIL_APPROVAL_REQUIRED" || err.code === "GMAIL_PENDING_APPROVAL") {
          state.gmailPrefill = email;
          openAuthModal("gmail_request");
        }
      }
    });
  }

  const verifyOtpForm = document.getElementById("authVerifyOtpForm");
  if (verifyOtpForm) {
    document.getElementById("resetOtpBtn").addEventListener("click", () => {
      state.regOtpPending = null;
      openAuthModal("register");
    });
    verifyOtpForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/register/verify", {
          method: "POST",
          body: {
            email: state.regOtpPending.corp_email,
            code: document.getElementById("regOtpInput").value.trim(),
          },
        });
        state.user = res.user;
        state.regOtpPending = null;
        prefillOfferFromUser();
        closeModal();
        syncNavUI();
        await loadMyTrips();
        await loadRides();
        renderMain();
        toast(res.message, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }
}

/* Ride Detail + Booking (with Near-Pickup Penalty Agreement) + Commuter Chat Modal */
async function openRideDetailModal(rideId) {
  try {
    const data = await api(`/api/rides/${rideId}`);
    const r = data.ride;
    const isDriver = state.user && state.user.id === r.driver_id;
    const myBooking = r.my_booking;
    const hasCoords = r.start_lat != null && r.start_lng != null;

    openModal(`
      <div class="modal-header">
        <div>
          <h2 class="modal-title">${esc(r.start_location_text)} → ${esc(r.dest_location_text)}</h2>
          <div style="font-size:0.8rem;color:var(--text-light);">${esc(formatDateFriendly(r.ride_date))} · ${esc(formatTime12(r.departure_time))} · ${esc(r.distance_km)} km (~${esc(r.est_minutes)} min)</div>
        </div>
        <button class="icon-close" data-close-modal aria-label="Close">✕</button>
      </div>

      <!-- Driver Info -->
      <div class="card" style="padding:14px;background:var(--surface-soft);margin-bottom:14px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
          <div class="driver-info">
            <span class="avatar avatar-lg" style="background:${esc(r.driver.avatar_color)}">${esc(r.driver.initials)}</span>
            <div>
              <div class="driver-name">
                <span>${esc(r.driver.full_name)}</span>
                ${shieldBadgeHtml(r.driver)}
              </div>
              <div class="driver-sub">${r.vehicle_type === "bike" ? "🏍️" : "🚗"} ${esc(r.vehicle_model)} · <strong>${esc(r.vehicle_number)}</strong></div>
            </div>
          </div>
          <div style="text-align:right;">
            <div class="ride-price">${Number(r.price_per_seat) === 0 ? "FREE" : `₹${esc(r.price_per_seat)}`}</div>
            <span class="ride-price-sub">${esc(r.available_seats)} of ${esc(r.total_seats)} left</span>
          </div>
        </div>
        ${data.driver_phone ? `<div style="margin-top:10px;padding-top:8px;border-top:1px solid var(--border);font-size:0.84rem;color:var(--primary);font-weight:700;">📞 Driver Contact: ${esc(data.driver_phone)}</div>` : ""}
        ${r.notes ? `<div style="margin-top:8px;font-size:0.84rem;color:var(--text-muted);">📝 ${esc(r.notes)}</div>` : ""}
      </div>

      <!-- Driver Fixed Pickup + Penalty Policy -->
      <div class="pickup-callout" style="margin-bottom:14px;">
        <strong>📍 Driver's Fixed Starting Point (Zero Detours)</strong>
        <div><strong>Start:</strong> ${esc(r.start_location_text)}</div>
        <div><strong>Dropping Location:</strong> ${esc(r.dest_location_text)}</div>
        <div style="font-size:0.78rem;color:#991b1b;font-weight:700;">
          ⚖️ Penalty Rule: Once the driver reaches near/at this pickup point, cancelling late or not showing up within ${esc(r.max_wait_mins)} mins triggers a <strong>₹${esc(r.penalty_inr)} penalty</strong>.
        </div>
        ${
          hasCoords
            ? `<div class="chip-row" style="margin-top:4px;">
                 <a class="btn btn-secondary btn-sm" target="_blank" rel="noopener noreferrer" href="https://www.openstreetmap.org/?mlat=${encodeURIComponent(r.start_lat)}&mlon=${encodeURIComponent(r.start_lng)}#map=16/${encodeURIComponent(r.start_lat)}/${encodeURIComponent(r.start_lng)}">🗺️ OpenStreetMap (Free)</a>
                 <a class="btn btn-secondary btn-sm" target="_blank" rel="noopener noreferrer" href="https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(r.start_lat)},${encodeURIComponent(r.start_lng)}">🧭 Navigate to Pickup</a>
               </div>`
            : ""
        }
      </div>

      <!-- Booking Area -->
      ${
        !state.user
          ? `
        <div class="alert alert-warn" style="margin-bottom:14px;">
          <div>Sign in to book this ride.</div>
          <button class="btn btn-primary btn-sm" id="modalLoginBtn">User Login</button>
        </div>`
          : isDriver
          ? `<div class="alert alert-success" style="margin-bottom:14px;">You are hosting this ride. Manage arrival &amp; requests in <strong>My Rides</strong> or chat below.</div>`
          : myBooking
          ? `<div class="alert alert-success" style="margin-bottom:14px;"><div>Your seat status: <strong>${esc(myBooking.status.toUpperCase())}</strong> (${esc(myBooking.seats)} seat)</div></div>`
          : state.user.unpaid_penalty_inr > 0
          ? `<div class="alert alert-danger" style="margin-bottom:14px;">
               <div>You have ₹${esc(state.user.unpaid_penalty_inr)} in unpaid no-show/late-cancel penalty. Pay it in Profile to unlock booking.</div>
               <button class="btn btn-primary btn-sm" id="modalPayPenBtn">Go to Profile</button>
             </div>`
          : r.status === "active" && r.available_seats > 0
          ? `
        <form id="bookSeatForm" class="card form-grid" style="padding:14px;margin-bottom:14px;">
          <div class="form-grid-2">
            <div class="field">
              <label for="bookSeats">Seats</label>
              <select id="bookSeats" class="select">
                ${Array.from({ length: Math.min(3, r.available_seats) }, (_, i) => i + 1)
                  .map((n) => `<option value="${n}">${n} Seat${n > 1 ? "s" : ""} (${n * r.price_per_seat === 0 ? "FREE" : `₹${n * r.price_per_seat}`})</option>`)
                  .join("")}
              </select>
            </div>
            <div class="field">
              <label for="bookNote">Arrival Note (Optional)</label>
              <input id="bookNote" class="input" placeholder="Reaching 5 mins early" />
            </div>
          </div>
          <label style="display:flex;align-items:flex-start;gap:8px;font-size:0.82rem;color:var(--text-muted);cursor:pointer;">
            <input type="checkbox" id="bookAgreePickup" required style="margin-top:3px;" />
            <span>I will go directly to the driver's starting point on time, and I agree to pay a <strong>₹${esc(r.penalty_inr)} penalty</strong> if I cancel late or no-show after the driver reaches near pickup.</span>
          </label>
          <button type="submit" class="btn btn-primary btn-block">
            ${r.instant_book ? "⚡ Instant Book Seat (0% Fee)" : "Request Seat from Driver (0% Fee)"}
          </button>
        </form>`
          : `<div class="alert alert-danger" style="margin-bottom:14px;">No seats currently available on this ride.</div>`
      }

      ${
        data.can_chat
          ? `
        <div>
          <div style="font-size:0.75rem;font-weight:800;color:var(--text-muted);text-transform:uppercase;margin-bottom:6px;">💬 Commuter Ride Chat</div>
          <div class="chat-box" id="rideChatBox">
            ${
              data.messages.length
                ? data.messages
                    .map(
                      (m) => `
                <div class="chat-msg ${m.sender_id === state.user?.id ? "mine" : ""}">
                  <div class="chat-meta">${esc(m.sender_name)} · ✓ ${esc(m.sender_company)}</div>
                  <div class="chat-text">${esc(m.message)}</div>
                </div>`
                    )
                    .join("")
                : `<div style="font-size:0.82rem;color:var(--text-light);text-align:center;padding:10px;">Coordinate pickup time and exact spot here.</div>`
            }
          </div>
          <form id="rideChatForm" class="chat-form">
            <input id="rideChatInput" class="input" placeholder="Message driver or co-commuters..." required />
            <button type="submit" class="btn btn-primary btn-sm">Send</button>
          </form>
        </div>`
          : ""
      }
    `);

    const modalLogin = document.getElementById("modalLoginBtn");
    if (modalLogin) modalLogin.addEventListener("click", () => openAuthModal("register"));

    const modalPayPen = document.getElementById("modalPayPenBtn");
    if (modalPayPen) {
      modalPayPen.addEventListener("click", () => {
        closeModal();
        switchTab("profile");
      });
    }

    const bookForm = document.getElementById("bookSeatForm");
    if (bookForm) {
      bookForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const res = await api(`/api/rides/${rideId}/book`, {
            method: "POST",
            body: {
              seats: Number(document.getElementById("bookSeats").value),
              pickup_note: document.getElementById("bookNote").value.trim(),
              agrees_pickup_on_time: document.getElementById("bookAgreePickup").checked,
            },
          });
          toast(res.message, "success");
          await loadMyTrips();
          await loadRides();
          await openRideDetailModal(rideId);
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }

    const chatForm = document.getElementById("rideChatForm");
    if (chatForm) {
      const box = document.getElementById("rideChatBox");
      box.scrollTop = box.scrollHeight;
      chatForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const input = document.getElementById("rideChatInput");
        const message = input.value.trim();
        if (!message) return;
        try {
          await api(`/api/rides/${rideId}/messages`, { method: "POST", body: { message } });
          input.value = "";
          await openRideDetailModal(rideId);
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

/* Rating Modal */
function openRatingModal(rideId, targetId, targetName) {
  openModal(`
    <div class="modal-header">
      <h2 class="modal-title">Rate ${esc(targetName)}</h2>
      <button class="icon-close" data-close-modal aria-label="Close">✕</button>
    </div>
    <form id="rateForm" class="form-grid">
      <div class="field">
        <label for="rateStars">Commute Rating</label>
        <select id="rateStars" class="select">
          <option value="5">★★★★★ — Punctual &amp; Smooth Ride</option>
          <option value="4">★★★★☆ — Good Experience</option>
          <option value="3">★★★☆☆ — Average</option>
          <option value="2">★★☆☆☆ — Needs Improvement</option>
          <option value="1">★☆☆☆☆ — Poor Experience</option>
        </select>
      </div>
      <div class="field">
        <label for="rateComment">Feedback (Optional)</label>
        <textarea id="rateComment" class="textarea" placeholder="On-time pickup, safe driving..."></textarea>
      </div>
      <button type="submit" class="btn btn-primary btn-block">Submit Rating</button>
    </form>
  `);
  document.getElementById("rateForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api(`/api/rides/${rideId}/review`, {
        method: "POST",
        body: {
          reviewee_id: targetId,
          rating: Number(document.getElementById("rateStars").value),
          comment: document.getElementById("rateComment").value.trim(),
        },
      });
      closeModal();
      toast("Rating submitted!", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

/* Founder Coffee / Server Fund Modal */
async function openCoffeeModal() {
  try {
    const info = await api("/api/support");
    const pct = Math.min(100, Math.round((info.total_raised_inr / info.monthly_server_goal_inr) * 100));
    openModal(`
      <div class="modal-header">
        <h2 class="modal-title">☕ Support HydRide Servers (0% Commission)</h2>
        <button class="icon-close" data-close-modal aria-label="Close">✕</button>
      </div>
      <div class="alert alert-success" style="margin-bottom:14px;">
        <div><strong>0% Commission Promise:</strong> HydRide takes ₹0 from rides. Contribute a cup of coffee only if you'd like to help cover server hosting!</div>
      </div>
      <div class="card" style="padding:14px;margin-bottom:14px;background:var(--surface-soft);">
        <div style="display:flex;justify-content:space-between;font-size:0.86rem;font-weight:700;">
          <span>Monthly Server Maintenance Fund</span>
          <span>₹${esc(info.total_raised_inr)} / ₹${esc(info.monthly_server_goal_inr)}</span>
        </div>
        <div class="coffee-progress-track"><div class="coffee-progress-fill" style="width:${pct}%"></div></div>
        <div style="font-size:0.76rem;color:var(--text-light);">${esc(info.supporters_count)} supporters</div>
      </div>
      <form id="coffeeForm" class="form-grid">
        <div class="field">
          <label>Optional Support Amount</label>
          <div class="chip-row">
            <button type="button" class="chip" data-coffee-amt="20">☕ ₹20 Chai</button>
            <button type="button" class="chip active" data-coffee-amt="50">☕ ₹50 Coffee</button>
            <button type="button" class="chip" data-coffee-amt="100">🧋 ₹100 Cold Coffee</button>
            <button type="button" class="chip" data-coffee-amt="200">💚 ₹200 Server Hero</button>
          </div>
        </div>
        <div class="form-grid-2">
          <div class="field"><label for="coffeeAmt">Amount (₹)</label><input id="coffeeAmt" type="number" min="10" max="5000" class="input" value="50" required /></div>
          <div class="field"><label for="coffeeName">Name (Optional)</label><input id="coffeeName" class="input" value="${esc(state.user?.full_name || "")}" placeholder="Commuter" /></div>
        </div>
        <div class="field"><label for="coffeeMsg">Note (Optional)</label><input id="coffeeMsg" class="input" placeholder="Keep HydRide free!" /></div>
        <button type="submit" class="btn btn-primary btn-block">☕ Support Server Fund</button>
      </form>
    `);
    document.querySelectorAll("[data-coffee-amt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("[data-coffee-amt]").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById("coffeeAmt").value = btn.getAttribute("data-coffee-amt");
      });
    });
    document.getElementById("coffeeForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/support/coffee", {
          method: "POST",
          body: {
            amount_inr: Number(document.getElementById("coffeeAmt").value),
            supporter_name: document.getElementById("coffeeName").value.trim(),
            message: document.getElementById("coffeeMsg").value.trim(),
          },
        });
        toast(res.message, "success");
        await openCoffeeModal();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ---------------- Init ---------------- */
function initApp() {
  document.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.getAttribute("data-tab")));
  });
  document.getElementById("brandHomeBtn").addEventListener("click", () => switchTab("find"));
  const coffeeBtn = document.getElementById("topbarCoffeeBtn");
  if (coffeeBtn) coffeeBtn.addEventListener("click", openCoffeeModal);

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  bootstrap().catch((err) => {
    toast(`Failed to load HydRide: ${err.message}`, "error");
  });
}

initApp();

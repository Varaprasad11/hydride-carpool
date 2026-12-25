/**
 * Live Dynamic Route Map (SVG projection of Current Location -> Dropping Location & Active Rides)
 * Zero Google Maps API fees — works completely offline or with free OpenStreetMap coordinates.
 */

const BOUNDS = {
  minLat: 17.22,
  maxLat: 17.56,
  minLng: 78.28,
  maxLng: 78.60,
};

const W = 440;
const H = 300;
const PAD = 30;

export function projectCoord(lat, lng) {
  const clampedLat = Math.max(BOUNDS.minLat, Math.min(BOUNDS.maxLat, Number(lat)));
  const clampedLng = Math.max(BOUNDS.minLng, Math.min(BOUNDS.maxLng, Number(lng)));
  const x = PAD + ((clampedLng - BOUNDS.minLng) / (BOUNDS.maxLng - BOUNDS.minLng)) * (W - PAD * 2);
  const y = PAD + ((BOUNDS.maxLat - clampedLat) / (BOUNDS.maxLat - BOUNDS.minLat)) * (H - PAD * 2);
  return { x: Math.round(x * 10) / 10, y: Math.round(y * 10) / 10 };
}

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function shortLabel(txt) {
  if (!txt) return "";
  const first = txt.split(",")[0].trim();
  return first.length > 22 ? first.slice(0, 21) + "…" : first;
}

export function renderLiveRouteMap(container, { start = null, drop = null, rides = [] }) {
  if (!container) return;

  const lake = projectCoord(17.424, 78.474);
  const orrPts = [
    projectCoord(17.52, 78.31),
    projectCoord(17.545, 78.42),
    projectCoord(17.47, 78.565),
    projectCoord(17.345, 78.565),
    projectCoord(17.335, 78.41),
    projectCoord(17.385, 78.315),
  ]
    .map((p) => `${p.x},${p.y}`)
    .join(" ");

  // Plot existing active rides softly
  const rideLines = (rides || [])
    .filter((r) => r.start_lat != null && r.start_lng != null && r.dest_lat != null && r.dest_lng != null)
    .slice(0, 12)
    .map((r) => {
      const p1 = projectCoord(r.start_lat, r.start_lng);
      const p2 = projectCoord(r.dest_lat, r.dest_lng);
      return `
        <line x1="${p1.x}" y1="${p1.y}" x2="${p2.x}" y2="${p2.y}" stroke="#0f766e" stroke-width="2" stroke-opacity="0.28" stroke-linecap="round" />
        <circle cx="${p1.x}" cy="${p1.y}" r="3.5" fill="#0f766e" fill-opacity="0.45" />
        <circle cx="${p2.x}" cy="${p2.y}" r="3.5" fill="#f59e0b" fill-opacity="0.55" />
      `;
    })
    .join("");

  // Plot active user's Current Location -> Dropping Location prominently
  const hasStart = start && start.lat != null && start.lng != null;
  const hasDrop = drop && drop.lat != null && drop.lng != null;
  const pStart = hasStart ? projectCoord(start.lat, start.lng) : null;
  const pDrop = hasDrop ? projectCoord(drop.lat, drop.lng) : null;

  let activeRouteSvg = "";
  if (pStart && pDrop) {
    const mx = (pStart.x + pDrop.x) / 2;
    const my = (pStart.y + pDrop.y) / 2 - 18;
    activeRouteSvg += `
      <path d="M ${pStart.x} ${pStart.y} Q ${mx} ${my} ${pDrop.x} ${pDrop.y}" fill="none" stroke="#0f766e" stroke-width="7" stroke-opacity="0.18" stroke-linecap="round" />
      <path d="M ${pStart.x} ${pStart.y} Q ${mx} ${my} ${pDrop.x} ${pDrop.y}" fill="none" stroke="#0f766e" stroke-width="3" stroke-dasharray="6 4" stroke-linecap="round" />
    `;
  }

  if (pStart) {
    const ly = pStart.y < 36 ? pStart.y + 18 : pStart.y - 11;
    activeRouteSvg += `
      <circle cx="${pStart.x}" cy="${pStart.y}" r="12" fill="#0f766e" fill-opacity="0.2" />
      <circle cx="${pStart.x}" cy="${pStart.y}" r="6.5" fill="#0f766e" stroke="#ffffff" stroke-width="2" />
      <text x="${pStart.x}" y="${ly}" text-anchor="middle" font-size="9.5" font-weight="800" fill="#0f172a" paint-order="stroke" stroke="#ffffff" stroke-width="3">📍 ${esc(shortLabel(start.label || "Current Location"))}</text>
    `;
  }

  if (pDrop) {
    const ly = pDrop.y < 36 ? pDrop.y + 18 : pDrop.y - 11;
    activeRouteSvg += `
      <circle cx="${pDrop.x}" cy="${pDrop.y}" r="12" fill="#f59e0b" fill-opacity="0.22" />
      <circle cx="${pDrop.x}" cy="${pDrop.y}" r="6.5" fill="#f59e0b" stroke="#ffffff" stroke-width="2" />
      <text x="${pDrop.x}" y="${ly}" text-anchor="middle" font-size="9.5" font-weight="800" fill="#92400e" paint-order="stroke" stroke="#ffffff" stroke-width="3">🏁 ${esc(shortLabel(drop.label || "Dropping Location"))}</text>
    `;
  }

  const dropBanner =
    drop?.label || start?.label
      ? `
    <div style="margin-top:10px;padding:10px 12px;border-radius:12px;background:var(--surface-soft);border:1px solid var(--border);display:flex;flex-direction:column;gap:6px;font-size:0.82rem;">
      <div><strong style="color:var(--primary);">📍 Current / Start:</strong> ${esc(start?.label || "Not set yet — click Use GPS or type")}</div>
      <div><strong style="color:#b45309;">🏁 Dropping Location:</strong> ${esc(drop?.label || "Type dropping location to see it live")}</div>
    </div>`
      : `
    <div style="margin-top:10px;padding:10px 12px;border-radius:12px;background:var(--surface-soft);border:1px dashed var(--border-strong);font-size:0.8rem;color:var(--text-muted);text-align:center;">
      Use <strong>Current Location</strong> and enter a <strong>Dropping Location</strong> to visualize your route live here.
    </div>`;

  container.innerHTML = `
    <div class="hyd-map-wrap">
      <svg class="hyd-map-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Live Route Map">
        <g stroke="#cbd5e1" stroke-opacity="0.28" stroke-width="1">
          <line x1="0" y1="75" x2="${W}" y2="75" />
          <line x1="0" y1="150" x2="${W}" y2="150" />
          <line x1="0" y1="225" x2="${W}" y2="225" />
          <line x1="110" y1="0" x2="110" y2="${H}" />
          <line x1="220" y1="0" x2="220" y2="${H}" />
          <line x1="330" y1="0" x2="330" y2="${H}" />
        </g>
        <polygon points="${orrPts}" fill="none" stroke="#94a3b8" stroke-width="1.5" stroke-dasharray="4 5" stroke-opacity="0.55" />
        <text x="58" y="274" font-size="8.5" font-weight="700" fill="#64748b" letter-spacing="0.06em">HYDERABAD ORR</text>
        <ellipse cx="${lake.x}" cy="${lake.y}" rx="14" ry="10" fill="#bae6fd" stroke="#38bdf8" stroke-width="1" opacity="0.75" />
        <text x="${lake.x}" y="${lake.y + 18}" text-anchor="middle" font-size="7.5" font-weight="600" fill="#0284c7">Hussain Sagar</text>
        ${rideLines}
        ${activeRouteSvg}
      </svg>
    </div>
    ${dropBanner}
    <div class="map-legend">
      <span class="legend-item"><span class="legend-swatch" style="background:#0f766e"></span>Current / Start</span>
      <span class="legend-item"><span class="legend-swatch" style="background:#f59e0b"></span>Dropping Location</span>
      <span class="legend-item">₹0 Free Open Map</span>
    </div>
  `;
}

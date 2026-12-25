"""Location distance/fare math, free geocoding helpers, and strict corporate email validation."""

import json
import math
import re
import urllib.parse
import urllib.request

# Strictly blocked personal / consumer email providers
PERSONAL_EMAIL_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "yahoo.in",
    "yahoo.co.in",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "msn.com",
    "icloud.com",
    "me.com",
    "rediffmail.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
    "gmx.com",
    "mail.com",
    "yandex.com",
    "zoho.com",
    "pm.me",
    "fastmail.com",
    "tutanota.com",
}

KNOWN_COMPANIES = {
    "microsoft.com": "Microsoft India",
    "amazon.com": "Amazon",
    "google.com": "Google",
    "tcs.com": "TCS",
    "infosys.com": "Infosys",
    "wipro.com": "Wipro",
    "deloitte.com": "Deloitte",
    "accenture.com": "Accenture",
    "cognizant.com": "Cognizant",
    "techmahindra.com": "Tech Mahindra",
    "capgemini.com": "Capgemini",
    "qualcomm.com": "Qualcomm",
    "oracle.com": "Oracle",
    "servicenow.com": "ServiceNow",
    "novartis.com": "Novartis",
    "drreddys.com": "Dr. Reddy's",
    "hsbc.co.in": "HSBC",
    "hsbc.com": "HSBC",
    "jpmorgan.com": "JPMorgan Chase",
    "jpmchase.com": "JPMorgan Chase",
    "gs.com": "Goldman Sachs",
    "hcltech.com": "HCLTech",
    "hcl.com": "HCLTech",
    "epam.com": "EPAM Systems",
    "salesforce.com": "Salesforce",
    "meta.com": "Meta",
    "uber.com": "Uber",
    "swiggy.in": "Swiggy",
    "wellsfargo.com": "Wells Fargo",
    "amd.com": "AMD",
    "apple.com": "Apple",
    "nvidia.com": "NVIDIA",
    "ibm.com": "IBM",
    "cisco.com": "Cisco",
    "sap.com": "SAP",
    "pega.com": "Pegasystems",
    "verizon.com": "Verizon",
    "optum.com": "Optum",
    "uhg.com": "UnitedHealth Group",
    "cyient.com": "Cyient",
    "virtusa.com": "Virtusa",
    "mphasis.com": "Mphasis",
    "ltimindtree.com": "LTIMindtree",
    "persistent.com": "Persistent Systems",
    "hexaware.com": "Hexaware",
    "broadridge.com": "Broadridge",
    "factset.com": "FactSet",
    "adp.com": "ADP",
    "ea.com": "Electronic Arts",
    "micron.com": "Micron",
    "honeywell.com": "Honeywell",
    "boeing.com": "Boeing",
    "isb.edu": "ISB Hyderabad",
    "iiit.ac.in": "IIIT Hyderabad",
    "iith.ac.in": "IIT Hyderabad",
}

# Offline fallback geocoding reference for instant local suggestions when OpenStreetMap is unreachable
HYD_PLACE_HINTS = [
    {"label": "HITEC City, Cyber Towers, Hyderabad", "lat": 17.4483, "lng": 78.3808},
    {"label": "Mindspace IT Park, Madhapur, Hyderabad", "lat": 17.4435, "lng": 78.3772},
    {"label": "Gachibowli, DLF Cyber City, Hyderabad", "lat": 17.4401, "lng": 78.3489},
    {"label": "Financial District, Waverock, Hyderabad", "lat": 17.4195, "lng": 78.3418},
    {"label": "Nanakramguda, Hyderabad", "lat": 17.4167, "lng": 78.3474},
    {"label": "Madhapur, Ayyappa Society, Hyderabad", "lat": 17.4486, "lng": 78.3908},
    {"label": "Kondapur, AMB Mall, Hyderabad", "lat": 17.4600, "lng": 78.3658},
    {"label": "Miyapur Metro Station, Hyderabad", "lat": 17.4969, "lng": 78.3548},
    {"label": "Kukatpally (KPHB), JNTU, Hyderabad", "lat": 17.4933, "lng": 78.3996},
    {"label": "Bachupally Cross Road, Hyderabad", "lat": 17.5350, "lng": 78.3840},
    {"label": "Nallagandla / Lingampally, Hyderabad", "lat": 17.4685, "lng": 78.3130},
    {"label": "Kokapet / Neopolis, Hyderabad", "lat": 17.3920, "lng": 78.3340},
    {"label": "Manikonda, Lanco Hills, Hyderabad", "lat": 17.4058, "lng": 78.3792},
    {"label": "Jubilee Hills Checkpost, Hyderabad", "lat": 17.4319, "lng": 78.4073},
    {"label": "Banjara Hills, Road No. 12, Hyderabad", "lat": 17.4156, "lng": 78.4347},
    {"label": "Ameerpet Metro Interchange, Hyderabad", "lat": 17.4375, "lng": 78.4483},
    {"label": "Begumpet, Prakash Nagar, Hyderabad", "lat": 17.4447, "lng": 78.4664},
    {"label": "Secunderabad Railway Station / Paradise", "lat": 17.4399, "lng": 78.4983},
    {"label": "Mehdipatnam, PVNR Expressway, Hyderabad", "lat": 17.3950, "lng": 78.4312},
    {"label": "Tolichowki, Shaikpet, Hyderabad", "lat": 17.4018, "lng": 78.4144},
    {"label": "Uppal Ring Road Metro, Hyderabad", "lat": 17.4018, "lng": 78.5602},
    {"label": "LB Nagar Circle Metro, Hyderabad", "lat": 17.3457, "lng": 78.5522},
    {"label": "RGIA Shamshabad Airport, Hyderabad", "lat": 17.2403, "lng": 78.4294},
    {"label": "Raidurg Metro Station, Hyderabad", "lat": 17.4422, "lng": 78.3775},
]

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})$")


def validate_corporate_email(email: str):
    """Strictly allow only official company/organization emails; block gmail.com & personal providers."""
    cleaned = (email or "").strip().lower()
    m = EMAIL_RE.match(cleaned)
    if not m:
        return False, "Please enter a valid official company email address.", None
    domain = m.group(1)
    if domain in PERSONAL_EMAIL_DOMAINS:
        return (
            False,
            f"Personal email @{domain} is not allowed on HydRide. Only official company email IDs (e.g., name@tcs.com, name@microsoft.com) are permitted.",
            None,
        )
    if domain in KNOWN_COMPANIES:
        return True, None, KNOWN_COMPANIES[domain]
    base = domain.split(".")[0].replace("-", " ").replace("_", " ").strip()
    if len(base) < 2:
        return False, "Please enter a valid official company email domain.", None
    company = base.upper() if len(base) <= 3 else base.title()
    return True, None, company


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance in km between two lat/lng coordinates."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_ride_metrics(
    start_lat=None,
    start_lng=None,
    dest_lat=None,
    dest_lng=None,
    vehicle_type: str = "car",
):
    """Compute distance, peak-hour commute time, fair cost-share (₹0 free allowed), and CO2 saved."""
    if None not in (start_lat, start_lng, dest_lat, dest_lng):
        raw = haversine_km(float(start_lat), float(start_lng), float(dest_lat), float(dest_lng))
        dist_km = round(max(1.5, raw * 1.28), 1)
    else:
        dist_km = 10.0

    avg_speed = 26.0 if vehicle_type == "bike" else 21.0
    est_minutes = int(round(max(10, (dist_km / avg_speed) * 60)))
    rate = 3.0 if vehicle_type == "bike" else 5.0
    suggested_price = int(round((dist_km * rate) / 5.0) * 5)
    min_price = 0
    max_price = 150 if vehicle_type == "bike" else 250
    suggested_price = max(15, min(max_price, suggested_price))
    co2_kg = round(dist_km * (0.08 if vehicle_type == "bike" else 0.17), 2)
    return {
        "distance_km": dist_km,
        "est_minutes": est_minutes,
        "suggested_price": suggested_price,
        "min_price": min_price,
        "max_price": max_price,
        "co2_saved_kg": co2_kg,
    }


def search_places(query_text: str, limit: int = 6):
    """
    Search locations dynamically as user types a dropping or pickup location.
    Uses local instant Hyderabad matching + free OpenStreetMap Nominatim (no API key / ₹0 cost).
    """
    q = (query_text or "").strip().lower()
    if len(q) < 2:
        return []

    matches = []
    seen = set()
    # 1. Instant local Hyderabad prefix/substring matches
    for p in HYD_PLACE_HINTS:
        if q in p["label"].lower():
            matches.append(dict(p))
            seen.add(p["label"].lower())

    # 2. Live free OpenStreetMap Nominatim lookup (gracefully skipped if offline/sandboxed)
    if len(matches) < limit:
        try:
            params = urllib.parse.urlencode(
                {
                    "q": f"{query_text}, Hyderabad, Telangana, India",
                    "format": "json",
                    "limit": str(limit),
                    "addressdetails": "0",
                }
            )
            req = urllib.request.Request(
                f"https://nominatim.openstreetmap.org/search?{params}",
                headers={"User-Agent": "HydRide-Carpool-PWA/1.0"},
            )
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                items = json.loads(resp.read().decode("utf-8"))
                for item in items:
                    lbl = (item.get("display_name") or "").strip()
                    short_lbl = ", ".join(lbl.split(",")[:3]).strip()
                    if short_lbl and short_lbl.lower() not in seen:
                        matches.append(
                            {
                                "label": short_lbl,
                                "lat": round(float(item["lat"]), 5),
                                "lng": round(float(item["lon"]), 5),
                            }
                        )
                        seen.add(short_lbl.lower())
        except Exception:
            pass

    return matches[:limit]


def reverse_geocode_hint(lat: float, lng: float) -> str:
    """Return a readable current-location label from GPS coordinates (free)."""
    best = None
    best_d = 999.0
    for p in HYD_PLACE_HINTS:
        d = haversine_km(lat, lng, p["lat"], p["lng"])
        if d < best_d:
            best_d = d
            best = p
    if best and best_d <= 6.0:
        return f"Current Location near {best['label'].split(',')[0]} ({lat:.4f}, {lng:.4f})"
    return f"Current GPS Location ({lat:.4f}, {lng:.4f})"


STOP_WORDS = {
    "current",
    "location",
    "near",
    "gps",
    "hyderabad",
    "telangana",
    "india",
    "road",
    "main",
    "metro",
    "station",
    "circle",
    "gate",
    "phase",
    "block",
}


def _loc_tokens(text: str):
    return [
        t
        for t in re.split(r"[\s,()\-/]+", (text or "").lower())
        if len(t) >= 3 and not t.replace(".", "", 1).isdigit() and t not in STOP_WORDS
    ]


def match_ride_locations(ride: dict, q_pickup: str, q_drop: str, q_lat=None, q_lng=None):
    """
    Match a ride by free-text pickup/dropping location and optional GPS proximity.
    Returns (matched: bool, score: int, match_label: str).
    """
    start_txt = (ride.get("start_location_text") or "").lower()
    dest_txt = (ride.get("dest_location_text") or "").lower()
    qp = (q_pickup or "").strip().lower()
    qd = (q_drop or "").strip().lower()

    if not qp and not qd and q_lat is None:
        return True, 100, "Active Ride"

    score = 100
    labels = []

    if qd:
        tokens = _loc_tokens(qd)
        if qd in dest_txt or (tokens and any(t in dest_txt for t in tokens)):
            labels.append("Drop Match")
        else:
            return False, 0, ""

    if qp:
        tokens = _loc_tokens(qp)
        if qp in start_txt or (tokens and any(t in start_txt for t in tokens)):
            labels.append("Pickup Match")
        elif q_lat is not None and q_lng is not None and ride.get("start_lat") is not None:
            d = haversine_km(float(q_lat), float(q_lng), float(ride["start_lat"]), float(ride["start_lng"]))
            if d <= 6.0:
                score = int(max(55, 95 - d * 6))
                labels.append(f"Start ~{round(d, 1)} km away")
            else:
                return False, 0, ""
        else:
            return False, 0, ""
    elif q_lat is not None and q_lng is not None and ride.get("start_lat") is not None:
        d = haversine_km(float(q_lat), float(q_lng), float(ride["start_lat"]), float(ride["start_lng"]))
        if d <= 12.0:
            score = int(max(50, 98 - d * 3))
            labels.append(f"Start ~{round(d, 1)} km from you")

    return True, score, " · ".join(labels) if labels else "Route Match"

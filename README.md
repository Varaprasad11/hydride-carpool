# HydRide — Zero-Commission Hyderabad Verified Carpool PWA

**HydRide** is a **0% commission**, mobile-first Progressive Web App (PWA) built to help daily commuters in Hyderabad beat traffic together.

## Key Features
- **Strict Official Company Email + 6-Digit OTP Verification:** Blocks `gmail.com`, `yahoo.com`, `outlook.com`, and all consumer email domains. Only verified organization email IDs can register and log in.
- **Current Location → Dropping Location (Live Visibility):** Free browser GPS capture + live dropping location autocomplete (OpenStreetMap Nominatim + local Hyderabad fallback) and live route preview map — **₹0 Google Maps API cost**.
- **Interactive Calendar Date Picker:** 1-tap Today / Tomorrow / Month Calendar picker on both Find Ride and Offer Ride.
- **Driver-First Fixed Start Point & Mandatory Vehicle Registration:** Anyone offering a ride must register their vehicle plate (`TG`/`TS`) and Driving License first. Riders come directly to the driver's fixed starting point so drivers never waste time on detours.
- **Reasonable Non-Commercial Cost Sharing (`₹0 Free` to Fair Cap):** 0% founder commission, with an optional **☕ Server Coffee Fund** modal for voluntary server maintenance support.
- **Near-Pickup Arrival & No-Show / Late-Cancel Penalty:** Once a driver marks *Near / At Pickup Location*, cancelling late or not showing up applies a penalty that must be settled before booking future rides.
- **Play Store Ready (TWA / PWABuilder):** Includes `192×192` & `512×512` PNG icons, `manifest.json`, Service Worker (`sw.js`), `/privacy` Policy page, permanent Account Deletion, and `/.well-known/assetlinks.json`.

## Run Locally (Zero Dependencies — Python 3 + SQLite3)
```bash
python app.py
```
Open `http://127.0.0.1:8080`.

## Free Cloud Deployment (Render.com)
1. Connect this GitHub repo to [Render.com](https://render.com) → **New → Blueprint** (uses `render.yaml`).
2. Optional: Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` environment variables (e.g., free Brevo/Resend SMTP) to send real company email OTPs.
3. Paste your live `https://...onrender.com` URL into [PWABuilder](https://www.pwabuilder.com/) → **Package For Stores → Android** to generate your Google Play Store `.aab` bundle.

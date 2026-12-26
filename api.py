"""REST API handlers for HydRide (Company-Email OTP Only, Current->Drop Locations, Arrival Penalties)."""

import json
import os
import re
import secrets
import smtplib
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from auth import (
    create_session,
    delete_session,
    get_session_user,
    hash_password,
    now_iso,
    serialize_user,
    verify_password,
)
from db import get_conn
from hyd_data import (
    EMAIL_RE,
    PERSONAL_EMAIL_DOMAINS,
    estimate_ride_metrics,
    match_ride_locations,
    reverse_geocode_hint,
    search_places,
    validate_corporate_email,
)

PLATE_RE = re.compile(r"^[A-Z]{2}\s?\d{1,2}\s?[A-Z]{1,3}\s?\d{3,4}$")
AVATAR_COLORS = ["#0F766E", "#0369A1", "#7C3AED", "#B45309", "#059669", "#BE185D", "#1D4ED8"]


def _admin_support_email() -> str:
    return (os.environ.get("ADMIN_SUPPORT_EMAIL") or "mythology025@gmail.com").strip()


def _is_admin_email(email: str) -> bool:
    admins = {
        e.strip().lower()
        for e in (os.environ.get("ADMIN_EMAILS") or "mythology025@gmail.com").split(",")
        if e.strip()
    }
    return (email or "").strip().lower() in admins


def _send_email_mandatory(to_email: str, subject: str, body_text: str):
    """
    Send verification email over HTTPS (port 443 — works on Render Free Tier!) or SMTP.
    Supported methods (checked in order):
      1. EMAIL_WEBHOOK_URL (+ optional EMAIL_WEBHOOK_SECRET) — e.g. free Google Apps Script Gmail relay
      2. BREVO_API_KEY (+ SMTP_FROM) — Brevo REST API over HTTPS 443
      3. RESEND_API_KEY (+ SMTP_FROM) — Resend REST API over HTTPS 443
      4. SMTP_HOST / SMTP_USER / SMTP_PASS — standard SMTP (ports 587/465, requires paid Render or VPS)
    """
    sender_email = (os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER") or _admin_support_email()).strip()

    # 1. Free Gmail / Custom HTTPS Webhook Relay (Google Apps Script over port 443)
    webhook_url = os.environ.get("EMAIL_WEBHOOK_URL", "").strip()
    if webhook_url:
        payload = {
            "to": to_email,
            "subject": subject,
            "body": body_text,
            "secret": os.environ.get("EMAIL_WEBHOOK_SECRET", "").strip(),
        }
        req = urllib.request.Request(
            webhook_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "HydRide/1.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                if resp.status >= 400:
                    raise APIError(502, f"Email relay returned HTTP {resp.status}", "EMAIL_SEND_FAILED")
                txt = resp.read().decode("utf-8", "replace")
                if '"error"' in txt.lower():
                    raise APIError(502, f"Email relay error: {txt[:160]}", "EMAIL_SEND_FAILED")
                return
        except APIError:
            raise
        except Exception as exc:
            raise APIError(502, f"Failed to send OTP email via Gmail HTTPS relay: {exc}", "EMAIL_SEND_FAILED")

    # 2. Brevo Transactional Email REST API (HTTPS port 443)
    brevo_key = os.environ.get("BREVO_API_KEY", "").strip()
    if brevo_key:
        payload = {
            "sender": {"name": "HydRide Carpool", "email": sender_email},
            "to": [{"email": to_email}],
            "subject": subject,
            "textContent": body_text,
        }
        req = urllib.request.Request(
            "https://api.brevo.com/v3/smtp/email",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "accept": "application/json",
                "api-key": brevo_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                if resp.status >= 400:
                    raise APIError(502, f"Brevo API error HTTP {resp.status}", "EMAIL_SEND_FAILED")
                return
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:180]
            raise APIError(502, f"Brevo API rejected email ({exc.code}): {detail}", "EMAIL_SEND_FAILED")
        except Exception as exc:
            raise APIError(502, f"Failed to send OTP via Brevo API: {exc}", "EMAIL_SEND_FAILED")

    # 3. Resend Email REST API (HTTPS port 443)
    resend_key = os.environ.get("RESEND_API_KEY", "").strip()
    if resend_key:
        payload = {
            "from": f"HydRide <{sender_email}>",
            "to": [to_email],
            "subject": subject,
            "text": body_text,
        }
        req = urllib.request.Request(
            "https://api.resend.com/emails",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {resend_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                if resp.status >= 400:
                    raise APIError(502, f"Resend API error HTTP {resp.status}", "EMAIL_SEND_FAILED")
                return
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:180]
            raise APIError(502, f"Resend API rejected email ({exc.code}): {detail}", "EMAIL_SEND_FAILED")
        except Exception as exc:
            raise APIError(502, f"Failed to send OTP via Resend API: {exc}", "EMAIL_SEND_FAILED")

    # 4. Fallback: Standard SMTP (works locally or on paid Render / VPS; blocked on Render Free Tier)
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()
    if not (smtp_host and smtp_user and smtp_pass):
        raise APIError(
            503,
            "Email OTP delivery is mandatory, but no email sender (EMAIL_WEBHOOK_URL, BREVO_API_KEY, RESEND_API_KEY, or SMTP) is configured on the server yet.",
            "SMTP_NOT_CONFIGURED",
        )
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = to_email
    msg.set_content(body_text)
    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=12) as server:
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=12) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
    except Exception as exc:
        raise APIError(
            502,
            f"SMTP connection failed ({exc}). Note: Render Free Tier blocks SMTP ports 587/465 — set EMAIL_WEBHOOK_URL (Gmail Apps Script) or BREVO_API_KEY to send over HTTPS.",
            "SMTP_SEND_FAILED",
        )


def _try_send_email_optional(to_email: str, subject: str, body_text: str):
    """Best-effort notification email to Admin when any email provider is configured."""
    try:
        has_provider = any(
            [
                os.environ.get("EMAIL_WEBHOOK_URL"),
                os.environ.get("BREVO_API_KEY"),
                os.environ.get("RESEND_API_KEY"),
                (os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASS")),
            ]
        )
        if has_provider:
            _send_email_mandatory(to_email, subject, body_text)
    except Exception:
        pass


def _approved_gmail_record(conn, email: str):
    return conn.execute(
        "SELECT * FROM gmail_approval_requests WHERE email = ? AND status = 'approved'",
        (email.strip().lower(),),
    ).fetchone()


def _is_personal_email(email: str) -> bool:
    m = EMAIL_RE.match((email or "").strip().lower())
    return bool(m and m.group(1) in PERSONAL_EMAIL_DOMAINS)


class APIError(Exception):
    def __init__(self, status: int, message: str, code: str = "ERROR"):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def _require_user(conn, token):
    user = get_session_user(conn, token)
    if not user:
        raise APIError(401, "Please sign in with your verified official company email.", "UNAUTHORIZED")
    return user


def _serialize_user_with_penalties(conn, user_id: int):
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    unpaid = conn.execute(
        "SELECT COALESCE(SUM(amount_inr), 0) FROM penalties WHERE user_id = ? AND status = 'unpaid'",
        (user_id,),
    ).fetchone()[0]
    return serialize_user(row, include_private=True, unpaid_penalty_inr=unpaid)


def _enrich_ride(conn, ride_row, current_user_id=None, match_score=100, match_label=""):
    r = dict(ride_row)
    driver_row = conn.execute("SELECT * FROM users WHERE id = ?", (r["driver_id"],)).fetchone()
    driver = serialize_user(driver_row, include_private=False)
    recurring_days = json.loads(r.get("recurring_days_json") or "[]")

    my_booking = None
    if current_user_id:
        b = conn.execute(
            """
            SELECT * FROM bookings
            WHERE ride_id = ? AND rider_id = ? AND status IN ('pending', 'confirmed')
            ORDER BY id DESC LIMIT 1
            """,
            (r["id"], current_user_id),
        ).fetchone()
        if b:
            my_booking = dict(b)

    confirmed_count = conn.execute(
        "SELECT COALESCE(SUM(seats), 0) FROM bookings WHERE ride_id = ? AND status = 'confirmed'",
        (r["id"],),
    ).fetchone()[0]
    pending_count = conn.execute(
        "SELECT COUNT(*) FROM bookings WHERE ride_id = ? AND status = 'pending'",
        (r["id"],),
    ).fetchone()[0]

    return {
        "id": r["id"],
        "driver_id": r["driver_id"],
        "driver": driver,
        "start_location_text": r["start_location_text"],
        "start_lat": r["start_lat"],
        "start_lng": r["start_lng"],
        "dest_location_text": r["dest_location_text"],
        "dest_lat": r["dest_lat"],
        "dest_lng": r["dest_lng"],
        "ride_date": r["ride_date"],
        "departure_time": r["departure_time"],
        "recurring_days": recurring_days,
        "vehicle_type": r["vehicle_type"],
        "vehicle_model": r["vehicle_model"],
        "vehicle_number": r["vehicle_number"],
        "total_seats": r["total_seats"],
        "available_seats": r["available_seats"],
        "price_per_seat": r["price_per_seat"],
        "distance_km": r["distance_km"],
        "est_minutes": r["est_minutes"],
        "max_wait_mins": int(r.get("max_wait_mins") or 3),
        "penalty_inr": int(r.get("penalty_inr") or 30),
        "driver_arrived": bool(r.get("driver_arrived")),
        "driver_arrived_at": r.get("driver_arrived_at") or "",
        "women_only": bool(r["women_only"]),
        "instant_book": bool(r["instant_book"]),
        "ac_available": bool(r["ac_available"]),
        "notes": r["notes"],
        "status": r["status"],
        "created_at": r["created_at"],
        "confirmed_seats": int(confirmed_count),
        "pending_requests": int(pending_count),
        "my_booking": my_booking,
        "match_score": match_score,
        "match_label": match_label,
    }


def _community_stats(conn):
    active_rides = conn.execute("SELECT COUNT(*) FROM rides WHERE status = 'active'").fetchone()[0]
    verified_users = conn.execute("SELECT COUNT(*) FROM users WHERE corp_verified = 1").fetchone()[0]
    companies = conn.execute(
        "SELECT COUNT(DISTINCT corp_company) FROM users WHERE corp_verified = 1 AND corp_company != ''"
    ).fetchone()[0]
    co2_total = conn.execute("SELECT COALESCE(SUM(co2_saved_kg), 0) FROM users").fetchone()[0]
    return {
        "active_rides": int(active_rides),
        "verified_commuters": int(verified_users),
        "corporate_companies": int(companies),
        "co2_saved_kg": round(float(co2_total), 1),
    }


def handle_api(method: str, path: str, query: dict, body: dict, token: str, db_path: str = None):
    """Dispatch API request and return (status_code, payload_dict, extra_headers)."""
    conn = get_conn(db_path)
    headers = {}
    try:
        # 1. Bootstrap (no hardcoded pickup hubs!)
        if method == "GET" and path == "/api/bootstrap":
            user = get_session_user(conn, token)
            return (
                200,
                {
                    "user": user,
                    "stats": _community_stats(conn),
                    "today": datetime.now().strftime("%Y-%m-%d"),
                    "admin_email": _admin_support_email(),
                },
                headers,
            )

        # 2. Live Location Search & Reverse Geocode (free!)
        if method == "GET" and path == "/api/places/search":
            q = (query.get("q") or "").strip()
            return 200, {"places": search_places(q)}, headers

        if method == "GET" and path == "/api/places/reverse":
            try:
                lat = float(query.get("lat"))
                lng = float(query.get("lng"))
            except Exception:
                raise APIError(400, "Valid latitude and longitude are required.")
            return 200, {"label": reverse_geocode_hint(lat, lng), "lat": lat, "lng": lng}, headers

        # 3. Distance / Cost-Share Estimate
        if method == "GET" and path == "/api/estimate":
            vtype = (query.get("vehicle_type") or "car").strip().lower()
            s_lat = query.get("start_lat")
            s_lng = query.get("start_lng")
            d_lat = query.get("dest_lat")
            d_lng = query.get("dest_lng")
            metrics = estimate_ride_metrics(
                float(s_lat) if s_lat not in (None, "") else None,
                float(s_lng) if s_lng not in (None, "") else None,
                float(d_lat) if d_lat not in (None, "") else None,
                float(d_lng) if d_lng not in (None, "") else None,
                vtype,
            )
            return 200, metrics, headers

        # 4. Optional Founder Coffee / Server Fund
        if method == "GET" and path == "/api/support":
            total_inr = conn.execute("SELECT COALESCE(SUM(amount_inr), 0) FROM coffee_tips").fetchone()[0]
            supporters = conn.execute("SELECT COUNT(*) FROM coffee_tips").fetchone()[0]
            recent = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, supporter_name, amount_inr, message, created_at FROM coffee_tips ORDER BY id DESC LIMIT 10"
                ).fetchall()
            ]
            return (
                200,
                {
                    "commission_percent": 0,
                    "monthly_server_goal_inr": 1500,
                    "total_raised_inr": int(total_inr),
                    "supporters_count": int(supporters),
                    "recent_supporters": recent,
                },
                headers,
            )

        if method == "POST" and path == "/api/support/coffee":
            user = get_session_user(conn, token)
            amount = int(body.get("amount_inr") or 0)
            if amount < 10 or amount > 5000:
                raise APIError(400, "Voluntary server coffee support must be between ₹10 and ₹5,000.")
            supporter_name = (
                body.get("supporter_name") or (user["full_name"] if user else "Hyderabad Commuter")
            ).strip()[:60]
            msg = (body.get("message") or "Keep HydRide free for Hyderabad!").strip()[:200]
            conn.execute(
                "INSERT INTO coffee_tips (user_id, supporter_name, amount_inr, message, created_at) VALUES (?, ?, ?, ?, ?)",
                (user["id"] if user else None, supporter_name or "Hyderabad Commuter", amount, msg, now_iso()),
            )
            conn.commit()
            return (
                201,
                {"ok": True, "message": f"Thank you for supporting HydRide server costs with ₹{amount} ☕!"},
                headers,
            )

        # 5. Auth: Official Company Email (OR Admin-Approved Gmail) + Mandatory Email OTP (Step 1)
        if method == "POST" and path == "/api/auth/register/request-otp":
            full_name = (body.get("full_name") or "").strip()
            email = (body.get("email") or "").strip().lower()
            password = body.get("password") or ""
            phone = (body.get("phone") or "").strip()
            gender = (body.get("gender") or "Prefer not to say").strip()

            if len(full_name) < 2:
                raise APIError(400, "Please enter your full name.")
            if not EMAIL_RE.match(email):
                raise APIError(400, "Please enter a valid email address.")
            if len(password) < 6:
                raise APIError(400, "Password must be at least 6 characters.")
            if len(phone) < 8:
                raise APIError(400, "Please enter a valid mobile number.")

            company = ""
            designation = ""
            employee_id = ""

            if _is_admin_email(email):
                company = "HydRide Admin"
                designation = "Founder / Admin"
                employee_id = "ADMIN-01"
            elif _is_personal_email(email):
                approved = _approved_gmail_record(conn, email)
                if not approved:
                    pending = conn.execute(
                        "SELECT status FROM gmail_approval_requests WHERE email = ?", (email,)
                    ).fetchone()
                    if pending and pending["status"] == "pending":
                        raise APIError(
                            403,
                            f"Your Gmail employee confirmation request is pending Admin approval. You can also write to {_admin_support_email()} with your Company Name, Designation, and Employee ID.",
                            "GMAIL_PENDING_APPROVAL",
                        )
                    raise APIError(
                        403,
                        f"Personal emails (like Gmail) need Admin approval first. Please write to {_admin_support_email()} or submit your Company Name, Designation, and Employee ID below for employee confirmation.",
                        "GMAIL_APPROVAL_REQUIRED",
                    )
                company = approved["company_name"]
                designation = approved["designation"]
                employee_id = approved["employee_id"]
            else:
                ok, err, company = validate_corporate_email(email)
                if not ok:
                    raise APIError(400, err, "INVALID_EMAIL")

            existing = conn.execute("SELECT id FROM users WHERE email = ? OR corp_email = ?", (email, email)).fetchone()
            if existing:
                raise APIError(409, "An account with this email already exists. Please use User Login.")

            code = f"{secrets.randbelow(900000) + 100000}"
            expires = (datetime.now(timezone.utc) + timedelta(minutes=15)).replace(microsecond=0).isoformat()

            # Mandatory real email delivery — NEVER expose OTP in the app UI
            _send_email_mandatory(
                email,
                f"HydRide Verification OTP: {code}",
                f"Hi {full_name},\n\n"
                f"Your 6-digit HydRide verification OTP is: {code}\n"
                f"This OTP expires in 15 minutes.\n\n"
                f"Do not share this code with anyone.\n"
                f"— HydRide (0% Commission Hyderabad Carpool)",
            )

            conn.execute("UPDATE registration_otps SET used = 1 WHERE corp_email = ? AND used = 0", (email,))
            conn.execute(
                """
                INSERT INTO registration_otps (
                    corp_email, company_name, designation, employee_id, full_name, password_hash, phone, gender, code, expires_at, used, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (email, company, designation, employee_id, full_name, hash_password(password), phone, gender, code, expires, now_iso()),
            )
            conn.commit()

            return (
                200,
                {
                    "ok": True,
                    "corp_email": email,
                    "company_name": company,
                    "expires_in_minutes": 15,
                    "message": f"6-digit OTP has been sent to {email}. Please check your email inbox (and spam folder).",
                },
                headers,
            )

        # 5b. Gmail Employee Confirmation Request (Company Name + Designation + Employee ID -> Admin Approval)
        if method == "POST" and path == "/api/auth/gmail-request":
            email = (body.get("email") or "").strip().lower()
            full_name = (body.get("full_name") or "").strip()
            phone = (body.get("phone") or "").strip()
            gender = (body.get("gender") or "Prefer not to say").strip()
            company_name = (body.get("company_name") or "").strip()
            designation = (body.get("designation") or "").strip()
            employee_id = (body.get("employee_id") or "").strip().upper()

            if not EMAIL_RE.match(email):
                raise APIError(400, "Please enter a valid Gmail / personal email address.")
            if len(full_name) < 2:
                raise APIError(400, "Please enter your full name.")
            if len(phone) < 8:
                raise APIError(400, "Please enter your mobile number.")
            if len(company_name) < 2:
                raise APIError(400, "Please enter your Company Name.")
            if len(designation) < 2:
                raise APIError(400, "Please enter your Designation.")
            if len(employee_id) < 2:
                raise APIError(400, "Please enter your Employee ID.")

            ts = now_iso()
            existing = conn.execute("SELECT id, status FROM gmail_approval_requests WHERE email = ?", (email,)).fetchone()
            if existing:
                if existing["status"] == "approved":
                    return (
                        200,
                        {"ok": True, "status": "approved", "message": "Your Gmail is already approved! You can register with OTP now."},
                        headers,
                    )
                conn.execute(
                    """
                    UPDATE gmail_approval_requests
                    SET full_name = ?, phone = ?, gender = ?, company_name = ?, designation = ?, employee_id = ?, status = 'pending', created_at = ?
                    WHERE id = ?
                    """,
                    (full_name, phone, gender, company_name, designation, employee_id, ts, existing["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO gmail_approval_requests (
                        email, full_name, phone, gender, company_name, designation, employee_id, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    """,
                    (email, full_name, phone, gender, company_name, designation, employee_id, ts),
                )
            conn.commit()

            _try_send_email_optional(
                _admin_support_email(),
                f"HydRide Gmail Approval Request: {full_name} ({company_name})",
                f"New Gmail Employee Confirmation Request:\n\n"
                f"Name: {full_name}\n"
                f"Email: {email}\n"
                f"Phone: {phone}\n"
                f"Company Name: {company_name}\n"
                f"Designation: {designation}\n"
                f"Employee ID: {employee_id}\n\n"
                f"Open HydRide -> Profile -> Admin Approvals to approve or reject this request.",
            )
            return (
                201,
                {
                    "ok": True,
                    "status": "pending",
                    "message": "Employee confirmation request submitted! Once Admin approves it, you can register and log in with your Gmail.",
                },
                headers,
            )

        # 5c. Admin Endpoints: List & Approve/Reject Gmail Employee Requests
        if method == "GET" and path == "/api/admin/gmail-requests":
            user = _require_user(conn, token)
            if not user.get("is_admin"):
                raise APIError(403, "Admin access required.")
            rows = conn.execute(
                "SELECT * FROM gmail_approval_requests ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, id DESC"
            ).fetchall()
            return 200, {"requests": [dict(r) for r in rows]}, headers

        m_adm = re.match(r"^/api/admin/gmail-requests/(\d+)/decision$", path)
        if method == "POST" and m_adm:
            user = _require_user(conn, token)
            if not user.get("is_admin"):
                raise APIError(403, "Admin access required.")
            req_id = int(m_adm.group(1))
            decision = (body.get("decision") or "").strip().lower()
            admin_note = (body.get("admin_note") or "").strip()[:200]
            if decision not in ("approved", "rejected"):
                raise APIError(400, "Decision must be approved or rejected.")
            rec = conn.execute("SELECT * FROM gmail_approval_requests WHERE id = ?", (req_id,)).fetchone()
            if not rec:
                raise APIError(404, "Request not found.")
            conn.execute(
                "UPDATE gmail_approval_requests SET status = ?, admin_note = ?, reviewed_at = ? WHERE id = ?",
                (decision, admin_note, now_iso(), req_id),
            )
            conn.commit()

            if decision == "approved":
                _try_send_email_optional(
                    rec["email"],
                    "HydRide: Your Gmail Employee Verification Is Approved!",
                    f"Hi {rec['full_name']},\n\n"
                    f"Great news! Admin has approved your employee verification ({rec['company_name']} · {rec['designation']} · ID {rec['employee_id']}).\n"
                    f"You can now register and sign in on HydRide using {rec['email']} with email OTP!\n\n"
                    f"— HydRide Team",
                )
            return (
                200,
                {
                    "ok": True,
                    "status": decision,
                    "message": f"Request for {rec['email']} marked {decision}.",
                },
                headers,
            )

        # 6. Auth: Complete Registration with Email OTP (Step 2)
        if method == "POST" and path == "/api/auth/register/verify":
            email = (body.get("email") or "").strip().lower()
            code = (body.get("code") or "").strip()
            if not EMAIL_RE.match(email):
                raise APIError(400, "Please enter a valid email address.")
            if _is_personal_email(email) and not _is_admin_email(email) and not _approved_gmail_record(conn, email):
                raise APIError(403, "Admin approval is required before registering with Gmail.", "GMAIL_APPROVAL_REQUIRED")
            if len(code) != 6 or not code.isdigit():
                raise APIError(400, "Please enter the 6-digit OTP sent to your email.")

            rec = conn.execute(
                """
                SELECT * FROM registration_otps
                WHERE corp_email = ? AND used = 0
                ORDER BY id DESC LIMIT 1
                """,
                (email,),
            ).fetchone()
            if not rec:
                raise APIError(400, "No active OTP found for this email. Please request a new OTP.")
            if datetime.fromisoformat(rec["expires_at"]) < datetime.now(timezone.utc):
                raise APIError(400, "This OTP has expired. Please request a new one.")
            if rec["code"] != code:
                raise APIError(400, "Incorrect 6-digit OTP. Please check your email and try again.")

            existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if existing:
                raise APIError(409, "Account already verified. Please sign in.")

            ts = now_iso()
            color = AVATAR_COLORS[sum(ord(c) for c in email) % len(AVATAR_COLORS)]
            conn.execute("UPDATE registration_otps SET used = 1 WHERE id = ?", (rec["id"],))
            cur = conn.execute(
                """
                INSERT INTO users (
                    full_name, email, password_hash, phone, gender, avatar_color,
                    corp_email, corp_company, corp_verified, corp_verified_at,
                    employee_id, designation, is_admin, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    rec["full_name"],
                    rec["corp_email"],
                    rec["password_hash"],
                    rec["phone"],
                    rec["gender"],
                    color,
                    rec["corp_email"],
                    rec["company_name"],
                    ts,
                    rec["employee_id"] or "",
                    rec["designation"] or "",
                    1 if _is_admin_email(rec["corp_email"]) else 0,
                    ts,
                ),
            )
            user_id = cur.lastrowid
            conn.commit()
            sess_token = create_session(conn, user_id)
            headers["Set-Cookie"] = f"hydride_session={sess_token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
            return (
                201,
                {
                    "user": _serialize_user_with_penalties(conn, user_id),
                    "message": f"Welcome! Your email is verified ({rec['company_name']}).",
                },
                headers,
            )

        # 7. Auth: User Login (Company Email OR Admin-Approved Gmail)
        if method == "POST" and path == "/api/auth/login":
            email = (body.get("email") or "").strip().lower()
            password = body.get("password") or ""
            if not EMAIL_RE.match(email):
                raise APIError(400, "Please enter a valid email address.")
            if _is_personal_email(email) and not _is_admin_email(email) and not _approved_gmail_record(conn, email):
                raise APIError(
                    403,
                    f"Gmail login requires Admin employee approval first. Please write to {_admin_support_email()} or submit your Company Name, Designation, and Employee ID for approval.",
                    "GMAIL_APPROVAL_REQUIRED",
                )
            row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                raise APIError(401, "Invalid email or password.")
            sess_token = create_session(conn, row["id"])
            headers["Set-Cookie"] = f"hydride_session={sess_token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
            return 200, {"user": _serialize_user_with_penalties(conn, row["id"])}, headers

        # 8. Auth: Logout & Me
        if method == "POST" and path == "/api/auth/logout":
            delete_session(conn, token)
            headers["Set-Cookie"] = "hydride_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            return 200, {"ok": True}, headers

        if method == "GET" and path == "/api/auth/me":
            return 200, {"user": get_session_user(conn, token)}, headers

        # 8b. Permanent Account Deletion (Google Play Store Requirement)
        if method == "POST" and path == "/api/account/delete":
            user = _require_user(conn, token)
            conn.execute("DELETE FROM users WHERE id = ?", (user["id"],))
            conn.commit()
            headers["Set-Cookie"] = "hydride_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            return 200, {"ok": True, "message": "Your account and all associated data have been permanently deleted."}, headers

        # 9. Profile, Office ID & Mandatory Vehicle Registration
        if method == "POST" and path == "/api/profile/update":
            user = _require_user(conn, token)
            full_name = (body.get("full_name") or user["full_name"]).strip()
            phone = (body.get("phone") or user["phone"]).strip()
            gender = (body.get("gender") or user["gender"]).strip()
            if len(full_name) < 2:
                raise APIError(400, "Full name must be at least 2 characters.")
            conn.execute(
                "UPDATE users SET full_name = ?, phone = ?, gender = ? WHERE id = ?",
                (full_name, phone, gender, user["id"]),
            )
            conn.commit()
            return 200, {"user": _serialize_user_with_penalties(conn, user["id"])}, headers

        if method == "POST" and path == "/api/verify/office":
            user = _require_user(conn, token)
            employee_id = (body.get("employee_id") or "").strip().upper()
            office_campus = (body.get("office_campus") or "").strip()
            if len(employee_id) < 3:
                raise APIError(400, "Please enter your Employee / Organization ID.")
            if len(office_campus) < 3:
                raise APIError(400, "Please enter your office campus or workplace location.")
            conn.execute(
                "UPDATE users SET employee_id = ?, office_campus = ? WHERE id = ?",
                (employee_id, office_campus, user["id"]),
            )
            conn.commit()
            return 200, {"ok": True, "user": _serialize_user_with_penalties(conn, user["id"])}, headers

        if method == "POST" and path == "/api/verify/vehicle":
            user = _require_user(conn, token)
            vtype = (body.get("vehicle_type") or "car").strip().lower()
            vmodel = (body.get("vehicle_model") or "").strip()
            vnum = re.sub(r"\s+", " ", (body.get("vehicle_number") or "").strip().upper())
            vcolor = (body.get("vehicle_color") or "").strip()
            dl_last4 = (body.get("dl_last4") or "").strip()

            if vtype not in ("car", "bike"):
                raise APIError(400, "Vehicle type must be car or bike.")
            if len(vmodel) < 3:
                raise APIError(400, "Enter your vehicle make & model (e.g., Hyundai Creta, Honda Activa).")
            if not PLATE_RE.match(vnum):
                raise APIError(400, "Enter a valid Indian plate number (e.g., TG 07 J 4821 or TS 09 EX 1234).")
            if len(dl_last4) != 4 or not dl_last4.isdigit():
                raise APIError(400, "Enter the last 4 digits of your Driving License.")

            conn.execute(
                """
                UPDATE users
                SET vehicle_type = ?, vehicle_model = ?, vehicle_number = ?,
                    vehicle_color = ?, dl_last4 = ?, vehicle_verified = 1
                WHERE id = ?
                """,
                (vtype, vmodel, vnum, vcolor or "White", dl_last4, user["id"]),
            )
            conn.commit()
            return 200, {"ok": True, "user": _serialize_user_with_penalties(conn, user["id"])}, headers

        # 10. Penalties (View & Pay Dues)
        if method == "GET" and path == "/api/penalties":
            user = _require_user(conn, token)
            rows = conn.execute(
                """
                SELECT p.*, r.start_location_text, r.dest_location_text, r.ride_date, u.full_name AS driver_name
                FROM penalties p
                JOIN rides r ON r.id = p.ride_id
                JOIN users u ON u.id = p.driver_id
                WHERE p.user_id = ?
                ORDER BY p.id DESC
                """,
                (user["id"],),
            ).fetchall()
            items = [dict(r) for r in rows]
            unpaid_total = sum(p["amount_inr"] for p in items if p["status"] == "unpaid")
            return 200, {"penalties": items, "unpaid_total_inr": unpaid_total}, headers

        m_pen = re.match(r"^/api/penalties/(\d+)/pay$", path)
        if method == "POST" and m_pen:
            user = _require_user(conn, token)
            pen_id = int(m_pen.group(1))
            pen = conn.execute("SELECT * FROM penalties WHERE id = ? AND user_id = ?", (pen_id, user["id"])).fetchone()
            if not pen:
                raise APIError(404, "Penalty record not found.")
            if pen["status"] == "paid":
                raise APIError(400, "This penalty is already paid.")
            conn.execute("UPDATE penalties SET status = 'paid', paid_at = ? WHERE id = ?", (now_iso(), pen_id))
            conn.commit()
            return (
                200,
                {
                    "ok": True,
                    "message": f"Penalty of ₹{pen['amount_inr']} settled. You can now book rides again.",
                    "user": _serialize_user_with_penalties(conn, user["id"]),
                },
                headers,
            )

        # 11. Search / List Rides (Current Location -> Dropping Location)
        if method == "GET" and path == "/api/rides":
            user = get_session_user(conn, token)
            current_uid = user["id"] if user else None
            q_pickup = (query.get("pickup") or "").strip()
            q_drop = (query.get("drop") or "").strip()
            q_lat = query.get("lat")
            q_lng = query.get("lng")
            q_date = (query.get("date") or "").strip()
            q_women = (query.get("women_only") or "").lower() in ("1", "true", "yes")
            q_vtype = (query.get("vehicle_type") or "").strip().lower()
            q_seats = int(query.get("seats") or 1)

            sql = "SELECT * FROM rides WHERE status = 'active' AND available_seats >= ?"
            params = [q_seats]
            if q_date:
                sql += " AND ride_date = ?"
                params.append(q_date)
            if q_women:
                sql += " AND women_only = 1"
            if q_vtype in ("car", "bike"):
                sql += " AND vehicle_type = ?"
                params.append(q_vtype)
            sql += " ORDER BY ride_date ASC, departure_time ASC"

            rows = conn.execute(sql, params).fetchall()
            results = []
            for row in rows:
                d = dict(row)
                matched, score, label = match_ride_locations(
                    d,
                    q_pickup,
                    q_drop,
                    float(q_lat) if q_lat not in (None, "") else None,
                    float(q_lng) if q_lng not in (None, "") else None,
                )
                if matched:
                    results.append(_enrich_ride(conn, row, current_uid, score, label))
            results.sort(key=lambda item: (-item["match_score"], item["ride_date"], item["departure_time"]))
            return 200, {"rides": results, "total": len(results)}, headers

        # 12. Create Ride (Mandatory Registered Vehicle + Current Location -> Dropping Location)
        if method == "POST" and path == "/api/rides":
            user = _require_user(conn, token)
            if not user.get("vehicle_verified"):
                raise APIError(
                    403,
                    "You must register your vehicle (number plate & Driving License) before offering a ride.",
                    "VEHICLE_REGISTRATION_REQUIRED",
                )

            start_loc = (body.get("start_location_text") or "").strip()[:180]
            dest_loc = (body.get("dest_location_text") or "").strip()[:180]
            start_lat = body.get("start_lat")
            start_lng = body.get("start_lng")
            dest_lat = body.get("dest_lat")
            dest_lng = body.get("dest_lng")
            ride_date = (body.get("ride_date") or "").strip()
            departure_time = (body.get("departure_time") or "").strip()
            recurring_days = [
                d for d in (body.get("recurring_days") or []) if d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
            ]
            vtype = (body.get("vehicle_type") or user.get("vehicle_type") or "car").strip().lower()
            vmodel = (body.get("vehicle_model") or user.get("vehicle_model") or "").strip()
            vnum = re.sub(r"\s+", " ", (body.get("vehicle_number") or user.get("vehicle_number") or "").strip().upper())
            total_seats = int(body.get("total_seats") or (1 if vtype == "bike" else 3))
            max_wait_mins = max(1, min(10, int(body.get("max_wait_mins") or 3)))
            penalty_inr = max(20, min(100, int(body.get("penalty_inr") or 30)))
            women_only = 1 if body.get("women_only", False) else 0
            instant_book = 1 if body.get("instant_book", False) else 0
            ac_available = 1 if (body.get("ac_available", True) and vtype == "car") else 0
            notes = (body.get("notes") or "").strip()[:300]

            if len(start_loc) < 3:
                raise APIError(400, "Please set your current / starting location.")
            if len(dest_loc) < 3:
                raise APIError(400, "Please enter your dropping location.")
            if start_loc.lower() == dest_loc.lower():
                raise APIError(400, "Starting location and dropping location must be different.")
            if not ride_date or not departure_time:
                raise APIError(400, "Please choose a ride date and departure time.")
            if vtype not in ("car", "bike"):
                raise APIError(400, "Vehicle type must be car or bike.")
            total_seats = 1 if vtype == "bike" else max(1, min(4, total_seats))

            s_lat = float(start_lat) if start_lat not in (None, "") else None
            s_lng = float(start_lng) if start_lng not in (None, "") else None
            d_lat = float(dest_lat) if dest_lat not in (None, "") else None
            d_lng = float(dest_lng) if dest_lng not in (None, "") else None

            metrics = estimate_ride_metrics(s_lat, s_lng, d_lat, d_lng, vtype)
            price_val = body.get("price_per_seat")
            raw_price = int(price_val) if price_val is not None and price_val != "" else metrics["suggested_price"]
            if raw_price < metrics["min_price"] or raw_price > metrics["max_price"]:
                raise APIError(
                    400,
                    f"Reasonable non-commercial cost-share must be between ₹{metrics['min_price']} (Free) and ₹{metrics['max_price']}.",
                )

            cur = conn.execute(
                """
                INSERT INTO rides (
                    driver_id, start_location_text, start_lat, start_lng,
                    dest_location_text, dest_lat, dest_lng, ride_date, departure_time,
                    recurring_days_json, vehicle_type, vehicle_model, vehicle_number,
                    total_seats, available_seats, price_per_seat, distance_km, est_minutes,
                    max_wait_mins, penalty_inr, driver_arrived, driver_arrived_at,
                    women_only, instant_book, ac_available, notes, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', ?, ?, ?, ?, 'active', ?)
                """,
                (
                    user["id"],
                    start_loc,
                    s_lat,
                    s_lng,
                    dest_loc,
                    d_lat,
                    d_lng,
                    ride_date,
                    departure_time,
                    json.dumps(recurring_days),
                    vtype,
                    vmodel,
                    vnum,
                    total_seats,
                    total_seats,
                    raw_price,
                    metrics["distance_km"],
                    metrics["est_minutes"],
                    max_wait_mins,
                    penalty_inr,
                    women_only,
                    instant_book,
                    ac_available,
                    notes,
                    now_iso(),
                ),
            )
            ride_id = cur.lastrowid
            conn.commit()
            row = conn.execute("SELECT * FROM rides WHERE id = ?", (ride_id,)).fetchone()
            return 201, {"ride": _enrich_ride(conn, row, user["id"])}, headers

        # 13. My Trips
        if method == "GET" and path == "/api/my-trips":
            user = _require_user(conn, token)
            offered_rows = conn.execute(
                "SELECT * FROM rides WHERE driver_id = ? ORDER BY ride_date DESC, departure_time DESC",
                (user["id"],),
            ).fetchall()
            offered = []
            for r in offered_rows:
                item = _enrich_ride(conn, r, user["id"])
                b_rows = conn.execute(
                    """
                    SELECT b.*, u.full_name, u.corp_company, u.corp_verified, u.rating_avg,
                           u.avatar_color, u.gender, u.phone, u.office_campus
                    FROM bookings b
                    JOIN users u ON u.id = b.rider_id
                    WHERE b.ride_id = ?
                    ORDER BY b.created_at DESC
                    """,
                    (r["id"],),
                ).fetchall()
                item["bookings"] = [
                    {
                        "id": b["id"],
                        "ride_id": b["ride_id"],
                        "rider_id": b["rider_id"],
                        "seats": b["seats"],
                        "pickup_note": b["pickup_note"],
                        "total_price": b["total_price"],
                        "status": b["status"],
                        "penalty_charged": int(b["penalty_charged"] or 0),
                        "created_at": b["created_at"],
                        "rider": {
                            "id": b["rider_id"],
                            "full_name": b["full_name"],
                            "corp_company": b["corp_company"],
                            "corp_verified": bool(b["corp_verified"]),
                            "rating_avg": round(float(b["rating_avg"] or 5.0), 1),
                            "avatar_color": b["avatar_color"],
                            "gender": b["gender"],
                            "phone": b["phone"] if b["status"] == "confirmed" else "",
                            "office_campus": b["office_campus"],
                        },
                    }
                    for b in b_rows
                ]
                offered.append(item)

            booking_rows = conn.execute(
                "SELECT * FROM bookings WHERE rider_id = ? ORDER BY created_at DESC",
                (user["id"],),
            ).fetchall()
            my_bookings = []
            for b in booking_rows:
                ride_row = conn.execute("SELECT * FROM rides WHERE id = ?", (b["ride_id"],)).fetchone()
                if not ride_row:
                    continue
                ride_data = _enrich_ride(conn, ride_row, user["id"])
                if b["status"] == "confirmed":
                    d_phone = conn.execute("SELECT phone FROM users WHERE id = ?", (ride_row["driver_id"],)).fetchone()
                    ride_data["driver_phone"] = d_phone["phone"] if d_phone else ""
                my_bookings.append(
                    {
                        "id": b["id"],
                        "ride_id": b["ride_id"],
                        "seats": b["seats"],
                        "pickup_note": b["pickup_note"],
                        "total_price": b["total_price"],
                        "status": b["status"],
                        "penalty_charged": int(b["penalty_charged"] or 0),
                        "created_at": b["created_at"],
                        "ride": ride_data,
                    }
                )

            return 200, {"offered_rides": offered, "my_bookings": my_bookings}, headers

        # Dynamic ride routes: /api/rides/<id>[/book|/arrived|/status|/messages|/review]
        m_ride = re.match(r"^/api/rides/(\d+)(?:/(book|arrived|status|messages|review))?$", path)
        if m_ride:
            ride_id = int(m_ride.group(1))
            sub = m_ride.group(2)
            ride_row = conn.execute("SELECT * FROM rides WHERE id = ?", (ride_id,)).fetchone()
            if not ride_row:
                raise APIError(404, "Ride not found.")

            # Ride Detail
            if method == "GET" and sub is None:
                user = get_session_user(conn, token)
                uid = user["id"] if user else None
                ride_data = _enrich_ride(conn, ride_row, uid)
                is_driver = uid == ride_row["driver_id"]
                is_booked = bool(ride_data.get("my_booking"))

                if is_driver:
                    b_rows = conn.execute(
                        """
                        SELECT b.*, u.full_name, u.corp_company, u.corp_verified, u.rating_avg, u.avatar_color, u.phone
                        FROM bookings b JOIN users u ON u.id = b.rider_id
                        WHERE b.ride_id = ? ORDER BY b.created_at DESC
                        """,
                        (ride_id,),
                    ).fetchall()
                else:
                    b_rows = conn.execute(
                        """
                        SELECT b.*, u.full_name, u.corp_company, u.corp_verified, u.rating_avg, u.avatar_color, '' AS phone
                        FROM bookings b JOIN users u ON u.id = b.rider_id
                        WHERE b.ride_id = ? AND (b.status = 'confirmed' OR b.rider_id = ?)
                        ORDER BY b.created_at ASC
                        """,
                        (ride_id, uid or -1),
                    ).fetchall()

                bookings = [
                    {
                        "id": b["id"],
                        "rider_id": b["rider_id"],
                        "seats": b["seats"],
                        "pickup_note": b["pickup_note"],
                        "total_price": b["total_price"],
                        "status": b["status"],
                        "penalty_charged": int(b["penalty_charged"] or 0),
                        "rider_name": b["full_name"],
                        "rider_company": b["corp_company"],
                        "rider_verified": bool(b["corp_verified"]),
                        "rider_rating": round(float(b["rating_avg"] or 5.0), 1),
                        "rider_color": b["avatar_color"],
                        "rider_phone": b["phone"] if (is_driver and b["status"] == "confirmed") else "",
                    }
                    for b in b_rows
                ]

                messages = []
                can_chat = bool(uid and (is_driver or is_booked))
                if can_chat:
                    msg_rows = conn.execute(
                        """
                        SELECT m.*, u.full_name, u.corp_company, u.corp_verified, u.avatar_color
                        FROM ride_messages m JOIN users u ON u.id = m.sender_id
                        WHERE m.ride_id = ? ORDER BY m.id ASC
                        """,
                        (ride_id,),
                    ).fetchall()
                    messages = [
                        {
                            "id": m["id"],
                            "sender_id": m["sender_id"],
                            "sender_name": m["full_name"],
                            "sender_company": m["corp_company"],
                            "sender_verified": bool(m["corp_verified"]),
                            "sender_color": m["avatar_color"],
                            "message": m["message"],
                            "created_at": m["created_at"],
                        }
                        for m in msg_rows
                    ]

                driver_phone = ""
                if is_driver or (ride_data.get("my_booking") and ride_data["my_booking"]["status"] == "confirmed"):
                    dp = conn.execute("SELECT phone FROM users WHERE id = ?", (ride_row["driver_id"],)).fetchone()
                    driver_phone = dp["phone"] if dp else ""

                return (
                    200,
                    {
                        "ride": ride_data,
                        "driver_phone": driver_phone,
                        "bookings": bookings,
                        "messages": messages,
                        "can_chat": can_chat,
                    },
                    headers,
                )

            # Driver Marks "Near / Arrived at Pickup Location"
            if method == "POST" and sub == "arrived":
                user = _require_user(conn, token)
                if ride_row["driver_id"] != user["id"]:
                    raise APIError(403, "Only the ride host can mark arrival near pickup.")
                if ride_row["status"] != "active":
                    raise APIError(400, "Ride is no longer active.")
                ts = now_iso()
                conn.execute(
                    "UPDATE rides SET driver_arrived = 1, driver_arrived_at = ? WHERE id = ?",
                    (ts, ride_id),
                )
                pen_amt = int(ride_row["penalty_inr"] or 30)
                conn.execute(
                    "INSERT INTO ride_messages (ride_id, sender_id, message, created_at) VALUES (?, ?, ?, ?)",
                    (
                        ride_id,
                        user["id"],
                        f"📍 I am near / arrived at {ride_row['start_location_text']}. Please reach on time — late cancellation or no-show now attracts a ₹{pen_amt} penalty.",
                        ts,
                    ),
                )
                conn.commit()
                return (
                    200,
                    {
                        "ok": True,
                        "driver_arrived": True,
                        "message": f"Marked near/at pickup! Late cancel or no-show now triggers a ₹{pen_amt} penalty.",
                    },
                    headers,
                )

            # Book Seat
            if method == "POST" and sub == "book":
                user = _require_user(conn, token)
                if user.get("unpaid_penalty_inr", 0) > 0:
                    raise APIError(
                        403,
                        f"You have ₹{user['unpaid_penalty_inr']} in unpaid late-cancel/no-show penalty. Please clear it in your Profile before booking another ride.",
                        "UNPAID_PENALTY",
                    )
                if ride_row["status"] != "active":
                    raise APIError(400, "This ride is no longer active.")
                if ride_row["driver_id"] == user["id"]:
                    raise APIError(400, "You cannot book a seat on your own ride.")
                if ride_row["women_only"] and user["gender"] != "Female":
                    raise APIError(403, "This is a Women-Only carpool ride.")
                if body.get("agrees_pickup_on_time") is False:
                    raise APIError(
                        400,
                        "Please confirm that you will reach the driver's starting point on time and accept the no-show penalty policy.",
                    )

                seats = max(1, min(3, int(body.get("seats") or 1)))
                pickup_note = (body.get("pickup_note") or "").strip()[:200]

                dup = conn.execute(
                    "SELECT id FROM bookings WHERE ride_id = ? AND rider_id = ? AND status IN ('pending', 'confirmed')",
                    (ride_id, user["id"]),
                ).fetchone()
                if dup:
                    raise APIError(409, "You already have an active booking for this ride.")
                if ride_row["available_seats"] < seats:
                    raise APIError(400, f"Only {ride_row['available_seats']} seat(s) left on this ride.")

                instant = bool(ride_row["instant_book"])
                status = "confirmed" if instant else "pending"
                total_price = int(ride_row["price_per_seat"]) * seats
                ts = now_iso()

                if instant:
                    cur = conn.execute(
                        "UPDATE rides SET available_seats = available_seats - ? WHERE id = ? AND available_seats >= ?",
                        (seats, ride_id, seats),
                    )
                    if cur.rowcount == 0:
                        raise APIError(409, "Seats were just taken by another commuter.")

                cur = conn.execute(
                    """
                    INSERT INTO bookings (ride_id, rider_id, seats, pickup_note, total_price, status, penalty_charged, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (ride_id, user["id"], seats, pickup_note, total_price, status, ts, ts),
                )
                booking_id = cur.lastrowid

                intro = (
                    f"Instant-booked {seats} seat(s). Will reach {ride_row['start_location_text']} on time."
                    if instant
                    else f"Requested {seats} seat(s). Will reach {ride_row['start_location_text']} on time."
                )
                if pickup_note:
                    intro += f" Note: {pickup_note}"
                conn.execute(
                    "INSERT INTO ride_messages (ride_id, sender_id, message, created_at) VALUES (?, ?, ?, ?)",
                    (ride_id, user["id"], intro, ts),
                )
                conn.commit()
                return (
                    201,
                    {
                        "booking_id": booking_id,
                        "status": status,
                        "message": "Seat instantly confirmed!" if instant else "Ride request sent to driver.",
                    },
                    headers,
                )

            # Update Ride Status (Driver only)
            if method == "POST" and sub == "status":
                user = _require_user(conn, token)
                if ride_row["driver_id"] != user["id"]:
                    raise APIError(403, "Only the ride host can update ride status.")
                new_status = (body.get("status") or "").strip().lower()
                if new_status not in ("completed", "cancelled"):
                    raise APIError(400, "Status must be completed or cancelled.")
                if ride_row["status"] != "active":
                    raise APIError(400, f"Ride is already {ride_row['status']}.")

                conn.execute("UPDATE rides SET status = ? WHERE id = ?", (new_status, ride_id))
                if new_status == "cancelled":
                    conn.execute(
                        "UPDATE bookings SET status = 'cancelled', updated_at = ? WHERE ride_id = ? AND status IN ('pending', 'confirmed')",
                        (now_iso(), ride_id),
                    )
                elif new_status == "completed":
                    co2_per_seat = round(float(ride_row["distance_km"]) * 0.17, 2)
                    confirmed = conn.execute(
                        "SELECT rider_id, seats FROM bookings WHERE ride_id = ? AND status = 'confirmed'",
                        (ride_id,),
                    ).fetchall()
                    total_pooled = sum(c["seats"] for c in confirmed)
                    conn.execute(
                        "UPDATE users SET rides_completed = rides_completed + 1, co2_saved_kg = co2_saved_kg + ? WHERE id = ?",
                        (round(co2_per_seat * max(1, total_pooled), 2), user["id"]),
                    )
                    for c in confirmed:
                        conn.execute(
                            "UPDATE users SET rides_completed = rides_completed + 1, co2_saved_kg = co2_saved_kg + ? WHERE id = ?",
                            (round(co2_per_seat * c["seats"], 2), c["rider_id"]),
                        )
                conn.commit()
                return 200, {"ok": True, "status": new_status}, headers

            # Ride Chat Message
            if method == "POST" and sub == "messages":
                user = _require_user(conn, token)
                is_driver = ride_row["driver_id"] == user["id"]
                has_booking = conn.execute(
                    "SELECT id FROM bookings WHERE ride_id = ? AND rider_id = ? AND status IN ('pending', 'confirmed')",
                    (ride_id, user["id"]),
                ).fetchone()
                if not is_driver and not has_booking:
                    raise APIError(403, "Join or host this ride to use commuter chat.")
                msg = (body.get("message") or "").strip()
                if not msg or len(msg) > 500:
                    raise APIError(400, "Message must be between 1 and 500 characters.")
                ts = now_iso()
                cur = conn.execute(
                    "INSERT INTO ride_messages (ride_id, sender_id, message, created_at) VALUES (?, ?, ?, ?)",
                    (ride_id, user["id"], msg, ts),
                )
                conn.commit()
                return (
                    201,
                    {
                        "message": {
                            "id": cur.lastrowid,
                            "sender_id": user["id"],
                            "sender_name": user["full_name"],
                            "sender_company": user["corp_company"],
                            "sender_verified": user["corp_verified"],
                            "sender_color": user["avatar_color"],
                            "message": msg,
                            "created_at": ts,
                        }
                    },
                    headers,
                )

            # Review
            if method == "POST" and sub == "review":
                user = _require_user(conn, token)
                rating = int(body.get("rating") or 5)
                comment = (body.get("comment") or "").strip()[:300]
                reviewee_id = int(body.get("reviewee_id") or ride_row["driver_id"])
                if rating < 1 or rating > 5:
                    raise APIError(400, "Rating must be between 1 and 5.")
                if reviewee_id == user["id"]:
                    raise APIError(400, "You cannot rate yourself.")
                try:
                    conn.execute(
                        """
                        INSERT INTO reviews (ride_id, reviewer_id, reviewee_id, rating, comment, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (ride_id, user["id"], reviewee_id, rating, comment, now_iso()),
                    )
                except Exception:
                    raise APIError(409, "You already submitted a rating for this ride.")
                target = conn.execute("SELECT rating_avg, rating_count FROM users WHERE id = ?", (reviewee_id,)).fetchone()
                if target:
                    old_cnt = int(target["rating_count"] or 0)
                    old_avg = float(target["rating_avg"] or 5.0)
                    new_cnt = old_cnt + 1
                    new_avg = round(((old_avg * old_cnt) + rating) / new_cnt, 2)
                    conn.execute(
                        "UPDATE users SET rating_avg = ?, rating_count = ? WHERE id = ?",
                        (new_avg, new_cnt, reviewee_id),
                    )
                conn.commit()
                return 201, {"ok": True}, headers

        # 14. Booking Actions: approve / decline / cancel (with Near-Pickup Penalty!) / no_show (with Penalty!)
        m_book = re.match(r"^/api/bookings/(\d+)/action$", path)
        if method == "POST" and m_book:
            user = _require_user(conn, token)
            booking_id = int(m_book.group(1))
            action = (body.get("action") or "").strip().lower()
            b = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            if not b:
                raise APIError(404, "Booking not found.")
            ride_row = conn.execute("SELECT * FROM rides WHERE id = ?", (b["ride_id"],)).fetchone()
            if not ride_row:
                raise APIError(404, "Associated ride not found.")

            ts = now_iso()
            if action == "approve":
                if ride_row["driver_id"] != user["id"]:
                    raise APIError(403, "Only the ride host can approve requests.")
                if b["status"] != "pending":
                    raise APIError(400, f"Booking is already {b['status']}.")
                cur = conn.execute(
                    "UPDATE rides SET available_seats = available_seats - ? WHERE id = ? AND available_seats >= ?",
                    (b["seats"], ride_row["id"], b["seats"]),
                )
                if cur.rowcount == 0:
                    raise APIError(409, "Not enough seats left on this ride.")
                conn.execute("UPDATE bookings SET status = 'confirmed', updated_at = ? WHERE id = ?", (ts, booking_id))
                conn.execute(
                    "INSERT INTO ride_messages (ride_id, sender_id, message, created_at) VALUES (?, ?, ?, ?)",
                    (ride_row["id"], user["id"], "Approved your seat! Please reach my start point on time.", ts),
                )
                conn.commit()
                return 200, {"ok": True, "status": "confirmed"}, headers

            if action == "decline":
                if ride_row["driver_id"] != user["id"]:
                    raise APIError(403, "Only the ride host can decline requests.")
                if b["status"] != "pending":
                    raise APIError(400, f"Booking is already {b['status']}.")
                conn.execute("UPDATE bookings SET status = 'declined', updated_at = ? WHERE id = ?", (ts, booking_id))
                conn.commit()
                return 200, {"ok": True, "status": "declined"}, headers

            if action == "cancel":
                if b["rider_id"] != user["id"] and ride_row["driver_id"] != user["id"]:
                    raise APIError(403, "Not authorized to cancel this booking.")
                if b["status"] not in ("pending", "confirmed"):
                    raise APIError(400, f"Booking is already {b['status']}.")

                if b["status"] == "confirmed":
                    conn.execute(
                        "UPDATE rides SET available_seats = CASE WHEN available_seats + ? > total_seats THEN total_seats ELSE available_seats + ? END WHERE id = ?",
                        (b["seats"], b["seats"], ride_row["id"]),
                    )

                penalty_applied = False
                penalty_inr = 0
                # If RIDER cancels AFTER driver already reached near/at pickup location -> apply penalty!
                if b["rider_id"] == user["id"] and bool(ride_row["driver_arrived"]):
                    penalty_applied = True
                    penalty_inr = int(ride_row["penalty_inr"] or 30)
                    conn.execute(
                        """
                        INSERT INTO penalties (user_id, booking_id, ride_id, driver_id, amount_inr, reason, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, 'unpaid', ?)
                        """,
                        (
                            b["rider_id"],
                            booking_id,
                            ride_row["id"],
                            ride_row["driver_id"],
                            penalty_inr,
                            "Late cancellation after driver arrived near pickup location",
                            ts,
                        ),
                    )
                    conn.execute(
                        "UPDATE bookings SET status = 'cancelled', penalty_charged = ?, updated_at = ? WHERE id = ?",
                        (penalty_inr, ts, booking_id),
                    )
                else:
                    conn.execute("UPDATE bookings SET status = 'cancelled', updated_at = ? WHERE id = ?", (ts, booking_id))
                conn.commit()
                return (
                    200,
                    {
                        "ok": True,
                        "status": "cancelled",
                        "penalty_applied": penalty_applied,
                        "penalty_inr": penalty_inr,
                        "message": (
                            f"Booking cancelled. A ₹{penalty_inr} late-cancellation penalty was applied because the driver was already near the pickup location."
                            if penalty_applied
                            else "Booking cancelled with no penalty."
                        ),
                        "user": _serialize_user_with_penalties(conn, user["id"]),
                    },
                    headers,
                )

            if action == "no_show":
                if ride_row["driver_id"] != user["id"]:
                    raise APIError(403, "Only the ride host can mark a rider as No-Show.")
                if not ride_row["driver_arrived"]:
                    raise APIError(400, "First mark 'I'm Near / At Pickup Location' before reporting a No-Show.")
                if b["status"] != "confirmed":
                    raise APIError(400, "Only confirmed riders can be marked as No-Show.")

                penalty_inr = int(ride_row["penalty_inr"] or 30)
                conn.execute(
                    "UPDATE rides SET available_seats = CASE WHEN available_seats + ? > total_seats THEN total_seats ELSE available_seats + ? END WHERE id = ?",
                    (b["seats"], b["seats"], ride_row["id"]),
                )
                conn.execute(
                    """
                    INSERT INTO penalties (user_id, booking_id, ride_id, driver_id, amount_inr, reason, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'unpaid', ?)
                    """,
                    (
                        b["rider_id"],
                        booking_id,
                        ride_row["id"],
                        ride_row["driver_id"],
                        penalty_inr,
                        "No-show after driver arrived at pickup location",
                        ts,
                    ),
                )
                conn.execute(
                    "UPDATE bookings SET status = 'no_show', penalty_charged = ?, updated_at = ? WHERE id = ?",
                    (penalty_inr, ts, booking_id),
                )
                conn.execute(
                    "INSERT INTO ride_messages (ride_id, sender_id, message, created_at) VALUES (?, ?, ?, ?)",
                    (ride_row["id"], user["id"], f"⚠️ Rider marked No-Show. ₹{penalty_inr} penalty applied.", ts),
                )
                conn.commit()
                return (
                    200,
                    {
                        "ok": True,
                        "status": "no_show",
                        "penalty_inr": penalty_inr,
                        "message": f"Rider marked No-Show and ₹{penalty_inr} penalty applied.",
                    },
                    headers,
                )

            raise APIError(400, "Invalid action. Use approve, decline, cancel, or no_show.")

        raise APIError(404, f"Endpoint not found: {method} {path}")
    finally:
        conn.close()

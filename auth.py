"""Authentication, password hashing, sessions, and trust badge computation."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

PBKDF2_ITERATIONS = 120_000
SESSION_DAYS = 14


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iters_s, salt, hex_dk = stored_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), hex_dk)
    except Exception:
        return False


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).replace(microsecond=0).isoformat()
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, expires, now_iso()),
    )
    conn.commit()
    return token


def delete_session(conn, token: str) -> None:
    if not token:
        return
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()


def compute_trust_profile(user_row: dict) -> dict:
    """Compute sRide-style trust score, badge tier, and checklist."""
    phone_ok = bool((user_row.get("phone") or "").strip())
    corp_ok = bool(user_row.get("corp_verified"))
    emp_ok = bool((user_row.get("employee_id") or "").strip() and (user_row.get("office_campus") or "").strip())
    vehicle_ok = bool(user_row.get("vehicle_verified"))

    score = 0
    if phone_ok:
        score += 20
    if corp_ok:
        score += 40
    if emp_ok:
        score += 20
    if vehicle_ok:
        score += 20

    badges = []
    if corp_ok and user_row.get("corp_company"):
        badges.append(f"Verified · {user_row['corp_company']}")
    if emp_ok:
        badges.append("Office ID Verified")
    if vehicle_ok:
        badges.append("Vehicle & DL Verified")

    if corp_ok and score >= 80:
        tier = "Gold Corporate Verified"
        tier_key = "gold"
    elif corp_ok:
        tier = "Corporate Verified"
        tier_key = "verified"
    else:
        tier = "Unverified Commuter"
        tier_key = "basic"

    return {
        "trust_score": score,
        "trust_tier": tier,
        "trust_tier_key": tier_key,
        "badges": badges,
        "checks": {
            "phone": phone_ok,
            "corp_email": corp_ok,
            "employee_id": emp_ok,
            "vehicle_dl": vehicle_ok,
        },
    }


def serialize_user(row, include_private: bool = False, unpaid_penalty_inr: int = 0) -> dict:
    if not row:
        return None
    d = dict(row)
    trust = compute_trust_profile(d)
    initials = "".join(part[0].upper() for part in d["full_name"].split()[:2]) or "HR"
    out = {
        "id": d["id"],
        "full_name": d["full_name"],
        "initials": initials,
        "gender": d["gender"],
        "avatar_color": d["avatar_color"],
        "corp_company": d["corp_company"],
        "corp_verified": bool(d["corp_verified"]),
        "office_campus": d["office_campus"],
        "vehicle_type": d["vehicle_type"],
        "vehicle_model": d["vehicle_model"],
        "vehicle_number": d["vehicle_number"],
        "vehicle_color": d["vehicle_color"],
        "vehicle_verified": bool(d["vehicle_verified"]),
        "rating_avg": round(float(d["rating_avg"] or 0.0), 1),
        "rating_count": int(d["rating_count"] or 0),
        "rides_completed": int(d["rides_completed"] or 0),
        "co2_saved_kg": round(float(d["co2_saved_kg"] or 0.0), 1),
        **trust,
    }
    if include_private:
        admin_emails = {
            e.strip().lower()
            for e in (
                __import__("os").environ.get("ADMIN_EMAILS", "dvaraprasad@eyelinestudios.com")
            ).split(",")
            if e.strip()
        }
        is_admin = bool(d.get("is_admin")) or (d["email"].lower() in admin_emails)
        out.update(
            {
                "email": d["email"],
                "phone": d["phone"],
                "corp_email": d["corp_email"],
                "employee_id": d["employee_id"],
                "designation": d.get("designation") or "",
                "dl_last4": d["dl_last4"],
                "corp_verified_at": d["corp_verified_at"],
                "created_at": d["created_at"],
                "unpaid_penalty_inr": int(unpaid_penalty_inr or 0),
                "is_admin": is_admin,
            }
        )
    return out


def get_session_user(conn, token: str):
    if not token:
        return None
    row = conn.execute(
        """
        SELECT u.*, s.expires_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token = ?
        """,
        (token,),
    ).fetchone()
    if not row:
        return None
    try:
        exp = datetime.fromisoformat(row["expires_at"])
        if exp < datetime.now(timezone.utc):
            delete_session(conn, token)
            return None
    except Exception:
        pass
    unpaid = conn.execute(
        "SELECT COALESCE(SUM(amount_inr), 0) FROM penalties WHERE user_id = ? AND status = 'unpaid'",
        (row["id"],),
    ).fetchone()[0]
    return serialize_user(row, include_private=True, unpaid_penalty_inr=unpaid)

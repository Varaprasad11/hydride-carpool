"""SQLite database schema for HydRide (clean, zero dummy hub data, company-email OTP & penalties)."""

import os
import sqlite3

from auth import now_iso

DB_PATH = os.environ.get("HYDRIDE_DB_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "hydride.db")


def get_conn(db_path: str = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    phone TEXT DEFAULT '',
    gender TEXT DEFAULT 'Prefer not to say',
    avatar_color TEXT DEFAULT '#0F766E',
    corp_email TEXT NOT NULL UNIQUE,
    corp_company TEXT NOT NULL,
    corp_verified INTEGER DEFAULT 1,
    corp_verified_at TEXT NOT NULL,
    employee_id TEXT DEFAULT '',
    designation TEXT DEFAULT '',
    office_campus TEXT DEFAULT '',
    is_admin INTEGER DEFAULT 0,
    vehicle_type TEXT DEFAULT 'car',
    vehicle_model TEXT DEFAULT '',
    vehicle_number TEXT DEFAULT '',
    vehicle_color TEXT DEFAULT '',
    dl_last4 TEXT DEFAULT '',
    vehicle_verified INTEGER DEFAULT 0,
    rating_avg REAL DEFAULT 5.0,
    rating_count INTEGER DEFAULT 0,
    rides_completed INTEGER DEFAULT 0,
    co2_saved_kg REAL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS registration_otps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    corp_email TEXT NOT NULL,
    company_name TEXT NOT NULL,
    designation TEXT DEFAULT '',
    employee_id TEXT DEFAULT '',
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    phone TEXT NOT NULL,
    gender TEXT NOT NULL,
    code TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS gmail_approval_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    gender TEXT DEFAULT 'Prefer not to say',
    company_name TEXT NOT NULL,
    designation TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    admin_note TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    reviewed_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS rides (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_id INTEGER NOT NULL,
    start_location_text TEXT NOT NULL,
    start_lat REAL,
    start_lng REAL,
    dest_location_text TEXT NOT NULL,
    dest_lat REAL,
    dest_lng REAL,
    ride_date TEXT NOT NULL,
    departure_time TEXT NOT NULL,
    recurring_days_json TEXT DEFAULT '[]',
    vehicle_type TEXT DEFAULT 'car',
    vehicle_model TEXT NOT NULL,
    vehicle_number TEXT NOT NULL,
    total_seats INTEGER NOT NULL,
    available_seats INTEGER NOT NULL,
    price_per_seat INTEGER NOT NULL,
    distance_km REAL NOT NULL,
    est_minutes INTEGER NOT NULL,
    max_wait_mins INTEGER DEFAULT 3,
    penalty_inr INTEGER DEFAULT 30,
    driver_arrived INTEGER DEFAULT 0,
    driver_arrived_at TEXT DEFAULT '',
    women_only INTEGER DEFAULT 0,
    instant_book INTEGER DEFAULT 0,
    ac_available INTEGER DEFAULT 1,
    notes TEXT DEFAULT '',
    status TEXT DEFAULT 'active',
    created_at TEXT NOT NULL,
    FOREIGN KEY (driver_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ride_id INTEGER NOT NULL,
    rider_id INTEGER NOT NULL,
    seats INTEGER NOT NULL DEFAULT 1,
    pickup_note TEXT DEFAULT '',
    total_price INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    penalty_charged INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (ride_id) REFERENCES rides(id) ON DELETE CASCADE,
    FOREIGN KEY (rider_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS penalties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    booking_id INTEGER NOT NULL,
    ride_id INTEGER NOT NULL,
    driver_id INTEGER NOT NULL,
    amount_inr INTEGER NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unpaid',
    created_at TEXT NOT NULL,
    paid_at TEXT DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (booking_id) REFERENCES bookings(id) ON DELETE CASCADE,
    FOREIGN KEY (ride_id) REFERENCES rides(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ride_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ride_id INTEGER NOT NULL,
    sender_id INTEGER NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (ride_id) REFERENCES rides(id) ON DELETE CASCADE,
    FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ride_id INTEGER NOT NULL,
    reviewer_id INTEGER NOT NULL,
    reviewee_id INTEGER NOT NULL,
    rating INTEGER NOT NULL,
    comment TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(ride_id, reviewer_id, reviewee_id),
    FOREIGN KEY (ride_id) REFERENCES rides(id) ON DELETE CASCADE,
    FOREIGN KEY (reviewer_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (reviewee_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS coffee_tips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    supporter_name TEXT NOT NULL,
    amount_inr INTEGER NOT NULL,
    message TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rides_date_status ON rides(ride_date, status);
CREATE INDEX IF NOT EXISTS idx_bookings_ride ON bookings(ride_id);
CREATE INDEX IF NOT EXISTS idx_bookings_rider ON bookings(rider_id);
CREATE INDEX IF NOT EXISTS idx_penalties_user ON penalties(user_id, status);
CREATE INDEX IF NOT EXISTS idx_messages_ride ON ride_messages(ride_id);
"""


def _ensure_migrations(conn: sqlite3.Connection):
    """Safely upgrade existing local/cloud SQLite databases without losing users."""
    u_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "designation" not in u_cols:
        conn.execute("ALTER TABLE users ADD COLUMN designation TEXT DEFAULT ''")
    if "is_admin" not in u_cols:
        conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0")

    o_cols = {row["name"] for row in conn.execute("PRAGMA table_info(registration_otps)").fetchall()}
    if "designation" not in o_cols:
        conn.execute("ALTER TABLE registration_otps ADD COLUMN designation TEXT DEFAULT ''")
    if "employee_id" not in o_cols:
        conn.execute("ALTER TABLE registration_otps ADD COLUMN employee_id TEXT DEFAULT ''")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS gmail_approval_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            gender TEXT DEFAULT 'Prefer not to say',
            company_name TEXT NOT NULL,
            designation TEXT NOT NULL,
            employee_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            admin_note TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            reviewed_at TEXT DEFAULT ''
        )
        """
    )
    conn.commit()


def init_db(db_path: str = None):
    """Initialize a clean SQLite database (no hardcoded pickup hubs or fake rides)."""
    conn = get_conn(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        _ensure_migrations(conn)
    finally:
        conn.close()

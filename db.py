"""Database layer supporting both PostgreSQL (Supabase via DATABASE_URL) and local SQLite3."""

import os
import re
import sqlite3

DB_PATH = os.environ.get("HYDRIDE_DB_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "hydride.db")

try:
    import psycopg
except ImportError:
    psycopg = None


class HybridRow(dict):
    """Dict-like row that also supports integer indexing (row[0]) just like sqlite3.Row."""

    def __init__(self, columns, values):
        super().__init__(zip(columns, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _pg_row_factory(cursor):
    cols = [d.name for d in (cursor.description or [])]

    def make_row(values):
        return HybridRow(cols, values)

    return make_row


def _qmark_to_percent_s(sql: str) -> str:
    """Safely replace SQLite ? parameter placeholders with Postgres %s outside single-quoted literals."""
    out = []
    in_single = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class PgCursorWrapper:
    def __init__(self, cur, lastrowid=None):
        self._cur = cur
        self.lastrowid = lastrowid
        self.rowcount = cur.rowcount

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()


class PgConnectionWrapper:
    """Thin compatibility wrapper around psycopg3 matching the sqlite3 connection interface used in api.py."""

    def __init__(self, raw_conn):
        self._conn = raw_conn

    def execute(self, sql: str, params=()):
        pg_sql = _qmark_to_percent_s(sql)
        stripped = pg_sql.strip()
        upper = stripped.upper()
        needs_returning_id = (
            upper.startswith("INSERT INTO ")
            and "RETURNING " not in upper
            and not re.match(r"^INSERT\s+INTO\s+SESSIONS\b", upper)
        )
        if needs_returning_id:
            pg_sql = stripped.rstrip(";") + " RETURNING id"

        cur = self._conn.cursor(row_factory=_pg_row_factory)
        cur.execute(pg_sql, tuple(params) if params else ())
        lastrowid = None
        if needs_returning_id:
            row = cur.fetchone()
            if row is not None:
                lastrowid = row[0]
        return PgCursorWrapper(cur, lastrowid=lastrowid)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


def _use_postgres(db_path: str = None) -> bool:
    if db_path:
        return False
    url = (os.environ.get("DATABASE_URL") or "").strip()
    return url.startswith("postgres://") or url.startswith("postgresql://")


def get_conn(db_path: str = None):
    if _use_postgres(db_path):
        if psycopg is None:
            raise RuntimeError("DATABASE_URL is set to PostgreSQL, but psycopg is not installed.")
        url = os.environ["DATABASE_URL"].strip()
        if "sslmode=" not in url:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}sslmode=require"
        # prepare_threshold=None ensures full compatibility with Supabase Transaction Pooler (PgBouncer)
        raw = psycopg.connect(url, connect_timeout=10, prepare_threshold=None)
        return PgConnectionWrapper(raw)

    path = db_path or DB_PATH
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


SQLITE_SCHEMA_SQL = """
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

POSTGRES_SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS public.users (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        full_name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        phone TEXT NOT NULL DEFAULT '',
        gender TEXT NOT NULL DEFAULT 'Prefer not to say',
        avatar_color TEXT NOT NULL DEFAULT '#0F766E',
        corp_email TEXT NOT NULL UNIQUE,
        corp_company TEXT NOT NULL,
        corp_verified INTEGER NOT NULL DEFAULT 1,
        corp_verified_at TEXT NOT NULL,
        employee_id TEXT NOT NULL DEFAULT '',
        designation TEXT NOT NULL DEFAULT '',
        office_campus TEXT NOT NULL DEFAULT '',
        is_admin INTEGER NOT NULL DEFAULT 0,
        vehicle_type TEXT NOT NULL DEFAULT 'car',
        vehicle_model TEXT NOT NULL DEFAULT '',
        vehicle_number TEXT NOT NULL DEFAULT '',
        vehicle_color TEXT NOT NULL DEFAULT '',
        dl_last4 TEXT NOT NULL DEFAULT '',
        vehicle_verified INTEGER NOT NULL DEFAULT 0,
        rating_avg DOUBLE PRECISION NOT NULL DEFAULT 5.0,
        rating_count INTEGER NOT NULL DEFAULT 0,
        rides_completed INTEGER NOT NULL DEFAULT 0,
        co2_saved_kg DOUBLE PRECISION NOT NULL DEFAULT 0.0,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.sessions (
        token TEXT PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.registration_otps (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        corp_email TEXT NOT NULL,
        company_name TEXT NOT NULL,
        designation TEXT NOT NULL DEFAULT '',
        employee_id TEXT NOT NULL DEFAULT '',
        full_name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        phone TEXT NOT NULL,
        gender TEXT NOT NULL,
        code TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.gmail_approval_requests (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        full_name TEXT NOT NULL,
        phone TEXT NOT NULL,
        gender TEXT NOT NULL DEFAULT 'Prefer not to say',
        company_name TEXT NOT NULL,
        designation TEXT NOT NULL,
        employee_id TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        admin_note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        reviewed_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.rides (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        driver_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        start_location_text TEXT NOT NULL,
        start_lat DOUBLE PRECISION,
        start_lng DOUBLE PRECISION,
        dest_location_text TEXT NOT NULL,
        dest_lat DOUBLE PRECISION,
        dest_lng DOUBLE PRECISION,
        ride_date TEXT NOT NULL,
        departure_time TEXT NOT NULL,
        recurring_days_json TEXT NOT NULL DEFAULT '[]',
        vehicle_type TEXT NOT NULL DEFAULT 'car',
        vehicle_model TEXT NOT NULL,
        vehicle_number TEXT NOT NULL,
        total_seats INTEGER NOT NULL,
        available_seats INTEGER NOT NULL,
        price_per_seat INTEGER NOT NULL,
        distance_km DOUBLE PRECISION NOT NULL,
        est_minutes INTEGER NOT NULL,
        max_wait_mins INTEGER NOT NULL DEFAULT 3,
        penalty_inr INTEGER NOT NULL DEFAULT 30,
        driver_arrived INTEGER NOT NULL DEFAULT 0,
        driver_arrived_at TEXT NOT NULL DEFAULT '',
        women_only INTEGER NOT NULL DEFAULT 0,
        instant_book INTEGER NOT NULL DEFAULT 0,
        ac_available INTEGER NOT NULL DEFAULT 1,
        notes TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.bookings (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        ride_id BIGINT NOT NULL REFERENCES public.rides(id) ON DELETE CASCADE,
        rider_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        seats INTEGER NOT NULL DEFAULT 1,
        pickup_note TEXT NOT NULL DEFAULT '',
        total_price INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        penalty_charged INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.penalties (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        booking_id BIGINT NOT NULL REFERENCES public.bookings(id) ON DELETE CASCADE,
        ride_id BIGINT NOT NULL REFERENCES public.rides(id) ON DELETE CASCADE,
        driver_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        amount_inr INTEGER NOT NULL,
        reason TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'unpaid',
        created_at TEXT NOT NULL,
        paid_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.ride_messages (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        ride_id BIGINT NOT NULL REFERENCES public.rides(id) ON DELETE CASCADE,
        sender_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        message TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.reviews (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        ride_id BIGINT NOT NULL REFERENCES public.rides(id) ON DELETE CASCADE,
        reviewer_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        reviewee_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        rating INTEGER NOT NULL,
        comment TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        UNIQUE(ride_id, reviewer_id, reviewee_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.coffee_tips (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id BIGINT REFERENCES public.users(id) ON DELETE SET NULL,
        supporter_name TEXT NOT NULL,
        amount_inr INTEGER NOT NULL,
        message TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_sessions_user ON public.sessions(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_rides_date_status ON public.rides(ride_date, status)",
    "CREATE INDEX IF NOT EXISTS idx_rides_driver ON public.rides(driver_id)",
    "CREATE INDEX IF NOT EXISTS idx_bookings_ride ON public.bookings(ride_id)",
    "CREATE INDEX IF NOT EXISTS idx_bookings_rider ON public.bookings(rider_id)",
    "CREATE INDEX IF NOT EXISTS idx_penalties_user ON public.penalties(user_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_messages_ride ON public.ride_messages(ride_id)",
    "CREATE INDEX IF NOT EXISTS idx_reviews_reviewee ON public.reviews(reviewee_id)",
    # Lock down PostgREST public Data API via RLS (Python backend connects directly with database role)
    "ALTER TABLE public.users ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.sessions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.registration_otps ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.gmail_approval_requests ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.rides ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.bookings ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.penalties ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.ride_messages ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.reviews ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.coffee_tips ENABLE ROW LEVEL SECURITY",
]


def _ensure_sqlite_migrations(conn: sqlite3.Connection):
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
    conn.commit()


def init_db(db_path: str = None):
    """Initialize SQLite or PostgreSQL schema cleanly."""
    conn = get_conn(db_path)
    try:
        if _use_postgres(db_path):
            for stmt in POSTGRES_SCHEMA_STATEMENTS:
                conn.execute(stmt)
            conn.commit()
        else:
            conn.executescript(SQLITE_SCHEMA_SQL)
            conn.commit()
            _ensure_sqlite_migrations(conn)
    finally:
        conn.close()

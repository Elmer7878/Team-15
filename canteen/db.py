"""SQLite access layer: connection helper, schema, and small utilities."""

import sqlite3
import time

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS windows (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    serve_seconds INTEGER NOT NULL,
    staff INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1,
    last_report INTEGER
);
CREATE TABLE IF NOT EXISTS dishes (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    prep_seconds INTEGER NOT NULL,
    sold_7d INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    customer TEXT NOT NULL,
    window_id INTEGER REFERENCES windows(id),
    status TEXT NOT NULL,
    pickup_slot INTEGER NOT NULL,
    promised_ready INTEGER NOT NULL,
    prep_seconds INTEGER NOT NULL,
    total_cents INTEGER NOT NULL,
    channel TEXT NOT NULL DEFAULT 'MINIAPP',
    created_at INTEGER NOT NULL,
    paid_at INTEGER,
    ready_at INTEGER,
    picked_at INTEGER,
    note TEXT
);
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id INTEGER NOT NULL REFERENCES dishes(id),
    name TEXT NOT NULL,
    qty INTEGER NOT NULL CHECK(qty BETWEEN 1 AND 10),
    unit_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    at INTEGER NOT NULL,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS serve_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    window_id INTEGER NOT NULL,
    served_at INTEGER NOT NULL,
    seconds INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_window ON orders(window_id, status);
CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_slot ON orders(pickup_slot, status);
CREATE INDEX IF NOT EXISTS idx_serve_window ON serve_log(window_id, served_at);
"""


def connect():
    """Open one connection per request; WAL supports concurrent readers."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(reset=False):
    """Create the schema; reset removes only the configured demo database."""
    if reset:
        for suffix in ("", "-wal", "-shm"):
            path = config.DB_PATH.with_suffix(config.DB_PATH.suffix + suffix)
            if path.exists():
                path.unlink()
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def dict_rows(rows):
    return [dict(row) for row in rows]


def start_of_day(ts=None):
    ts = time.time() if ts is None else ts
    lt = time.localtime(ts)
    return int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)))


def hhmm(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def day_key(ts=None):
    return time.strftime("%Y-%m-%d", time.localtime(time.time() if ts is None else ts))

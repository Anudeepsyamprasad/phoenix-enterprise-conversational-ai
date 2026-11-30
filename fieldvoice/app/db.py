"""SQLite storage for the FieldVoice demo backend.

This is the "real backend action" part of the demo: jobs, van stock,
payments, supervisor approvals and an action log, all in one small
SQLite file. Swap it for Cloud SQL (PostgreSQL) later without touching
the voice code.
"""

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

DB_PATH = os.environ.get("FIELDVOICE_DB", os.path.join(os.path.dirname(__file__), "fieldvoice.db"))

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA foreign_keys = ON")
    return _conn


def query(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in conn().execute(sql, params).fetchall()]


def one(sql: str, params: tuple = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> int:
    with _lock:
        cur = conn().execute(sql, params)
        return cur.lastrowid


def transaction(statements: list[tuple[str, tuple]]) -> None:
    """Run several writes all-or-nothing."""
    with _lock:
        c = conn()
        c.execute("BEGIN")
        try:
            for sql, params in statements:
                c.execute(sql, params)
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    customer TEXT NOT NULL,
    phone TEXT NOT NULL,
    address TEXT NOT NULL,
    appliance TEXT NOT NULL,
    complaint TEXT NOT NULL,
    technician TEXT NOT NULL,
    van_id TEXT NOT NULL,
    visit_charge INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
);
CREATE TABLE IF NOT EXISTS van_stock (
    van_id TEXT NOT NULL,
    sku TEXT NOT NULL,
    name TEXT NOT NULL,
    aliases TEXT NOT NULL,
    qty REAL NOT NULL,
    unit TEXT NOT NULL,
    unit_price INTEGER NOT NULL,
    PRIMARY KEY (van_id, sku)
);
CREATE TABLE IF NOT EXISTS drafts (
    job_id TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    needs_approval INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    discount INTEGER NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS closures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    data TEXT NOT NULL,
    total INTEGER NOT NULL,
    payment_mode TEXT NOT NULL,
    created_at TEXT NOT NULL,
    voided INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    job_id TEXT,
    summary TEXT NOT NULL,
    data TEXT NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    value REAL NOT NULL,
    note TEXT
);
"""

SEED_JOBS = [
    # id, customer, phone, address, appliance, complaint, technician, van, visit charge
    ("JOB-1042", "Lakshmi Prasanna", "+91 98480 11042", "Flat 302, Sri Sai Residency, Benz Circle, Vijayawada",
     "Voltas 1.5 ton split AC", "Not cooling, outdoor unit humming", "Ravi Kumar", "VAN-07", 399),
    ("JOB-1043", "Mohammed Irfan", "+91 90000 21043", "Plot 17, Road 4, Kukatpally, Hyderabad",
     "LG 1 ton inverter split AC", "Error code CH38 on display", "Ravi Kumar", "VAN-07", 399),
    ("JOB-1044", "Sunitha Reddy", "+91 94400 31044", "H.No 8-2-110, Dwaraka Nagar, Visakhapatnam",
     "Samsung 253 L refrigerator", "Not cooling, frost on back panel", "Ravi Kumar", "VAN-07", 299),
]

SEED_STOCK = [
    # sku, name, aliases (comma separated, include Telugu/colloquial words), qty, unit, unit price
    ("CAP-35", "Fan capacitor 35+2.5 uF", "capacitor,cap,35 mfd,35 uf,కెపాసిటర్", 4, "pc", 350),
    ("CAP-45", "Compressor capacitor 45 uF", "45 uf,45 mfd,compressor capacitor", 2, "pc", 450),
    ("GAS-R32", "R32 refrigerant gas", "gas,r32,refrigerant,గ్యాస్,gas refill,gas filling", 3.0, "kg", 900),
    ("GAS-R410", "R410A refrigerant gas", "r410,410", 1.5, "kg", 1100),
    ("PIPE-CU", "Copper pipe 1/4 inch", "copper pipe,pipe,పైపు", 6, "m", 260),
    ("RELAY-PTC", "Fridge PTC relay", "relay,ptc,starter relay", 3, "pc", 280),
    ("SENSOR-THM", "Thermistor sensor", "sensor,thermistor,temperature sensor", 2, "pc", 320),
    ("CLEAN-JET", "Jet service (indoor + outdoor)", "jet service,service,cleaning,సర్వీస్", 99, "job", 499),
]

# Technicians may give up to this discount themselves; above it, a supervisor must approve.
TECH_DISCOUNT_LIMIT = int(os.environ.get("TECH_DISCOUNT_LIMIT", "200"))


def init(reset: bool = False) -> None:
    c = conn()
    with _lock:
        if reset:
            for t in ["jobs", "van_stock", "drafts", "approvals", "closures", "actions", "metrics"]:
                c.execute(f"DROP TABLE IF EXISTS {t}")
        c.executescript(SCHEMA)
        if c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0:
            c.executemany("INSERT INTO jobs (id, customer, phone, address, appliance, complaint, technician, van_id, "
                          "visit_charge) VALUES (?,?,?,?,?,?,?,?,?)", SEED_JOBS)
            c.executemany("INSERT INTO van_stock (van_id, sku, name, aliases, qty, unit, unit_price) "
                          "VALUES ('VAN-07',?,?,?,?,?,?)", SEED_STOCK)


def log_action(kind: str, job_id: str | None, summary: str, data: dict) -> int:
    return execute("INSERT INTO actions (ts, kind, job_id, summary, data) VALUES (?,?,?,?,?)",
                   (now_iso(), kind, job_id, summary, json.dumps(data, ensure_ascii=False)))


def record_metric(kind: str, value: float, note: str = "") -> None:
    execute("INSERT INTO metrics (ts, kind, value, note) VALUES (?,?,?,?)", (now_iso(), kind, value, note))

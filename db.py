# db.py - stores factories, machines and breakdowns.
# Online: set DATABASE_URL (a Postgres link) and data lives in that database.
# On your laptop (no DATABASE_URL): data lives in the small file machinemitra.db.
import datetime as dt
import hashlib
import os
import random
import secrets
import sqlite3
import threading
from pathlib import Path

DB_FILE = Path(__file__).parent / "machinemitra.db"


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:  # Streamlit Cloud keeps it in Secrets; read it from there too
        try:
            import streamlit as st
            url = str(st.secrets.get("DATABASE_URL", "")).strip()
        except Exception:
            url = ""
    return url


DATABASE_URL = _database_url()
PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

# All times are Indian time, even when the online server runs on UTC.
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")


def now_dt() -> dt.datetime:
    return dt.datetime.now(IST).replace(tzinfo=None)


def today() -> dt.date:
    return now_dt().date()

SCHEMA = """
CREATE TABLE IF NOT EXISTS factories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    owner TEXT DEFAULT '',
    whatsapp TEXT DEFAULT '',
    loss_per_hour INTEGER DEFAULT 1500,
    language TEXT DEFAULT 'English',
    app_url TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS machines (
    id INTEGER PRIMARY KEY,
    factory_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    type TEXT DEFAULT '',
    last_service TEXT,
    service_every_days INTEGER DEFAULT 90
);
CREATE TABLE IF NOT EXISTS breakdowns (
    id INTEGER PRIMARY KEY,
    machine_id INTEGER NOT NULL,
    problem TEXT NOT NULL,
    note TEXT DEFAULT '',
    photo BLOB,
    reported_by TEXT DEFAULT '',
    reported_at TEXT NOT NULL,
    fixed_at TEXT,
    fixed_by TEXT DEFAULT '',
    fix_note TEXT DEFAULT '',
    cost INTEGER DEFAULT 0
);
"""

PROBLEMS = ["Belt", "Motor", "Oil leak", "Noise / awaaz", "Overheating / garam", "Electrical", "Other"]


def now() -> str:
    return now_dt().isoformat(timespec="minutes")


# Online, opening a new database connection takes ~0.5 s, so we keep ONE connection open and reuse it.
# It runs in autocommit mode (every statement saves at once) and reconnects by itself if the
# database went to sleep or the network dropped.
_pg = None
_pg_lock = threading.Lock()


def _pg_connect():
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, autocommit=True, connect_timeout=15,
                           keepalives=1, keepalives_idle=60)


class _Con:
    """One small wrapper so the same code works with SQLite (laptop) and Postgres (online)."""

    def __init__(self):
        if not PG:
            self.raw = sqlite3.connect(DB_FILE)
            self.raw.row_factory = sqlite3.Row

    def execute(self, sql, params=()):
        if not PG:
            return self.raw.execute(sql, params)
        global _pg
        import psycopg
        sql = sql.replace("?", "%s")
        with _pg_lock:
            for attempt in (1, 2):
                try:
                    if _pg is None or _pg.closed:
                        _pg = _pg_connect()
                    return _pg.execute(sql, params)
                except psycopg.OperationalError:
                    _pg = None  # connection was lost: open a fresh one and try once more
                    if attempt == 2:
                        raise

    def insert(self, sql, params=()) -> int:
        """Run an INSERT and return the new row's id."""
        if PG:
            return self.execute(sql + " RETURNING id", params).fetchone()["id"]
        return self.execute(sql, params).lastrowid

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        if PG:
            return  # autocommit: already saved
        if exc_type:
            self.raw.rollback()
        else:
            self.raw.commit()
        self.raw.close()


def connect() -> _Con:
    return _Con()


DEMO_PIN = "1234"


def init():
    with connect() as con:
        schema = SCHEMA
        if PG:
            schema = schema.replace("id INTEGER PRIMARY KEY", "id SERIAL PRIMARY KEY").replace("BLOB", "BYTEA")
        for stmt in schema.split(";"):
            if stmt.strip():
                con.execute(stmt)
        new_cols = {"pin_hash": "TEXT DEFAULT ''", "worker_lang": "TEXT DEFAULT 'en'",
                    "failed_logins": "INTEGER DEFAULT 0", "locked_until": "TEXT DEFAULT ''"}
        if PG:
            for col, kind in new_cols.items():
                con.execute(f"ALTER TABLE factories ADD COLUMN IF NOT EXISTS {col} {kind}")
        else:
            cols = [r["name"] for r in con.execute("PRAGMA table_info(factories)")]
            for col, kind in new_cols.items():
                if col not in cols:  # upgrade older databases
                    con.execute(f"ALTER TABLE factories ADD COLUMN {col} {kind}")
        if con.execute("SELECT COUNT(*) AS n FROM factories").fetchone()["n"] == 0:
            _seed_demo(con)
        for row in con.execute("SELECT id FROM factories WHERE pin_hash IS NULL OR pin_hash=''").fetchall():
            con.execute("UPDATE factories SET pin_hash=? WHERE id=?", (_hash_pin(DEMO_PIN), row["id"]))


# ---------- owner PIN ----------
def _hash_pin(pin: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 100_000).hex()
    return f"{salt}${digest}"


def check_pin(fid: int, pin: str) -> bool:
    f = factory(fid)
    if not f or not f["pin_hash"]:
        return False
    salt, _ = f["pin_hash"].split("$", 1)
    return secrets.compare_digest(_hash_pin(pin, salt), f["pin_hash"])


MAX_TRIES, LOCK_MINUTES = 5, 15


def login(fid: int, pin: str) -> str:
    """Check an owner login. Returns 'ok', 'wrong' or 'locked'.
    After 5 wrong PINs the factory is locked for 15 minutes, so nobody can guess PINs online."""
    f = factory(fid)
    if not f:
        return "wrong"
    if (f["locked_until"] or "") > now():
        return "locked"
    if check_pin(fid, pin):
        update_factory(fid, failed_logins=0, locked_until="")
        return "ok"
    tries = (f["failed_logins"] or 0) + 1
    if tries >= MAX_TRIES:
        lock = (now_dt() + dt.timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="minutes")
        update_factory(fid, failed_logins=0, locked_until=lock)
        return "locked"
    update_factory(fid, failed_logins=tries)
    return "wrong"


def set_pin(fid: int, pin: str):
    update_factory(fid, pin_hash=_hash_pin(pin), failed_logins=0, locked_until="")


# ---------- factories ----------
def factories():
    with connect() as con:
        return con.execute("SELECT * FROM factories ORDER BY id").fetchall()


def factory(fid):
    with connect() as con:
        return con.execute("SELECT * FROM factories WHERE id=?", (fid,)).fetchone()


def add_factory(name, pin):
    with connect() as con:
        return con.insert("INSERT INTO factories(name, pin_hash) VALUES (?, ?)", (name, _hash_pin(pin)))


def update_factory(fid, **fields):
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as con:
        con.execute(f"UPDATE factories SET {cols} WHERE id=?", (*fields.values(), fid))


# ---------- machines ----------
def machines(fid):
    with connect() as con:
        return con.execute("SELECT * FROM machines WHERE factory_id=? ORDER BY name", (fid,)).fetchall()


def machine(mid):
    with connect() as con:
        return con.execute("SELECT * FROM machines WHERE id=?", (mid,)).fetchone()


def add_machine(fid, name, mtype, last_service, every_days):
    with connect() as con:
        con.execute(
            "INSERT INTO machines(factory_id, name, type, last_service, service_every_days) VALUES (?,?,?,?,?)",
            (fid, name, mtype, last_service, every_days),
        )


def mark_serviced(mid):
    with connect() as con:
        con.execute("UPDATE machines SET last_service=? WHERE id=?", (today().isoformat(), mid))


def delete_machine(mid):
    with connect() as con:
        con.execute("DELETE FROM breakdowns WHERE machine_id=?", (mid,))
        con.execute("DELETE FROM machines WHERE id=?", (mid,))


def service_due_date(m) -> dt.date | None:
    if not m["last_service"]:
        return None
    return dt.date.fromisoformat(m["last_service"]) + dt.timedelta(days=m["service_every_days"])


# ---------- breakdowns ----------
def open_breakdown(mid):
    with connect() as con:
        return con.execute(
            "SELECT * FROM breakdowns WHERE machine_id=? AND fixed_at IS NULL ORDER BY id DESC", (mid,)
        ).fetchone()


def open_breakdowns(fid) -> dict:
    """All machines of a factory that are down right now, in ONE query: {machine_id: breakdown}."""
    with connect() as con:
        rows = con.execute(
            """SELECT b.* FROM breakdowns b JOIN machines m ON m.id = b.machine_id
               WHERE m.factory_id=? AND b.fixed_at IS NULL ORDER BY b.id""", (fid,)
        ).fetchall()
    return {r["machine_id"]: r for r in rows}


def report(mid, problem, note, photo, reported_by):
    with connect() as con:
        con.execute(
            "INSERT INTO breakdowns(machine_id, problem, note, photo, reported_by, reported_at) VALUES (?,?,?,?,?,?)",
            (mid, problem, note, photo, reported_by, now()),
        )


def fix(bid, fixed_by, fix_note, cost):
    with connect() as con:
        con.execute(
            "UPDATE breakdowns SET fixed_at=?, fixed_by=?, fix_note=?, cost=? WHERE id=?",
            (now(), fixed_by, fix_note, cost, bid),
        )


def breakdowns(fid, days=30):
    since = (now_dt() - dt.timedelta(days=days)).isoformat(timespec="minutes")
    with connect() as con:
        return con.execute(
            """SELECT b.*, m.name AS machine_name FROM breakdowns b
               JOIN machines m ON m.id = b.machine_id
               WHERE m.factory_id=? AND b.reported_at >= ?
               ORDER BY b.reported_at DESC""",
            (fid, since),
        ).fetchall()


def downtime_hours(b) -> float:
    start = dt.datetime.fromisoformat(b["reported_at"])
    end = dt.datetime.fromisoformat(b["fixed_at"]) if b["fixed_at"] else now_dt()
    return max((end - start).total_seconds() / 3600, 0)


# ---------- demo data ----------
def _seed_demo(con):
    fid = con.insert(
        "INSERT INTO factories(name, owner, loss_per_hour) VALUES (?,?,?)",
        ("Sharma Engineering (demo)", "Mr. Sharma", 1500),
    )
    day0 = today()
    demo = [
        ("Lathe 1", "Lathe", 40), ("Lathe 3", "Lathe", 70), ("CNC 1", "CNC", 85),
        ("Drill 2", "Drilling", 20), ("Compressor", "Compressor", 95),
    ]
    ids = {}
    for name, mtype, days_ago in demo:
        ids[name] = con.insert(
            "INSERT INTO machines(factory_id, name, type, last_service, service_every_days) VALUES (?,?,?,?,90)",
            (fid, name, mtype, (day0 - dt.timedelta(days=days_ago)).isoformat()),
        )

    rng = random.Random(7)
    workers, fixers = ["Ramesh", "Ajay", "Sunil", "Imran"], ["Suresh", "Prakash"]
    history = [("Lathe 3", "Belt")] * 4 + [("CNC 1", "Overheating / garam")] * 2 + [
        ("Compressor", "Oil leak"), ("Lathe 1", "Motor"), ("Drill 2", "Electrical"), ("Lathe 3", "Noise / awaaz"),
    ]
    for name, problem in history:
        start = now_dt() - dt.timedelta(days=rng.randint(2, 28), hours=rng.randint(0, 8))
        end = start + dt.timedelta(minutes=rng.randint(40, 300))
        con.execute(
            """INSERT INTO breakdowns(machine_id, problem, reported_by, reported_at, fixed_at, fixed_by, fix_note, cost)
               VALUES (?,?,?,?,?,?,?,?)""",
            (ids[name], problem, rng.choice(workers), start.isoformat(timespec="minutes"),
             end.isoformat(timespec="minutes"), rng.choice(fixers), "Repaired / replaced part", rng.choice([0, 300, 800, 1500])),
        )
    # one machine is down right now
    con.execute(
        "INSERT INTO breakdowns(machine_id, problem, reported_by, reported_at) VALUES (?,?,?,?)",
        (ids["Lathe 3"], "Belt", "Ramesh",
         (now_dt() - dt.timedelta(minutes=45)).isoformat(timespec="minutes")),
    )

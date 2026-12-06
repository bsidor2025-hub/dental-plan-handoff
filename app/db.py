"""SQLite storage: C2 source store, C5 plan record, C8 audit log, and the mock practice data."""
import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, dob TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS xrays (           -- mock X-ray inventory read through C7
    id INTEGER PRIMARY KEY, patient_id TEXT NOT NULL, kind TEXT NOT NULL,
    tooth INTEGER, taken_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (         -- C2: the dictation, kept unchanged
    id INTEGER PRIMARY KEY, patient_id TEXT NOT NULL, visit_id TEXT NOT NULL,
    text TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
    raw_transcript TEXT,                     -- what the speech recognizer heard, before any edit
    capture_method TEXT NOT NULL DEFAULT 'typed'
);
CREATE TRIGGER IF NOT EXISTS sources_immutable BEFORE UPDATE ON sources
BEGIN SELECT RAISE(ABORT, 'sources are kept unchanged'); END;

CREATE TABLE IF NOT EXISTS plans (           -- C5
    id INTEGER PRIMARY KEY, group_id INTEGER, version INTEGER NOT NULL,
    patient_id TEXT NOT NULL, visit_id TEXT NOT NULL, source_id INTEGER NOT NULL,
    status TEXT NOT NULL, note TEXT,
    rules_version TEXT, model_version TEXT,
    confirmed_by TEXT, confirmed_at TEXT, authorized_by TEXT,  -- who marked it reviewed, on whose authorization
    delivery_attempts INTEGER NOT NULL DEFAULT 0, delivered_at TEXT,
    superseded_by INTEGER, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL, position INTEGER NOT NULL,
    tooth INTEGER, procedure TEXT, excerpt_start INTEGER, excerpt_end INTEGER,
    origin TEXT NOT NULL, flag TEXT,
    xray_required TEXT, xray_status TEXT NOT NULL, xray_note TEXT,
    price REAL
);
CREATE TABLE IF NOT EXISTS audit (           -- C8, append-only
    id INTEGER PRIMARY KEY, ts TEXT NOT NULL, username TEXT NOT NULL, role TEXT NOT NULL,
    action TEXT NOT NULL, outcome TEXT NOT NULL, plan_id INTEGER,
    from_status TEXT, to_status TEXT, detail TEXT, before_value TEXT, after_value TEXT,
    rules_version TEXT, model_version TEXT
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;

CREATE TABLE IF NOT EXISTS coordinator_queue (  -- what the mock practice software received
    id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL, payload TEXT NOT NULL, received_at TEXT NOT NULL
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(sources)")}
    if "raw_transcript" not in cols:  # databases created before speech capture
        conn.execute("ALTER TABLE sources ADD COLUMN raw_transcript TEXT")
        conn.execute("ALTER TABLE sources ADD COLUMN capture_method TEXT NOT NULL DEFAULT 'typed'")
    if "authorized_by" not in {r["name"] for r in conn.execute("PRAGMA table_info(plans)")}:
        conn.execute("ALTER TABLE plans ADD COLUMN authorized_by TEXT")  # databases before the review workflow
        conn.execute("UPDATE plans SET status='Needs review' WHERE status='Needs dentist attention'")
        conn.execute("UPDATE plans SET status='Reviewed' WHERE status='Confirmed'")
    if "before_value" not in {r["name"] for r in conn.execute("PRAGMA table_info(audit)")}:
        conn.execute("ALTER TABLE audit ADD COLUMN before_value TEXT")
        conn.execute("ALTER TABLE audit ADD COLUMN after_value TEXT")
    return conn


def seed(conn: sqlite3.Connection, seed_file: str | Path) -> None:
    """Load synthetic patients and X-rays once (NFR-11: synthetic data only)."""
    if conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]:
        return
    data = json.loads(Path(seed_file).read_text(encoding="utf-8"))
    for p in data["patients"]:
        conn.execute("INSERT INTO patients VALUES (?,?,?)", (p["id"], p["name"], p["dob"]))
    for x in data["xrays"]:
        conn.execute(
            "INSERT INTO xrays (patient_id, kind, tooth, taken_on) VALUES (?,?,?,?)",
            (x["patient_id"], x["kind"], x.get("tooth"), x["taken_on"]),
        )

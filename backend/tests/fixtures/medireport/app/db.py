"""SQLite storage for patients and their lab reports."""
import sqlite3
from datetime import datetime

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY,
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    test_name TEXT NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def add_patient(conn, name: str, phone: str) -> int:
    cur = conn.execute("INSERT INTO patients (name, phone) VALUES (?, ?)", (name, phone))
    conn.commit()
    return cur.lastrowid


def add_report(conn, patient_id: int, test_name: str, result: str, created_at: datetime | None = None) -> int:
    ts = (created_at or datetime.now()).isoformat(timespec="seconds")
    cur = conn.execute(
        "INSERT INTO reports (patient_id, test_name, result, created_at) VALUES (?, ?, ?, ?)",
        (patient_id, test_name, result, ts),
    )
    conn.commit()
    return cur.lastrowid


def get_report(conn, report_id: int):
    return conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()


def list_reports(conn, patient_id: int):
    return conn.execute(
        "SELECT id, test_name, created_at FROM reports WHERE patient_id = ? ORDER BY created_at DESC", (patient_id,)
    ).fetchall()


def get_patient(conn, patient_id: int):
    return conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()

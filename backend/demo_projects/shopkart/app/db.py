"""SQLite persistence for ShopKart orders."""
from __future__ import annotations

import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    total REAL NOT NULL,
    payment_method TEXT NOT NULL DEFAULT 'upi',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def db_path() -> str:
    url = os.environ.get("DATABASE_URL", "sqlite:///shopkart.db")
    return url.replace("sqlite:///", "")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def create_order(conn: sqlite3.Connection, user_id: int, total: float, payment_method: str = "upi") -> int:
    cur = conn.execute(
        "INSERT INTO orders (user_id, total, payment_method) VALUES (?, ?, ?)",
        (user_id, total, payment_method),
    )
    conn.commit()
    return int(cur.lastrowid)


def get_order(conn: sqlite3.Connection, order_id: int) -> dict | None:
    row = conn.execute("SELECT id, user_id, total, payment_method FROM orders WHERE id = ?", (order_id,)).fetchone()
    return dict(row) if row else None


def get_order_history(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT id, total, payment_method, created FROM orders WHERE user_id = ? ORDER BY created DESC",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]

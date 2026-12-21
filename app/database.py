"""SQLite storage for the uploaded payments.

One table, one row per invoice or payment. A new upload replaces the old data,
because an export from the accounting system is always a complete snapshot.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from app.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS payments (
    id            INTEGER PRIMARY KEY,
    invoice_date  TEXT NOT NULL,         -- 'YYYY-MM-DD'
    due_date      TEXT NOT NULL,
    paid_date     TEXT,                  -- NULL = still open
    counterparty  TEXT NOT NULL,
    category      TEXT NOT NULL,
    amount        REAL NOT NULL,         -- + money in, - money out, in the original currency
    currency      TEXT NOT NULL
);
"""
DATE_COLUMNS = ["invoice_date", "due_date", "paid_date"]


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(SCHEMA)
    return conn


def replace_payments(data: pd.DataFrame, path: Path | None = None) -> int:
    rows = data.copy()
    for column in DATE_COLUMNS:
        rows[column] = rows[column].dt.strftime("%Y-%m-%d").where(rows[column].notna(), None)
    with closing(connect(path)) as conn, conn:  # "with conn" = one transaction: all rows or none
        conn.execute("DELETE FROM payments")
        conn.executemany(
            "INSERT INTO payments (invoice_date, due_date, paid_date, counterparty, category, amount, currency) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows[["invoice_date", "due_date", "paid_date", "counterparty", "category", "amount", "currency"]]
            .itertuples(index=False, name=None),
        )
    return len(rows)


def load_payments(path: Path | None = None) -> pd.DataFrame:
    with closing(connect(path)) as conn:
        data = pd.read_sql_query("SELECT * FROM payments ORDER BY invoice_date, id", conn)
    for column in DATE_COLUMNS:
        data[column] = pd.to_datetime(data[column])
    return data


def has_data(path: Path | None = None) -> bool:
    with closing(connect(path)) as conn:
        return conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] > 0

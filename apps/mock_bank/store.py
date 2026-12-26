"""The mock bank's own books, kept in SQLite so they survive a restart."""

import csv
import io
import sqlite3
import threading
import time
from typing import Any


class BankStore:
    def __init__(self, path: str) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS movements (reference TEXT PRIMARY KEY, type TEXT, "
            "amount_paise INTEGER, status TEXT, bank_reference TEXT, booked_at REAL)"
        )

    def get(self, reference: str) -> dict[str, Any] | None:
        with self.lock:
            row = self.db.execute(
                "SELECT * FROM movements WHERE reference = ?", (reference,)
            ).fetchone()
        return dict(row) if row else None

    def book(self, reference: str, kind: str, amount_paise: int, status: str) -> dict[str, Any]:
        """Idempotent on the reference: a second call returns the first result."""
        with self.lock:
            self.db.execute(
                "INSERT OR IGNORE INTO movements VALUES (?, ?, ?, ?, ?, ?)",
                (reference, kind, amount_paise, status, f"BNK{reference[-12:]}", time.time()),
            )
        saved = self.get(reference)
        assert saved is not None
        return saved

    def statement(self, plant_errors: bool) -> str:
        with self.lock:
            rows = [dict(r) for r in self.db.execute(
                "SELECT * FROM movements WHERE status = 'SUCCESS' ORDER BY booked_at"
            )]
        if plant_errors:
            rows = plant(rows)
        out = io.StringIO()
        fields = ["reference", "type", "amount_paise", "status", "bank_reference"]
        writer = csv.DictWriter(out, fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        return out.getvalue()


def plant(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add one error of each kind, using the latest payments where possible."""
    rows = [dict(row) for row in rows]
    payments = [row for row in rows if row["type"] == "PAYMENT"][-4:]
    if len(payments) > 0:
        payments[0]["amount_paise"] += 100
    if len(payments) > 1:
        payments[1]["status"] = "DECLINED"
    if len(payments) > 2:
        rows.append(dict(payments[2]))
    if len(payments) > 3:
        rows.remove(payments[3])
    rows.append({"reference": "PAY-not-in-our-books", "type": "PAYMENT", "amount_paise": 77700,
                 "status": "SUCCESS", "bank_reference": "BNKSTRAY"})
    return rows

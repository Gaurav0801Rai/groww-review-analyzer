"""
SQLite-backed run ledger.

Tables
------
runs       – one row per orchestrator run; unique on (product, iso_week) when status=completed.
deliveries – channel delivery details keyed to a run_id.
"""
import sqlite3
import logging
import os
from typing import Optional, List
from datetime import datetime, timezone

from pulse.ledger.models import RunRecord, DeliveryRecord

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "pulse_ledger.db"
)


class LedgerStore:
    """Manages run history and delivery audit records."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        logger.info(f"LedgerStore initialised at: {db_path}")

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id         TEXT PRIMARY KEY,
                product        TEXT NOT NULL,
                iso_week       TEXT NOT NULL,
                status         TEXT NOT NULL DEFAULT 'pending',
                review_count   INTEGER DEFAULT 0,
                window_weeks   INTEGER DEFAULT 0,
                started_at     TEXT NOT NULL,
                completed_at   TEXT,
                error_message  TEXT
            );

            CREATE UNIQUE INDEX IF NOT EXISTS ux_runs_product_week_completed
                ON runs (product, iso_week)
                WHERE status = 'completed';

            CREATE TABLE IF NOT EXISTS deliveries (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id           TEXT NOT NULL REFERENCES runs(run_id),
                channel          TEXT NOT NULL,
                external_id      TEXT NOT NULL,
                url              TEXT,
                idempotency_key  TEXT
            );
            """
        )
        self._conn.commit()

    # ─── Run CRUD ──────────────────────────────────────────────────────────────

    def create_run(self, run: RunRecord) -> None:
        """Insert a new pending run record."""
        self._conn.execute(
            """
            INSERT OR IGNORE INTO runs
                (run_id, product, iso_week, status, review_count, window_weeks, started_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run.run_id,
                run.product,
                run.iso_week,
                run.status,
                run.review_count,
                run.window_weeks,
                run.started_at or datetime.now(timezone.utc).isoformat(),
            ),
        )
        self._conn.commit()
        logger.debug(f"Created run record: {run.run_id}")

    def mark_completed(
        self,
        run_id: str,
        review_count: int,
        window_weeks: int,
    ) -> None:
        """Mark a run as completed with final counts."""
        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE runs
            SET status='completed', review_count=?, window_weeks=?, completed_at=?
            WHERE run_id=?
            """,
            (review_count, window_weeks, now, run_id),
        )
        self._conn.commit()
        logger.info(f"Run {run_id} marked completed.")

    def mark_failed(self, run_id: str, error_message: str) -> None:
        """Mark a run as failed and store the error message."""
        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            UPDATE runs
            SET status='failed', completed_at=?, error_message=?
            WHERE run_id=?
            """,
            (now, error_message, run_id),
        )
        self._conn.commit()
        logger.warning(f"Run {run_id} marked failed: {error_message}")

    def get_completed_run(self, product: str, iso_week: str) -> Optional[RunRecord]:
        """Return a completed run for (product, iso_week), or None."""
        row = self._conn.execute(
            "SELECT * FROM runs WHERE product=? AND iso_week=? AND status='completed'",
            (product, iso_week),
        ).fetchone()
        if row:
            return RunRecord(**dict(row))
        return None

    def get_run(self, run_id: str) -> Optional[RunRecord]:
        row = self._conn.execute(
            "SELECT * FROM runs WHERE run_id=?", (run_id,)
        ).fetchone()
        if row:
            return RunRecord(**dict(row))
        return None

    def list_runs(self, product: Optional[str] = None, limit: int = 20) -> List[RunRecord]:
        if product:
            rows = self._conn.execute(
                "SELECT * FROM runs WHERE product=? ORDER BY started_at DESC LIMIT ?",
                (product, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [RunRecord(**dict(r)) for r in rows]

    # ─── Delivery CRUD ─────────────────────────────────────────────────────────

    def record_delivery(self, delivery: DeliveryRecord) -> None:
        """Persist a delivery record linked to a run."""
        self._conn.execute(
            """
            INSERT INTO deliveries (run_id, channel, external_id, url, idempotency_key)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                delivery.run_id,
                delivery.channel,
                delivery.external_id,
                delivery.url,
                delivery.idempotency_key,
            ),
        )
        self._conn.commit()
        logger.debug(f"Recorded delivery: channel={delivery.channel} id={delivery.external_id}")

    def get_deliveries(self, run_id: str) -> List[DeliveryRecord]:
        rows = self._conn.execute(
            "SELECT * FROM deliveries WHERE run_id=?", (run_id,)
        ).fetchall()
        return [DeliveryRecord(**dict(r)) for r in rows]

    def delete_runs_older_than_days(self, days: int = 21) -> List[str]:
        """Delete runs started more than `days` ago and return their run_ids."""
        cursor = self._conn.execute(
            "SELECT run_id FROM runs WHERE datetime(started_at) < datetime('now', ?)",
            (f"-{days} days",),
        )
        run_ids = [row["run_id"] for row in cursor.fetchall()]
        if run_ids:
            # Delete associated deliveries first to satisfy foreign keys
            for run_id in run_ids:
                self._conn.execute("DELETE FROM deliveries WHERE run_id=?", (run_id,))
                self._conn.execute("DELETE FROM runs WHERE run_id=?", (run_id,))
            self._conn.commit()
            logger.info(f"Deleted {len(run_ids)} historical runs older than {days} days from database.")
        return run_ids

    def close(self) -> None:
        self._conn.close()

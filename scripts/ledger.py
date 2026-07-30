"""
ledger.py — SQLite persistence layer for reconciliation findings.
Uses a composite primary key (run_timestamp, finding_id) per ADR-002:
finding_id is stable across runs for the same underlying drift condition,
while run_timestamp preserves a distinct row per run — giving both
idempotency (no duplicate writes within a run) and historical trend data
(the same finding recurring across multiple runs is visible, not collapsed).
"""

import sqlite3
import os
import json
from datetime import datetime, timezone


class Ledger:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_schema()

    def _get_connection(self):
        return sqlite3.connect(self.db_path)

    def _init_schema(self):
        conn = self._get_connection()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS findings (
                    run_timestamp   TEXT NOT NULL,
                    finding_id      TEXT NOT NULL,
                    finding_type    TEXT NOT NULL,
                    identity        TEXT NOT NULL,
                    detail          TEXT NOT NULL,
                    remediated      INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (run_timestamp, finding_id)
                )
            """)
            conn.commit()
        finally:
            conn.close()

    def write_findings(self, findings: list[dict]) -> str:
        """
        Writes a batch of findings for a single reconciliation run.
        Returns the run_timestamp used, so callers (e.g. reconcile.py's
        remediation step) can reference this exact run's rows afterward.
        """
        run_timestamp = datetime.now(timezone.utc).isoformat()

        conn = self._get_connection()
        try:
            for finding in findings:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO findings
                        (run_timestamp, finding_id, finding_type, identity, detail, remediated)
                    VALUES (?, ?, ?, ?, ?, 0)
                    """,
                    (
                        run_timestamp,
                        finding["finding_id"],
                        finding["finding_type"],
                        finding["identity"],
                        json.dumps(finding["detail"]),
                    ),
                )
            conn.commit()
        finally:
            conn.close()

        return run_timestamp

    def get_findings_for_run(self, run_timestamp: str) -> list[dict]:
        """Returns all findings recorded for a specific run."""
        conn = self._get_connection()
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT * FROM findings WHERE run_timestamp = ?",
                (run_timestamp,),
            ).fetchall()
            results = []
            for row in rows:
                d = dict(row)
                d["detail"] = json.loads(d["detail"])
                results.append(d)
            return results
        finally:
            conn.close()

    def get_all_findings(self) -> list[dict]:
        """Returns every row ever written — useful for trend/history queries."""
        conn = self._get_connection()
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute("SELECT * FROM findings ORDER BY run_timestamp DESC").fetchall()
            results = []
            for row in rows:
                d = dict(row)
                d["detail"] = json.loads(d["detail"])
                results.append(d)
            return results
        finally:
            conn.close()

    def mark_remediated(self, run_timestamp: str, finding_id: str):
        """Flips the remediated flag — used by Phase 4.5's remediation logic."""
        conn = self._get_connection()
        try:
            conn.execute(
                "UPDATE findings SET remediated = 1 WHERE run_timestamp = ? AND finding_id = ?",
                (run_timestamp, finding_id),
            )
            conn.commit()
        finally:
            conn.close()
"""Persistent local mission store backed by SQLite."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class MissionStore:
    def __init__(self, path: str | Path = "data/command_center.sqlite3") -> None:
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS mission_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    agent TEXT NOT NULL,
                    action TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_mission_runs_created_at
                ON mission_runs(created_at DESC)
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_mission_runs_status
                ON mission_runs(status)
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA busy_timeout = 10000")
        return db

    def save(self, *, agent: str, action: str, objective: str,
             status: str, result: str) -> int:
        values = {
            "agent": agent,
            "action": action,
            "objective": objective,
            "status": status,
            "result": result,
        }
        for field_name, value in values.items():
            if not isinstance(value, str):
                raise TypeError(f"{field_name} must be a string")
            if not value.strip():
                raise ValueError(f"{field_name} cannot be empty")
        with self._connect() as db:
            cursor = db.execute(
                """INSERT INTO mission_runs
                   (created_at, agent, action, objective, status, result)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (datetime.now(timezone.utc).isoformat(), agent, action,
                 objective, status, result),
            )
            return int(cursor.lastrowid)

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM mission_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(row) for row in rows]

    def count_by_status(self) -> dict[str, int]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT status, COUNT(*) FROM mission_runs GROUP BY status"
            ).fetchall()
            return {str(status): int(count) for status, count in rows}

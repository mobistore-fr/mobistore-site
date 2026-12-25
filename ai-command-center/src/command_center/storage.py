"""Persistent local mission history and queue backed by SQLite."""
import sqlite3
from datetime import datetime, timedelta, timezone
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
            db.execute("""
                CREATE TABLE IF NOT EXISTS mission_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    agent TEXT NOT NULL,
                    action TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result TEXT NOT NULL DEFAULT ''
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_mission_queue_status_id
                ON mission_queue(status, id)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL DEFAULT 'local-owner',
                    session_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL
                )
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(conversation_messages)")}
            if "owner_id" not in columns:
                db.execute("ALTER TABLE conversation_messages ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'local-owner'")
            db.execute("DROP INDEX IF EXISTS idx_conversation_session_id")
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_conversation_owner_session_id
                ON conversation_messages(owner_id, session_id, id DESC)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS notion_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    synced_at TEXT NOT NULL,
                    partial INTEGER NOT NULL,
                    row_count INTEGER NOT NULL,
                    payload TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_notion_snapshots_source_id
                ON notion_snapshots(source, id DESC)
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

    def enqueue(self, *, agent: str, action: str, objective: str) -> int:
        """Persist a mission as pending without executing it."""
        for field_name, value in {
            "agent": agent, "action": action, "objective": objective
        }.items():
            if not isinstance(value, str):
                raise TypeError(f"{field_name} must be a string")
            if not value.strip():
                raise ValueError(f"{field_name} cannot be empty")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            cursor = db.execute(
                """INSERT INTO mission_queue
                   (created_at, updated_at, agent, action, objective, status)
                   VALUES (?, ?, ?, ?, ?, 'pending')""",
                (now, now, agent, action, objective),
            )
            return int(cursor.lastrowid)

    def claim_next(self) -> dict[str, Any] | None:
        """Atomically claim the oldest pending mission for one worker."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM mission_queue WHERE status = 'pending' ORDER BY id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            now = datetime.now(timezone.utc).isoformat()
            db.execute(
                "UPDATE mission_queue SET status = 'running', updated_at = ? WHERE id = ?",
                (now, row[0]),
            )
            db.row_factory = sqlite3.Row
            claimed = db.execute(
                "SELECT * FROM mission_queue WHERE id = ?", (row[0],)
            ).fetchone()
            return dict(claimed)

    def finish_queued(self, queue_id: int, *, status: str, result: str) -> bool:
        """Finish a running queue item; return False if it was not running."""
        if not isinstance(queue_id, int) or isinstance(queue_id, bool) or queue_id < 1:
            raise ValueError("queue_id must be a positive integer")
        if status not in {"completed", "failed", "approval_required", "unsupported"}:
            raise ValueError("invalid terminal queue status")
        if not isinstance(result, str):
            raise TypeError("result must be a string")
        if not result.strip():
            raise ValueError("result cannot be empty")
        with self._connect() as db:
            cursor = db.execute(
                """UPDATE mission_queue SET status = ?, result = ?, updated_at = ?
                   WHERE id = ? AND status = 'running'""",
                (status, result, datetime.now(timezone.utc).isoformat(), queue_id),
            )
            return cursor.rowcount == 1

    def queue_items(self, *, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        allowed = {"pending", "running", "completed", "failed", "approval_required", "unsupported"}
        if status is not None and status not in allowed:
            raise ValueError("invalid queue status")
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            if status is None:
                rows = db.execute(
                    "SELECT * FROM mission_queue ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM mission_queue WHERE status = ? ORDER BY id DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            return [dict(row) for row in rows]

    def count_queue_by_status(self) -> dict[str, int]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT status, COUNT(*) FROM mission_queue GROUP BY status"
            ).fetchall()
            return {str(status): int(count) for status, count in rows}

    def requeue_stale(self, *, older_than_seconds: int = 900) -> int:
        """Return abandoned running items to pending after a worker crash."""
        if (
            not isinstance(older_than_seconds, int)
            or isinstance(older_than_seconds, bool)
            or older_than_seconds < 1
        ):
            raise ValueError("older_than_seconds must be a positive integer")
        cutoff = (datetime.now(timezone.utc) - timedelta(
            seconds=older_than_seconds
        )).isoformat()
        with self._connect() as db:
            cursor = db.execute(
                """UPDATE mission_queue
                   SET status = 'pending', result = '', updated_at = ?
                   WHERE status = 'running' AND updated_at < ?""",
                (datetime.now(timezone.utc).isoformat(), cutoff),
            )
            return cursor.rowcount

    def add_conversation_message(
        self, *, session_id: str, role: str, content: str,
        owner_id: str = "local-owner",
    ) -> int:
        """Persist one user/assistant turn, isolated by an opaque session ID."""
        if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 128:
            raise ValueError("owner_id must be a non-empty string of at most 128 characters")
        if not isinstance(session_id, str) or not session_id.strip() or len(session_id) > 128:
            raise ValueError("session_id must be a non-empty string of at most 128 characters")
        if not isinstance(role, str) or role not in {"user", "assistant"}:
            raise ValueError("role must be 'user' or 'assistant'")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("content must be a non-empty string")
        if len(content) > 20_000:
            raise ValueError("content must not exceed 20000 characters")
        with self._connect() as db:
            cursor = db.execute(
                """INSERT INTO conversation_messages
                   (owner_id, session_id, created_at, role, content) VALUES (?, ?, ?, ?, ?)""",
                (owner_id, session_id, datetime.now(timezone.utc).isoformat(), role, content),
            )
            return int(cursor.lastrowid)

    def conversation_history(
        self, *, session_id: str, limit: int = 20,
        owner_id: str = "local-owner",
    ) -> list[dict[str, Any]]:
        """Return the newest bounded message window in chronological order."""
        if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 128:
            raise ValueError("owner_id must be a non-empty string of at most 128 characters")
        if not isinstance(session_id, str) or not session_id.strip() or len(session_id) > 128:
            raise ValueError("session_id must be a non-empty string of at most 128 characters")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """SELECT id, owner_id, session_id, created_at, role, content
                   FROM conversation_messages
                   WHERE owner_id = ? AND session_id = ?
                   ORDER BY id DESC LIMIT ?""",
                (owner_id, session_id, limit),
            ).fetchall()
            return [dict(row) for row in reversed(rows)]

    def delete_conversation(self, *, session_id: str, owner_id: str = "local-owner") -> int:
        """Delete every stored message for one owner/session and return the deleted count."""
        if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 128:
            raise ValueError("owner_id must be a non-empty string of at most 128 characters")
        if not isinstance(session_id, str) or not session_id.strip() or len(session_id) > 128:
            raise ValueError("session_id must be a non-empty string of at most 128 characters")
        with self._connect() as db:
            cursor = db.execute(
                "DELETE FROM conversation_messages WHERE owner_id = ? AND session_id = ?",
                (owner_id, session_id),
            )
            return cursor.rowcount

    def save_snapshot(
        self, *, source: str, synced_at: str, partial: bool,
        row_count: int, payload: str
    ) -> int:
        values = {"source": source, "synced_at": synced_at, "payload": payload}
        for field_name, value in values.items():
            if not isinstance(value, str):
                raise TypeError(f"{field_name} must be a string")
            if not value.strip():
                raise ValueError(f"{field_name} cannot be empty")
        if not isinstance(partial, bool):
            raise TypeError("partial must be a boolean")
        if not isinstance(row_count, int) or isinstance(row_count, bool) or row_count < 0:
            raise ValueError("row_count must be a non-negative integer")
        with self._connect() as db:
            cursor = db.execute(
                """INSERT INTO notion_snapshots
                   (source, synced_at, partial, row_count, payload)
                   VALUES (?, ?, ?, ?, ?)""",
                (source, synced_at, int(partial), row_count, payload),
            )
            return int(cursor.lastrowid)

    def latest_snapshots(self) -> dict[str, dict[str, Any]]:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """SELECT snapshot.* FROM notion_snapshots AS snapshot
                   JOIN (
                     SELECT source, MAX(id) AS latest_id
                     FROM notion_snapshots GROUP BY source
                   ) AS latest ON snapshot.id = latest.latest_id"""
            ).fetchall()
            return {str(row["source"]): dict(row) for row in rows}

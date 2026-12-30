"""Human approval workflow for sensitive mission proposals."""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .orchestrator import Mission
from .policy import is_agent_authorized


class ApprovalService:
    """Persist approval decisions without executing approved missions."""

    def __init__(self, database_path: str | Path, *, approver_ids: set[str] | frozenset[str]) -> None:
        if not isinstance(approver_ids, (set, frozenset)) or not approver_ids:
            raise ValueError("approver_ids must be a non-empty set of trusted identities")
        if any(not isinstance(item, str) or not item.strip() or len(item) > 128 for item in approver_ids):
            raise ValueError("each approver identity must be a non-empty string of at most 128 characters")
        self._approver_ids = frozenset(approver_ids)
        self.path = str(database_path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS approval_requests (
                    request_id TEXT PRIMARY KEY,
                    requester_id TEXT NOT NULL,
                    approver_id TEXT,
                    agent TEXT NOT NULL,
                    action TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','expired')),
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    decided_at TEXT,
                    decision_note TEXT NOT NULL DEFAULT ''
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS idx_approval_status_expiry ON approval_requests(status, expires_at)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS approval_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT NOT NULL,
                    event_type TEXT NOT NULL CHECK(event_type IN ('requested','approved','rejected','expired')),
                    actor_id TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT ''
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS idx_approval_events_request ON approval_events(request_id, id)")
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS approval_events_no_update
                BEFORE UPDATE ON approval_events
                BEGIN
                    SELECT RAISE(ABORT, 'approval events are append-only');
                END
            """)
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS approval_events_no_delete
                BEFORE DELETE ON approval_events
                BEGIN
                    SELECT RAISE(ABORT, 'approval events are append-only');
                END
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA busy_timeout = 10000")
        return db

    @staticmethod
    def _identity(value: str, field: str) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            raise ValueError(f"{field} must be a non-empty string of at most 128 characters")
        return value

    def request(self, mission: Mission, *, requester_id: str, ttl_seconds: int = 900) -> dict[str, Any]:
        """Create a time-limited approval request; no handler is called."""
        if not isinstance(mission, Mission):
            raise TypeError("mission must be a Mission instance")
        self._identity(requester_id, "requester_id")
        if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or not 30 <= ttl_seconds <= 86400:
            raise ValueError("ttl_seconds must be between 30 and 86400")
        if not isinstance(mission.agent, str) or not isinstance(mission.action, str):
            raise ValueError("mission agent and action must be strings")
        if not isinstance(mission.objective, str) or not mission.objective.strip() or len(mission.objective) > 12_000:
            raise ValueError("mission objective must contain 1 to 12000 characters")
        if not is_agent_authorized(mission.agent, mission.action):
            raise ValueError("mission is not assigned to this agent role")
        now = datetime.now(timezone.utc)
        request_id = str(uuid.uuid4())
        created_at = now.isoformat()
        expires_at = (now + timedelta(seconds=ttl_seconds)).isoformat()
        with self._connect() as db:
            db.execute(
                """INSERT INTO approval_requests
                   (request_id, requester_id, agent, action, objective, status, created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)""",
                (request_id, requester_id, mission.agent, mission.action, mission.objective, created_at, expires_at),
            )
            db.execute(
                "INSERT INTO approval_events(request_id, event_type, actor_id, occurred_at) VALUES (?, 'requested', ?, ?)",
                (request_id, requester_id, created_at),
            )
        return self.get(request_id)

    def decide(self, request_id: str, *, approver_id: str, decision: str, note: str = "") -> dict[str, Any] | None:
        """Record one human decision, enforcing expiry and separation of duties."""
        self._identity(approver_id, "approver_id")
        if approver_id not in self._approver_ids:
            raise PermissionError("identity is not authorized to approve requests")
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 36:
            raise ValueError("request_id must be a non-empty UUID")
        try:
            uuid.UUID(request_id)
        except ValueError as exc:
            raise ValueError("request_id must be a valid UUID") from exc
        if not isinstance(decision, str) or decision not in {"approved", "rejected"}:
            raise ValueError("decision must be approved or rejected")
        if not isinstance(note, str) or len(note) > 1000:
            raise ValueError("note must be a string of at most 1000 characters")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT requester_id, status, expires_at FROM approval_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            if row is None or row[1] != "pending":
                return None
            if row[0] == approver_id:
                raise ValueError("requester cannot approve their own request")
            if row[2] <= now:
                db.execute(
                    "UPDATE approval_requests SET status = 'expired', decided_at = ? WHERE request_id = ? AND status = 'pending'",
                    (now, request_id),
                )
                db.execute(
                    "INSERT INTO approval_events(request_id, event_type, actor_id, occurred_at) VALUES (?, 'expired', ?, ?)",
                    (request_id, approver_id, now),
                )
            else:
                db.execute(
                    """UPDATE approval_requests SET status = ?, approver_id = ?, decided_at = ?, decision_note = ?
                       WHERE request_id = ? AND status = 'pending'""",
                    (decision, approver_id, now, note, request_id),
                )
                db.execute(
                    "INSERT INTO approval_events(request_id, event_type, actor_id, occurred_at, note) VALUES (?, ?, ?, ?, ?)",
                    (request_id, decision, approver_id, now, note),
                )
            db.row_factory = sqlite3.Row
            result = db.execute("SELECT * FROM approval_requests WHERE request_id = ?", (request_id,)).fetchone()
            return dict(result)

    def is_approver(self, principal_id: str) -> bool:
        return isinstance(principal_id, str) and principal_id in self._approver_ids

    def can_view(self, request: dict[str, Any], principal_id: str) -> bool:
        return request.get("requester_id") == principal_id or self.is_approver(principal_id)

    def get(self, request_id: str) -> dict[str, Any] | None:
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 36:
            raise ValueError("request_id must be a non-empty UUID")
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM approval_requests WHERE request_id = ?", (request_id,)).fetchone()
            return dict(row) if row is not None else None

    def pending(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            expired = db.execute(
                "SELECT request_id FROM approval_requests WHERE status = 'pending' AND expires_at <= ?",
                (now,),
            ).fetchall()
            db.execute(
                "UPDATE approval_requests SET status = 'expired', decided_at = ? WHERE status = 'pending' AND expires_at <= ?",
                (now, now),
            )
            db.executemany(
                "INSERT INTO approval_events(request_id, event_type, actor_id, occurred_at) VALUES (?, 'expired', 'system', ?)",
                [(row[0], now) for row in expired],
            )
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM approval_requests WHERE status = 'pending' ORDER BY created_at LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def events(self, request_id: str) -> list[dict[str, Any]]:
        """Return the chronological append-only event trail for one request."""
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 36:
            raise ValueError("request_id must be a non-empty UUID")
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT id, request_id, event_type, actor_id, occurred_at, note FROM approval_events WHERE request_id = ? ORDER BY id",
                (request_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def execution_permitted(self, request_id: str) -> bool:
        """Approval records do not authorize execution in this phase."""
        self.get(request_id)
        return False

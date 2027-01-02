"""Explicit approval and one-shot dispatch for WhatsApp reply drafts.

This module is intentionally not called by the inbox worker. A trusted
application layer must invoke approve() and dispatch() as separate actions.
"""
from __future__ import annotations

import hashlib
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol


class TextSender(Protocol):
    def send_text(self, recipient: str, message: str) -> str: ...


class WhatsAppReplyApprovalService:
    """Bind a human approval to an exact recipient and exact message body.

    Dispatch is explicit. Before network I/O the row is moved atomically to
    'sending'. Any exception leaves it 'uncertain', never retryable, because
    the remote API may have accepted the message before the connection failed.
    """

    def __init__(self, database_path: str | Path, *, approver_ids: set[str] | frozenset[str]) -> None:
        if not isinstance(approver_ids, (set, frozenset)) or not approver_ids:
            raise ValueError("approver_ids must be a non-empty set")
        if any(not isinstance(x, str) or not x.strip() or len(x) > 128 for x in approver_ids):
            raise ValueError("approver identities must be non-empty strings of at most 128 characters")
        self.approver_ids = frozenset(approver_ids)
        self.path = str(database_path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS whatsapp_reply_approvals (
                    reply_id TEXT PRIMARY KEY,
                    source_message_id TEXT UNIQUE,
                    recipient TEXT NOT NULL,
                    message TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','sending','sent','uncertain','expired')),
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    approver_id TEXT,
                    decided_at TEXT,
                    outbound_message_id TEXT
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS idx_whatsapp_reply_status ON whatsapp_reply_approvals(status, expires_at)")
            columns = {row[1] for row in db.execute("PRAGMA table_info(whatsapp_reply_approvals)")}
            if "source_message_id" not in columns:
                db.execute("ALTER TABLE whatsapp_reply_approvals ADD COLUMN source_message_id TEXT")
                db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_whatsapp_reply_source ON whatsapp_reply_approvals(source_message_id)")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA busy_timeout = 10000")
        return db

    @staticmethod
    def _validate(recipient: str, message: str) -> None:
        import re
        if not isinstance(recipient, str) or not re.fullmatch(r"[1-9][0-9]{7,14}", recipient):
            raise ValueError("recipient must be an international number without '+' or spaces")
        if not isinstance(message, str) or not message.strip() or len(message) > 4096:
            raise ValueError("message must contain 1 to 4096 characters")

    @staticmethod
    def _hash(recipient: str, message: str) -> str:
        return hashlib.sha256((recipient + "\\0" + message).encode("utf-8")).hexdigest()

    def prepare(self, *, recipient: str, message: str, ttl_seconds: int = 900, source_message_id: str | None = None) -> dict[str, Any]:
        self._validate(recipient, message)
        if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or not 30 <= ttl_seconds <= 86400:
            raise ValueError("ttl_seconds must be between 30 and 86400")
        if source_message_id is not None and (not isinstance(source_message_id, str) or not source_message_id.strip() or len(source_message_id) > 256):
            raise ValueError("source_message_id must be a non-empty string of at most 256 characters")
        now = datetime.now(timezone.utc)
        reply_id = str(uuid.uuid4())
        with self._connect() as db:
            db.execute(
                """INSERT INTO whatsapp_reply_approvals
                   (reply_id, source_message_id, recipient, message, content_hash, status, created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)""",
                (reply_id, source_message_id, recipient, message, self._hash(recipient, message),
                 now.isoformat(), (now + timedelta(seconds=ttl_seconds)).isoformat()),
            )
        return self.get(reply_id)

    def decide(self, reply_id: str, *, approver_id: str, decision: str) -> dict[str, Any] | None:
        if approver_id not in self.approver_ids:
            raise PermissionError("identity is not authorized to approve WhatsApp replies")
        if decision not in {"approved", "rejected"}:
            raise ValueError("decision must be approved or rejected")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT status, expires_at, recipient, message, content_hash FROM whatsapp_reply_approvals WHERE reply_id = ?",
                (reply_id,),
            ).fetchone()
            if row is None or row[0] != "pending":
                return None
            if row[1] <= now:
                status = "expired"
            elif row[4] != self._hash(row[2], row[3]):
                status = "rejected"
            else:
                status = decision
            db.execute(
                """UPDATE whatsapp_reply_approvals SET status=?, approver_id=?, decided_at=?
                   WHERE reply_id=? AND status='pending'""",
                (status, approver_id, now, reply_id),
            )
        return self.get(reply_id)

    def dispatch(self, reply_id: str, *, sender: TextSender, approver_id: str) -> dict[str, Any]:
        """Send one approved immutable draft after explicit trusted invocation."""
        if approver_id not in self.approver_ids:
            raise PermissionError("identity is not authorized to dispatch WhatsApp replies")
        if not callable(getattr(sender, "send_text", None)):
            raise TypeError("sender must provide send_text(recipient, message)")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT recipient, message, content_hash, status, expires_at
                   FROM whatsapp_reply_approvals WHERE reply_id=?""", (reply_id,)
            ).fetchone()
            if row is None or row[3] != "approved":
                raise ValueError("reply is not approved and dispatchable")
            if row[4] <= now or row[2] != self._hash(row[0], row[1]):
                db.execute("UPDATE whatsapp_reply_approvals SET status='expired' WHERE reply_id=?", (reply_id,))
                raise ValueError("approval expired or content integrity check failed")
            db.execute("UPDATE whatsapp_reply_approvals SET status='sending', decided_at=? WHERE reply_id=? AND status='approved'", (now, reply_id))
        try:
            outbound_id = sender.send_text(row[0], row[1])
            if not isinstance(outbound_id, str) or not outbound_id.strip():
                raise RuntimeError("sender returned no outbound message ID")
        except Exception:
            with self._connect() as db:
                db.execute(
                    "UPDATE whatsapp_reply_approvals SET status='uncertain' WHERE reply_id=? AND status='sending'",
                    (reply_id,),
                )
            raise
        with self._connect() as db:
            db.execute(
                """UPDATE whatsapp_reply_approvals SET status='sent', outbound_message_id=?
                   WHERE reply_id=? AND status='sending'""",
                (outbound_id, reply_id),
            )
        return self.get(reply_id)

    def reconcile_stale_sending(self, *, older_than_seconds: int = 120) -> int:
        if not isinstance(older_than_seconds, int) or isinstance(older_than_seconds, bool) or older_than_seconds < 30:
            raise ValueError("older_than_seconds must be at least 30")
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=older_than_seconds)).isoformat()
        with self._connect() as db:
            cursor = db.execute(
                """UPDATE whatsapp_reply_approvals SET status='uncertain'
                   WHERE status='sending' AND decided_at IS NOT NULL AND decided_at < ?""",
                (cutoff,),
            )
            return cursor.rowcount

    def pending(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        self.reconcile_stale_sending()
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE whatsapp_reply_approvals SET status='expired' WHERE status='pending' AND expires_at <= ?",
                (now,),
            )
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """SELECT reply_id, recipient, message, status, created_at, expires_at
                   FROM whatsapp_reply_approvals WHERE status='pending'
                   ORDER BY created_at LIMIT ?""",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def approved(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        self.reconcile_stale_sending()
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE whatsapp_reply_approvals SET status='expired' WHERE status='approved' AND expires_at <= ?",
                (now,),
            )
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """SELECT reply_id, recipient, message, status, created_at, expires_at
                   FROM whatsapp_reply_approvals WHERE status='approved'
                   ORDER BY decided_at LIMIT ?""",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_by_source_message_id(self, source_message_id: str) -> dict[str, Any] | None:
        if not isinstance(source_message_id, str) or not source_message_id.strip() or len(source_message_id) > 256:
            raise ValueError("source_message_id must be a non-empty string of at most 256 characters")
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT * FROM whatsapp_reply_approvals WHERE source_message_id=?",
                (source_message_id,),
            ).fetchone()
            return dict(row) if row is not None else None

    def get(self, reply_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM whatsapp_reply_approvals WHERE reply_id=?", (reply_id,)).fetchone()
            return dict(row) if row is not None else None

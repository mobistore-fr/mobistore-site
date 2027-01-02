"""Minimal, dependency-free WhatsApp Cloud API webhook.

The webhook verifies Meta's challenge and HMAC signature, accepts only one
configured sender, and durably stores text messages in a separate inbox.
It deliberately does not execute missions or call an AI provider yet.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

MAX_BODY_BYTES = 1_000_000


class WhatsAppConfigError(ValueError):
    """Raised when required webhook configuration is missing."""


class WhatsAppInbox:
    """Small SQLite inbox with durable message-ID deduplication."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute("PRAGMA busy_timeout = 10000")
            db.execute(
                """CREATE TABLE IF NOT EXISTS whatsapp_inbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id TEXT NOT NULL UNIQUE,
                    sender TEXT NOT NULL,
                    message_text TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                )"""
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_whatsapp_inbox_status_id "
                "ON whatsapp_inbox(status, id)"
            )
            columns = {row[1] for row in db.execute("PRAGMA table_info(whatsapp_inbox)")}
            if "updated_at" not in columns:
                db.execute("ALTER TABLE whatsapp_inbox ADD COLUMN updated_at TEXT")
                db.execute("UPDATE whatsapp_inbox SET updated_at = received_at WHERE updated_at IS NULL")
            if "processed_at" not in columns:
                db.execute("ALTER TABLE whatsapp_inbox ADD COLUMN processed_at TEXT")
            if "result" not in columns:
                db.execute("ALTER TABLE whatsapp_inbox ADD COLUMN result TEXT NOT NULL DEFAULT ''")
            if "error" not in columns:
                db.execute("ALTER TABLE whatsapp_inbox ADD COLUMN error TEXT NOT NULL DEFAULT ''")

    def save_message(self, *, message_id: str, sender: str, message_text: str) -> bool:
        """Insert a message once; False means Meta retried an existing message."""
        if not all(isinstance(value, str) and value.strip()
                   for value in (message_id, sender, message_text)):
            raise ValueError("message_id, sender and message_text must be non-empty")
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute("PRAGMA busy_timeout = 10000")
            cursor = db.execute(
                """INSERT OR IGNORE INTO whatsapp_inbox
                   (message_id, sender, message_text, received_at)
                   VALUES (?, ?, ?, ?)""",
                (message_id, sender, message_text, datetime.now(timezone.utc).isoformat()),
            )
            return cursor.rowcount == 1

    def get_message(self, message_id: str) -> dict[str, Any] | None:
        """Fetch one inbox record by its provider message ID."""
        if not isinstance(message_id, str) or not message_id.strip() or len(message_id) > 256:
            raise ValueError("message_id must be a non-empty string of at most 256 characters")
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute("PRAGMA busy_timeout = 10000")
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT * FROM whatsapp_inbox WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            return dict(row) if row is not None else None

    def claim_next(self) -> dict[str, Any] | None:
        """Atomically claim the oldest pending inbound message."""
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute("PRAGMA busy_timeout = 10000")
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id FROM whatsapp_inbox WHERE status = 'pending' ORDER BY id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            cursor = db.execute(
                "UPDATE whatsapp_inbox SET status = 'running', updated_at = ? WHERE id = ? AND status = 'pending'",
                (datetime.now(timezone.utc).isoformat(), row[0]),
            )
            if cursor.rowcount != 1:
                return None
            db.row_factory = sqlite3.Row
            claimed = db.execute("SELECT * FROM whatsapp_inbox WHERE id = ?", (row[0],)).fetchone()
            return dict(claimed)

    def finish_message(self, message_row_id: int, *, result: str = "", error: str = "") -> bool:
        """Mark a claimed message processed or failed; never sends a reply."""
        if not isinstance(message_row_id, int) or isinstance(message_row_id, bool) or message_row_id < 1:
            raise ValueError("message_row_id must be a positive integer")
        if not isinstance(result, str) or not isinstance(error, str):
            raise TypeError("result and error must be strings")
        status = "failed" if error else "processed"
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute("PRAGMA busy_timeout = 10000")
            cursor = db.execute(
                """UPDATE whatsapp_inbox
                   SET status = ?, result = ?, error = ?, processed_at = ?, updated_at = ?
                   WHERE id = ? AND status = 'running'""",
                (status, result, error, datetime.now(timezone.utc).isoformat(),
                 datetime.now(timezone.utc).isoformat(), message_row_id),
            )
            return cursor.rowcount == 1

    def requeue_stale(self, *, older_than_seconds: int = 900) -> int:
        """Return abandoned running messages to pending after a worker crash."""
        if not isinstance(older_than_seconds, int) or isinstance(older_than_seconds, bool) or older_than_seconds < 1:
            raise ValueError("older_than_seconds must be a positive integer")
        from datetime import timedelta
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=older_than_seconds)).isoformat()
        with sqlite3.connect(self.path, timeout=10) as db:
            db.execute("PRAGMA busy_timeout = 10000")
            cursor = db.execute(
                """UPDATE whatsapp_inbox
                   SET status = 'pending', error = '', result = ''
                   WHERE status = 'running' AND updated_at < ?""",
                (cutoff,),
            )
            return cursor.rowcount

    def list_messages(self, *, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        allowed = {"pending", "running", "processed", "failed"}
        if status is not None and status not in allowed:
            raise ValueError("invalid inbox status")
        with sqlite3.connect(self.path, timeout=10) as db:
            db.row_factory = sqlite3.Row
            if status is None:
                rows = db.execute("SELECT * FROM whatsapp_inbox ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = db.execute("SELECT * FROM whatsapp_inbox WHERE status = ? ORDER BY id DESC LIMIT ?", (status, limit)).fetchall()
            return [dict(row) for row in rows]


class WhatsAppWebhook:
    """WSGI application for Meta webhook verification and inbound text messages."""

    def __init__(
        self,
        *,
        verify_token: str,
        app_secret: str,
        allowed_sender: str,
        inbox: WhatsAppInbox,
    ) -> None:
        if not all(isinstance(v, str) and v.strip()
                   for v in (verify_token, app_secret, allowed_sender)):
            raise WhatsAppConfigError("WhatsApp webhook secrets and allowed sender are required")
        self.verify_token = verify_token
        self.app_secret = app_secret
        self.allowed_sender = allowed_sender
        self.inbox = inbox

    @staticmethod
    def _response(start_response: Any, status: str, payload: dict[str, Any]) -> list[bytes]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        start_response(status, [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
        ])
        return [body]

    def _valid_signature(self, body: bytes, signature: str) -> bool:
        if not signature.startswith("sha256="):
            return False
        expected = "sha256=" + hmac.new(
            self.app_secret.encode("utf-8"), body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def __call__(self, environ: dict[str, Any], start_response: Any) -> list[bytes]:
        if environ.get("PATH_INFO") != "/webhooks/whatsapp":
            return self._response(start_response, "404 Not Found", {"error": "not_found"})

        if environ.get("REQUEST_METHOD") == "GET":
            query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
            mode = query.get("hub.mode", [""])[0]
            token = query.get("hub.verify_token", [""])[0]
            challenge = query.get("hub.challenge", [""])[0]
            if mode == "subscribe" and hmac.compare_digest(token, self.verify_token):
                body = challenge.encode("utf-8")
                start_response("200 OK", [
                    ("Content-Type", "text/plain; charset=utf-8"),
                    ("Content-Length", str(len(body))),
                    ("Cache-Control", "no-store"),
                ])
                return [body]
            return self._response(start_response, "403 Forbidden", {"error": "verification_failed"})

        if environ.get("REQUEST_METHOD") != "POST":
            return self._response(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})

        try:
            length = int(environ.get("CONTENT_LENGTH") or "0")
        except (TypeError, ValueError):
            return self._response(start_response, "400 Bad Request", {"error": "invalid_content_length"})
        if length < 1 or length > MAX_BODY_BYTES:
            return self._response(start_response, "413 Payload Too Large", {"error": "invalid_body_size"})

        body = environ["wsgi.input"].read(length)
        if len(body) != length:
            return self._response(start_response, "400 Bad Request", {"error": "incomplete_body"})
        signature = environ.get("HTTP_X_HUB_SIGNATURE_256", "")
        if not self._valid_signature(body, signature):
            return self._response(start_response, "401 Unauthorized", {"error": "invalid_signature"})

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._response(start_response, "400 Bad Request", {"error": "invalid_json"})

        stored = 0
        ignored = 0
        for entry in payload.get("entry", []) if isinstance(payload, dict) else []:
            for change in entry.get("changes", []) if isinstance(entry, dict) else []:
                value = change.get("value", {}) if isinstance(change, dict) else {}
                for message in value.get("messages", []) if isinstance(value, dict) else []:
                    if not isinstance(message, dict) or message.get("type") != "text":
                        ignored += 1
                        continue
                    sender = message.get("from", "")
                    message_id = message.get("id", "")
                    text = message.get("text", {}).get("body", "") if isinstance(message.get("text"), dict) else ""
                    if sender != self.allowed_sender or not all(
                        isinstance(v, str) and v.strip() for v in (message_id, text)
                    ):
                        ignored += 1
                        continue
                    if self.inbox.save_message(
                        message_id=message_id, sender=sender, message_text=text
                    ):
                        stored += 1
                    else:
                        ignored += 1
        return self._response(start_response, "200 OK", {"accepted": stored, "ignored": ignored})


def create_app_from_environment() -> WhatsAppWebhook:
    """Build the webhook only when all required environment values are present."""
    required = (
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
        "WHATSAPP_ALLOWED_SENDER",
    )
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        raise WhatsAppConfigError("Missing environment configuration: " + ", ".join(missing))
    database = os.environ.get("WHATSAPP_INBOX_DATABASE", "data/command_center.sqlite3")
    return WhatsAppWebhook(
        verify_token=os.environ["WHATSAPP_VERIFY_TOKEN"],
        app_secret=os.environ["WHATSAPP_APP_SECRET"],
        allowed_sender=os.environ["WHATSAPP_ALLOWED_SENDER"],
        inbox=WhatsAppInbox(database),
    )


def main() -> int:
    host = os.environ.get("WHATSAPP_WEBHOOK_HOST", "127.0.0.1")
    port = int(os.environ.get("WHATSAPP_WEBHOOK_PORT", "8080"))
    app = create_app_from_environment()
    with make_server(host, port, app) as server:
        print(f"WhatsApp webhook listening on {host}:{port}")
        server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

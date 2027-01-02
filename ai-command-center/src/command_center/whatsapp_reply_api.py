"""Authenticated API for explicit, owner-only WhatsApp reply approval and dispatch.

The generation worker never sends. This API binds each approval to the configured
owner recipient and immutable text, and sends only after an authenticated POST.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
from typing import Any

from .whatsapp_reply_approvals import WhatsAppReplyApprovalService
from .whatsapp_sender import WhatsAppCloudSender

MAX_BODY_BYTES = 16_000
MAX_BEARER_CHARS = 512


class WhatsAppReplyAPI:
    def __init__(
        self,
        *,
        service: WhatsAppReplyApprovalService,
        token_digests: dict[str, str],
        allowed_recipient: str,
        sender: Any | None = None,
    ) -> None:
        if not isinstance(service, WhatsAppReplyApprovalService):
            raise TypeError("service must be a WhatsAppReplyApprovalService")
        if not isinstance(token_digests, dict) or not token_digests or len(token_digests) > 100:
            raise ValueError("token_digests must contain between 1 and 100 principals")
        for principal, digest in token_digests.items():
            if (not isinstance(principal, str) or not principal.strip() or len(principal) > 128
                    or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
                raise ValueError("each principal needs a lowercase SHA-256 token digest")
        if len(set(token_digests.values())) != len(token_digests):
            raise ValueError("token digests must be unique")
        if not isinstance(allowed_recipient, str) or not re.fullmatch(r"[1-9][0-9]{7,14}", allowed_recipient):
            raise ValueError("allowed_recipient must be an international number without '+'")
        if sender is not None and not callable(getattr(sender, "send_text", None)):
            raise TypeError("sender must provide send_text(recipient, message)")
        self.service = service
        self.token_digests = dict(token_digests)
        self.allowed_recipient = allowed_recipient
        self.sender = sender

    @staticmethod
    def _respond(start_response: Any, status: str, payload: dict[str, Any]) -> list[bytes]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        start_response(status, [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ])
        return [body]

    def _principal(self, environ: dict[str, Any]) -> str | None:
        authorization = environ.get("HTTP_AUTHORIZATION", "")
        if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
            return None
        token = authorization[7:]
        if not token or len(token) > MAX_BEARER_CHARS:
            return None
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        for principal, expected in self.token_digests.items():
            if hmac.compare_digest(digest, expected):
                return principal
        return None

    @staticmethod
    def _body(environ: dict[str, Any]) -> dict[str, Any]:
        content_type = environ.get("CONTENT_TYPE", "")
        if not isinstance(content_type, str) or content_type.split(";", 1)[0].strip().lower() != "application/json":
            raise TypeError("content_type")
        try:
            length = int(environ.get("CONTENT_LENGTH") or "0")
        except (TypeError, ValueError) as exc:
            raise ValueError("content_length") from exc
        if length < 1:
            raise ValueError("empty_body")
        if length > MAX_BODY_BYTES:
            raise OverflowError("body_too_large")
        raw = environ["wsgi.input"].read(length)
        if len(raw) != length:
            raise ValueError("incomplete_body")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("invalid_json") from exc
        if not isinstance(payload, dict):
            raise ValueError("invalid_payload")
        return payload

    def __call__(self, environ: dict[str, Any], start_response: Any) -> list[bytes]:
        method = environ.get("REQUEST_METHOD", "")
        path = environ.get("PATH_INFO", "")
        if path == "/health":
            if method != "GET":
                return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
            return self._respond(start_response, "200 OK", {"status": "ok"})
        principal = self._principal(environ)
        if principal is None:
            return self._respond(start_response, "401 Unauthorized", {"error": "unauthorized"})

        if path == "/v1/whatsapp/replies" and method == "POST":
            try:
                payload = self._body(environ)
            except TypeError:
                return self._respond(start_response, "415 Unsupported Media Type", {"error": "content_type_must_be_json"})
            except OverflowError:
                return self._respond(start_response, "413 Payload Too Large", {"error": "body_too_large"})
            except ValueError as exc:
                return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
            if set(payload) - {"message", "ttl_seconds"}:
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_payload"})
            try:
                draft = self.service.prepare(
                    recipient=self.allowed_recipient,
                    message=payload.get("message"),
                    ttl_seconds=payload.get("ttl_seconds", 900),
                )
            except (TypeError, ValueError) as exc:
                return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "reply_storage_unavailable"})
            return self._respond(start_response, "201 Created", {"reply": draft, "execution": "not_executed"})

        if path == "/v1/whatsapp/replies/pending" and method == "GET":
            if not self.service.approver_ids.__contains__(principal):
                return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
            try:
                with self.service._connect() as db:
                    import sqlite3 as _sqlite3
                    db.row_factory = _sqlite3.Row
                    rows = db.execute(
                        "SELECT reply_id, recipient, message, status, created_at, expires_at FROM whatsapp_reply_approvals WHERE status='pending' ORDER BY created_at LIMIT 50"
                    ).fetchall()
                return self._respond(start_response, "200 OK", {"replies": [dict(row) for row in rows]})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "reply_storage_unavailable"})

        prefix = "/v1/whatsapp/replies/"
        if path.startswith(prefix):
            rest = path[len(prefix):]
            if rest.endswith("/decision") and method == "POST":
                reply_id = rest[:-len("/decision")].strip("/")
                try:
                    payload = self._body(environ)
                except TypeError:
                    return self._respond(start_response, "415 Unsupported Media Type", {"error": "content_type_must_be_json"})
                except OverflowError:
                    return self._respond(start_response, "413 Payload Too Large", {"error": "body_too_large"})
                except ValueError as exc:
                    return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
                if set(payload) != {"decision"}:
                    return self._respond(start_response, "400 Bad Request", {"error": "invalid_payload"})
                try:
                    reply = self.service.decide(reply_id, approver_id=principal, decision=payload["decision"])
                except PermissionError:
                    return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
                except ValueError as exc:
                    return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
                except sqlite3.Error:
                    return self._respond(start_response, "503 Service Unavailable", {"error": "reply_storage_unavailable"})
                if reply is None:
                    return self._respond(start_response, "409 Conflict", {"error": "reply_not_pending"})
                return self._respond(start_response, "200 OK", {"reply": reply, "execution": "not_executed"})

            if rest.endswith("/dispatch") and method == "POST":
                reply_id = rest[:-len("/dispatch")].strip("/")
                if principal not in self.service.approver_ids:
                    return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
                if self.sender is None:
                    return self._respond(start_response, "503 Service Unavailable", {"error": "outbound_sender_not_configured"})
                try:
                    reply = self.service.dispatch(reply_id, sender=self.sender, approver_id=principal)
                except PermissionError:
                    return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
                except ValueError as exc:
                    return self._respond(start_response, "409 Conflict", {"error": str(exc)})
                except Exception:
                    return self._respond(start_response, "502 Bad Gateway", {"error": "outbound_delivery_uncertain"})
                return self._respond(start_response, "200 OK", {"reply": reply, "execution": "sent"})

            if method == "GET" and rest:
                try:
                    reply = self.service.get(rest)
                except (TypeError, ValueError):
                    return self._respond(start_response, "400 Bad Request", {"error": "invalid_reply_id"})
                except sqlite3.Error:
                    return self._respond(start_response, "503 Service Unavailable", {"error": "reply_storage_unavailable"})
                if reply is None:
                    return self._respond(start_response, "404 Not Found", {"error": "reply_not_found"})
                if reply["approver_id"] not in (None, principal) and principal not in self.service.approver_ids:
                    return self._respond(start_response, "404 Not Found", {"error": "reply_not_found"})
                return self._respond(start_response, "200 OK", {"reply": reply, "execution": "not_executed"})

        return self._respond(start_response, "404 Not Found", {"error": "not_found"})


def create_app_from_environment() -> WhatsAppReplyAPI:
    raw_tokens = os.environ.get("COMMAND_CENTER_API_TOKENS_JSON", "")
    raw_approvers = os.environ.get("COMMAND_CENTER_APPROVER_IDS_JSON", "")
    allowed_recipient = os.environ.get("WHATSAPP_ALLOWED_SENDER", "")
    if not raw_tokens or not raw_approvers or not allowed_recipient:
        raise ValueError("WhatsApp reply API requires API tokens, approver IDs and WHATSAPP_ALLOWED_SENDER")
    try:
        token_digests = json.loads(raw_tokens)
        approver_ids = json.loads(raw_approvers)
    except json.JSONDecodeError as exc:
        raise ValueError("WhatsApp reply API identity configuration must be valid JSON") from exc
    if not isinstance(token_digests, dict) or not isinstance(approver_ids, list):
        raise ValueError("WhatsApp reply API expects token digests and an approver ID list")
    if len(set(approver_ids)) != len(approver_ids) or not set(approver_ids).issubset(token_digests):
        raise ValueError("Every unique WhatsApp approver must have a configured API token")
    service = WhatsAppReplyApprovalService(
        os.environ.get("COMMAND_CENTER_DB_PATH", "data/command_center.sqlite3"),
        approver_ids=set(approver_ids),
    )
    sender = WhatsAppCloudSender.from_environment()
    return WhatsAppReplyAPI(
        service=service,
        token_digests=token_digests,
        allowed_recipient=allowed_recipient,
        sender=sender,
    )

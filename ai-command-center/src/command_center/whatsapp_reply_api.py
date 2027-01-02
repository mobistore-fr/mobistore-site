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
from pathlib import Path
from typing import Any

from .whatsapp_reply_approvals import WhatsAppReplyApprovalService
from .whatsapp_sender import WhatsAppCloudSender
from .whatsapp_webhook import WhatsAppInbox

MAX_BODY_BYTES = 16_000
MAX_BEARER_CHARS = 512


class WhatsAppReplyAPI:
    def __init__(
        self,
        *,
        service: WhatsAppReplyApprovalService,
        token_digests: dict[str, str],
        allowed_recipient: str,
        inbox: WhatsAppInbox | None = None,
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
        if inbox is not None and not isinstance(inbox, WhatsAppInbox):
            raise TypeError("inbox must be a WhatsAppInbox")
        if sender is not None and not callable(getattr(sender, "send_text", None)):
            raise TypeError("sender must provide send_text(recipient, message)")
        self.service = service
        self.token_digests = dict(token_digests)
        self.allowed_recipient = allowed_recipient
        self.inbox = inbox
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
        if path in {"/", "/whatsapp-replies"} and method == "GET":
            page = Path(__file__).resolve().parents[2] / "web" / "whatsapp-replies.html"
            try:
                body = page.read_bytes()
            except OSError:
                return self._respond(start_response, "404 Not Found", {"error": "page_not_found"})
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(body))),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "no-referrer"),
                ("X-Frame-Options", "DENY"),
                ("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
            ])
            return [body]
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

        inbox_prefix = "/v1/whatsapp/replies/from-inbox/"
        if path.startswith(inbox_prefix) and method == "POST":
            if self.inbox is None:
                return self._respond(start_response, "503 Service Unavailable", {"error": "inbox_not_configured"})
            message_id = path[len(inbox_prefix):]
            try:
                payload = self._body(environ)
            except TypeError:
                return self._respond(start_response, "415 Unsupported Media Type", {"error": "content_type_must_be_json"})
            except OverflowError:
                return self._respond(start_response, "413 Payload Too Large", {"error": "body_too_large"})
            except ValueError as exc:
                return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
            if payload:
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_payload"})
            try:
                inbound = self.inbox.get_message(message_id)
            except ValueError:
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_message_id"})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "inbox_storage_unavailable"})
            if inbound is None or inbound.get("sender") != self.allowed_recipient:
                return self._respond(start_response, "404 Not Found", {"error": "inbox_message_not_found"})
            if inbound.get("status") != "processed" or not isinstance(inbound.get("result"), str) or not inbound["result"].strip():
                return self._respond(start_response, "409 Conflict", {"error": "inbox_message_not_processed"})
            try:
                existing = self.service.get_by_source_message_id(message_id)
                if existing is not None:
                    return self._respond(start_response, "200 OK", {"reply": existing, "source_message_id": message_id, "execution": "not_executed"})
                draft = self.service.prepare(
                    recipient=self.allowed_recipient,
                    message=inbound["result"],
                    source_message_id=message_id,
                )
            except sqlite3.IntegrityError:
                existing = self.service.get_by_source_message_id(message_id)
                if existing is not None:
                    return self._respond(start_response, "200 OK", {"reply": existing, "source_message_id": message_id, "execution": "not_executed"})
                return self._respond(start_response, "503 Service Unavailable", {"error": "reply_storage_unavailable"})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "reply_storage_unavailable"})
            return self._respond(start_response, "201 Created", {"reply": draft, "source_message_id": message_id, "execution": "not_executed"})

        if path == "/v1/whatsapp/inbox/processed" and method == "GET":
            if principal not in self.service.approver_ids:
                return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
            if self.inbox is None:
                return self._respond(start_response, "503 Service Unavailable", {"error": "inbox_not_configured"})
            try:
                rows = self.inbox.list_messages(status="processed", limit=100)
                messages = [
                    {
                        "message_id": row["message_id"],
                        "draft": row["result"],
                        "received_at": row["received_at"],
                    }
                    for row in rows
                    if row.get("sender") == self.allowed_recipient
                    and isinstance(row.get("result"), str) and row["result"].strip()
                    and not self.service.get_by_source_message_id(row["message_id"])
                ]
                return self._respond(start_response, "200 OK", {"messages": messages})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "inbox_storage_unavailable"})

        if path == "/v1/whatsapp/replies/approved" and method == "GET":
            if principal not in self.service.approver_ids:
                return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
            try:
                return self._respond(start_response, "200 OK", {"replies": self.service.approved()})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "reply_storage_unavailable"})

        if path == "/v1/whatsapp/replies/pending" and method == "GET":
            if principal not in self.service.approver_ids:
                return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
            try:
                return self._respond(start_response, "200 OK", {"replies": self.service.pending()})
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
                if principal not in self.service.approver_ids:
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
    if (any(not isinstance(item, str) or not item.strip() for item in approver_ids)
            or len(set(approver_ids)) != len(approver_ids)
            or not set(approver_ids).issubset(token_digests)):
        raise ValueError("Every unique WhatsApp approver must have a configured API token")
    service = WhatsAppReplyApprovalService(
        os.environ.get("COMMAND_CENTER_DB_PATH", "data/command_center.sqlite3"),
        approver_ids=set(approver_ids),
    )
    sender = WhatsAppCloudSender.from_environment()
    inbox = WhatsAppInbox(os.environ.get("WHATSAPP_INBOX_DATABASE", os.environ.get("COMMAND_CENTER_DB_PATH", "data/command_center.sqlite3")))
    return WhatsAppReplyAPI(
        service=service,
        token_digests=token_digests,
        allowed_recipient=allowed_recipient,
        inbox=inbox,
        sender=sender,
    )

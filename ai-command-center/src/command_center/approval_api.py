"""Bearer-authenticated HTTP API for approval requests; never executes missions."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import uuid
from typing import Any

from .approvals import ApprovalService
from .orchestrator import Mission

MAX_BODY_BYTES = 16_000


class ApprovalAPI:
    """Small WSGI API; approver identity always comes from verified bearer token."""

    def __init__(self, *, service: ApprovalService, token_digests: dict[str, str]) -> None:
        if not isinstance(service, ApprovalService):
            raise TypeError("service must be an ApprovalService")
        if not isinstance(token_digests, dict) or not token_digests or len(token_digests) > 100:
            raise ValueError("token_digests must contain between 1 and 100 principals")
        for principal, digest in token_digests.items():
            if (not isinstance(principal, str) or not principal.strip() or len(principal) > 128
                    or not isinstance(digest, str) or len(digest) != 64
                    or any(char not in "0123456789abcdef" for char in digest)):
                raise ValueError("each principal needs a lowercase SHA-256 token digest")
        if len(set(token_digests.values())) != len(token_digests):
            raise ValueError("token digests must be unique")
        self.service = service
        self.token_digests = dict(token_digests)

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
        if not token or len(token) > 512:
            return None
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        for principal, expected in self.token_digests.items():
            if hmac.compare_digest(digest, expected):
                return principal
        return None

    def _body(self, environ: dict[str, Any]) -> dict[str, Any] | None:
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
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("invalid_json") from exc
        if not isinstance(value, dict):
            raise ValueError("invalid_payload")
        return value

    def __call__(self, environ: dict[str, Any], start_response: Any) -> list[bytes]:
        principal = self._principal(environ)
        if principal is None:
            return self._respond(start_response, "401 Unauthorized", {"error": "unauthorized"})
        path = environ.get("PATH_INFO", "")
        method = environ.get("REQUEST_METHOD", "")
        if path == "/health":
            if method != "GET":
                return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
            return self._respond(start_response, "200 OK", {"status": "ok"})
        if path == "/v1/approvals/pending":
            if method != "GET":
                return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
            if not self.service.is_approver(principal):
                return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
            try:
                return self._respond(start_response, "200 OK", {"requests": self.service.pending()})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "approval_storage_unavailable"})
        if path == "/v1/approvals":
            if method != "POST":
                return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
            try:
                payload = self._body(environ)
            except TypeError:
                return self._respond(start_response, "415 Unsupported Media Type", {"error": "content_type_must_be_json"})
            except OverflowError:
                return self._respond(start_response, "413 Payload Too Large", {"error": "body_too_large"})
            except ValueError as exc:
                return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
            if set(payload) - {"agent", "action", "objective", "ttl_seconds"}:
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_payload"})
            try:
                request = self.service.request(
                    Mission(payload.get("agent"), payload.get("action"), payload.get("objective")),
                    requester_id=principal,
                    ttl_seconds=payload.get("ttl_seconds", 900),
                )
            except (TypeError, ValueError) as exc:
                return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "approval_storage_unavailable"})
            return self._respond(start_response, "201 Created", {"request": request, "execution": "not_executed"})
        prefix = "/v1/approvals/"
        suffix = "/decision"
        if path.startswith(prefix) and path.endswith(suffix) and method == "POST":
            request_id = path[len(prefix):-len(suffix)].strip("/")
            try:
                payload = self._body(environ)
            except TypeError:
                return self._respond(start_response, "415 Unsupported Media Type", {"error": "content_type_must_be_json"})
            except OverflowError:
                return self._respond(start_response, "413 Payload Too Large", {"error": "body_too_large"})
            except ValueError as exc:
                return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
            if set(payload) - {"decision", "note"}:
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_payload"})
            try:
                request = self.service.decide(
                    request_id, approver_id=principal,
                    decision=payload.get("decision"), note=payload.get("note", ""),
                )
            except PermissionError:
                return self._respond(start_response, "403 Forbidden", {"error": "approver_not_authorized"})
            except ValueError as exc:
                return self._respond(start_response, "400 Bad Request", {"error": str(exc)})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "approval_storage_unavailable"})
            if request is None:
                return self._respond(start_response, "409 Conflict", {"error": "request_not_pending"})
            return self._respond(start_response, "200 OK", {"request": request, "execution": "not_executed"})
        if path.startswith(prefix) and method == "GET":
            request_id = path[len(prefix):]
            try:
                uuid.UUID(request_id)
                request = self.service.get(request_id)
                events = self.service.events(request_id)
            except (ValueError, TypeError):
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_request_id"})
            except sqlite3.Error:
                return self._respond(start_response, "503 Service Unavailable", {"error": "approval_storage_unavailable"})
            if request is None:
                return self._respond(start_response, "404 Not Found", {"error": "request_not_found"})
            if not self.service.can_view(request, principal):
                return self._respond(start_response, "404 Not Found", {"error": "request_not_found"})
            return self._respond(start_response, "200 OK", {"request": request, "events": events, "execution": "not_executed"})
        return self._respond(start_response, "404 Not Found", {"error": "not_found"})



def create_app_from_environment() -> ApprovalAPI:
    """Build the approval WSGI app from server-side environment configuration."""
    raw_tokens = os.environ.get("COMMAND_CENTER_API_TOKENS_JSON", "")
    raw_approvers = os.environ.get("COMMAND_CENTER_APPROVER_IDS_JSON", "")
    if not raw_tokens or not raw_approvers:
        raise ValueError("Approval API requires token digests and trusted approver IDs")
    try:
        token_digests = json.loads(raw_tokens)
        approver_ids = json.loads(raw_approvers)
    except json.JSONDecodeError as exc:
        raise ValueError("Approval API identity configuration must be valid JSON") from exc
    if not isinstance(token_digests, dict) or not isinstance(approver_ids, list):
        raise ValueError("Approval API expects a token digest object and an approver ID list")
    if any(not isinstance(item, str) or not item.strip() for item in approver_ids):
        raise ValueError("Trusted approver IDs must be non-empty strings")
    if len(set(approver_ids)) != len(approver_ids):
        raise ValueError("Trusted approver IDs must be unique")
    if not set(approver_ids).issubset(token_digests):
        raise ValueError("Every trusted approver must have a configured API token")
    service = ApprovalService(
        os.environ.get("COMMAND_CENTER_DB_PATH", "data/command_center.sqlite3"),
        approver_ids=set(approver_ids),
    )
    return ApprovalAPI(service=service, token_digests=token_digests)

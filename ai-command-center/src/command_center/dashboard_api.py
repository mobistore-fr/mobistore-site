"""Read-only authenticated HTTP API for command-center supervision."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from .agents import AGENTS, get_agent
from .agent_runtime import AgentRuntime
from .model_gateway import ModelGateway
from .model_providers import model_provider_from_environment
from .dashboard import build_snapshot
from .storage import MissionStore

MAX_CONSULT_BODY_BYTES = 32_000
MAX_SPECIALIST_PROMPT_CHARS = 4_000


class DashboardAPI:
    """Expose operational snapshots to explicitly allowlisted principals only."""

    def __init__(
        self, *, store: MissionStore, token_digests: dict[str, str],
        dashboard_ids: set[str] | frozenset[str], runtime: AgentRuntime | None = None,
    ) -> None:
        if not isinstance(store, MissionStore):
            raise TypeError("store must be a MissionStore")
        if not isinstance(token_digests, dict) or not token_digests or len(token_digests) > 100:
            raise ValueError("token_digests must contain between 1 and 100 principals")
        if not isinstance(dashboard_ids, (set, frozenset)) or not dashboard_ids:
            raise ValueError("dashboard_ids must be a non-empty allowlist")
        for principal, digest in token_digests.items():
            if (not isinstance(principal, str) or not principal.strip() or len(principal) > 128
                    or not isinstance(digest, str) or len(digest) != 64
                    or any(char not in "0123456789abcdef" for char in digest)):
                raise ValueError("each principal needs a lowercase SHA-256 token digest")
        if len(set(token_digests.values())) != len(token_digests):
            raise ValueError("token digests must be unique")
        if any(not isinstance(item, str) or not item.strip() for item in dashboard_ids):
            raise ValueError("dashboard IDs must be non-empty strings")
        if not set(dashboard_ids).issubset(token_digests):
            raise ValueError("every dashboard principal must have a configured API token")
        self.store = store
        self.token_digests = dict(token_digests)
        self.dashboard_ids = frozenset(dashboard_ids)
        if runtime is not None and not isinstance(runtime, AgentRuntime):
            raise TypeError("runtime must be an AgentRuntime or None")
        self.runtime = runtime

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

    def __call__(self, environ: dict[str, Any], start_response: Any) -> list[bytes]:
        path = environ.get("PATH_INFO", "")
        method = environ.get("REQUEST_METHOD", "")
        if path == "/health":
            if method != "GET":
                return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
            return self._respond(start_response, "200 OK", {"status": "ok"})
        if path == "/" and method == "GET":
            page = Path(__file__).resolve().parents[2] / "web" / "dashboard.html"
            try:
                body = page.read_bytes()
            except OSError:
                return self._respond(start_response, "503 Service Unavailable", {"error": "dashboard_ui_unavailable"})
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(body))),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "no-referrer"),
                ("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'"),
            ])
            return [body]
        principal = self._principal(environ)
        if principal is None:
            return self._respond(start_response, "401 Unauthorized", {"error": "unauthorized"})
        if principal not in self.dashboard_ids:
            return self._respond(start_response, "403 Forbidden", {"error": "dashboard_access_denied"})
        if path == "/v1/agents/consult":
            if method != "POST":
                return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
            if self.runtime is None:
                return self._respond(start_response, "503 Service Unavailable", {"error": "specialists_unavailable"})
            content_type = environ.get("CONTENT_TYPE", "")
            if not isinstance(content_type, str) or content_type.split(";", 1)[0].strip().lower() != "application/json":
                return self._respond(start_response, "415 Unsupported Media Type", {"error": "content_type_must_be_json"})
            try:
                length = int(environ.get("CONTENT_LENGTH") or "0")
            except (TypeError, ValueError):
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_content_length"})
            if length < 1:
                return self._respond(start_response, "400 Bad Request", {"error": "empty_body"})
            if length > MAX_CONSULT_BODY_BYTES:
                return self._respond(start_response, "413 Payload Too Large", {"error": "body_too_large"})
            body = environ["wsgi.input"].read(length)
            if len(body) != length:
                return self._respond(start_response, "400 Bad Request", {"error": "incomplete_body"})
            try:
                payload = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_json"})
            assignments = payload.get("assignments") if isinstance(payload, dict) and set(payload) == {"assignments"} else None
            if not isinstance(assignments, list) or not 1 <= len(assignments) <= 6:
                return self._respond(start_response, "400 Bad Request", {"error": "invalid_assignments"})
            normalized, seen = [], set()
            for item in assignments:
                if not isinstance(item, dict) or set(item) != {"agent", "prompt"}:
                    return self._respond(start_response, "400 Bad Request", {"error": "invalid_assignment"})
                agent, prompt = item["agent"], item["prompt"]
                if (not isinstance(agent, str) or agent == "director" or agent in seen
                        or not isinstance(prompt, str) or not prompt.strip()
                        or len(prompt) > MAX_SPECIALIST_PROMPT_CHARS):
                    return self._respond(start_response, "400 Bad Request", {"error": "invalid_assignment"})
                try:
                    get_agent(agent)
                except KeyError:
                    return self._respond(start_response, "400 Bad Request", {"error": "unknown_agent"})
                seen.add(agent)
                normalized.append((agent, prompt))
            try:
                results = self.runtime.invoke_many(normalized)
            except Exception:
                return self._respond(start_response, "502 Bad Gateway", {"error": "specialists_unavailable"})
            return self._respond(start_response, "200 OK", {
                "results": [{
                    "agent": item.agent, "purpose": item.purpose,
                    "response": item.response.text, "provider": item.response.provider,
                    "model": item.response.model,
                } for item in results],
                "execution": "consultation_only_no_external_actions",
            })
        if path != "/v1/dashboard":
            return self._respond(start_response, "404 Not Found", {"error": "not_found"})
        if method != "GET":
            return self._respond(start_response, "405 Method Not Allowed", {"error": "method_not_allowed"})
        try:
            snapshot = build_snapshot(self.store, recent_limit=20)
            approvals = {"counts_by_status": {}, "pending": []}
            with sqlite3.connect(self.store.path, timeout=10) as db:
                tables = {row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )}
                if "approval_requests" in tables:
                    approvals["counts_by_status"] = {
                        str(status): int(count) for status, count in db.execute(
                            "SELECT status, COUNT(*) FROM approval_requests GROUP BY status"
                        ).fetchall()
                    }
                    approvals["pending"] = [
                        {
                            "request_id": row[0], "agent": row[1], "action": row[2],
                            "objective": row[3], "created_at": row[4], "expires_at": row[5],
                        }
                        for row in db.execute(
                            """SELECT request_id, agent, action, objective, created_at, expires_at
                               FROM approval_requests WHERE status = 'pending'
                               ORDER BY created_at LIMIT 20"""
                        ).fetchall()
                    ]
        except (sqlite3.Error, OSError):
            return self._respond(start_response, "503 Service Unavailable", {"error": "dashboard_storage_unavailable"})
        return self._respond(start_response, "200 OK", {
            "agents": [{"id": agent.key, "purpose": agent.purpose} for agent in AGENTS],
            "metrics": {
                "total_runs": snapshot.total_runs,
                "counts_by_status": snapshot.counts_by_status,
                "queue_counts_by_status": snapshot.queue_counts_by_status,
                "pending_queue_items": snapshot.pending_queue_items,
                "running_queue_items": snapshot.running_queue_items,
                "completed_runs": snapshot.completed_runs,
                "blocked_runs": snapshot.blocked_runs,
                "failed_runs": snapshot.failed_runs,
            },
            "recent_runs": list(snapshot.recent_runs),
            "notion_snapshots": snapshot.notion_snapshots,
            "approvals": approvals,
            "execution": "read_only",
        })


def create_app_from_environment() -> DashboardAPI:
    raw_tokens = os.environ.get("COMMAND_CENTER_API_TOKENS_JSON", "")
    raw_dashboard_ids = os.environ.get("COMMAND_CENTER_DASHBOARD_IDS_JSON", "")
    if not raw_tokens or not raw_dashboard_ids:
        raise ValueError("Dashboard API requires token digests and dashboard principal IDs")
    try:
        token_digests = json.loads(raw_tokens)
        dashboard_ids = json.loads(raw_dashboard_ids)
    except json.JSONDecodeError as exc:
        raise ValueError("Dashboard API identity configuration must be valid JSON") from exc
    if not isinstance(token_digests, dict) or not isinstance(dashboard_ids, list):
        raise ValueError("Dashboard API expects a token digest object and dashboard ID list")
    if any(not isinstance(item, str) or not item.strip() for item in dashboard_ids):
        raise ValueError("Dashboard principal IDs must be non-empty strings")
    if len(set(dashboard_ids)) != len(dashboard_ids):
        raise ValueError("Dashboard principal IDs must be unique")
    store = MissionStore(os.environ.get("COMMAND_CENTER_DB_PATH", "data/command_center.sqlite3"))
    runtime = None
    selected_provider = os.environ.get("COMMAND_CENTER_MODEL_PROVIDER", "openai").strip().lower()
    if selected_provider == "ollama" or (
        selected_provider == "openai" and os.environ.get("OPENAI_API_KEY") and os.environ.get("OPENAI_MODEL")
    ):
        try:
            runtime = AgentRuntime(ModelGateway(model_provider_from_environment()))
        except ValueError:
            runtime = None
    return DashboardAPI(
        store=store, token_digests=token_digests, dashboard_ids=set(dashboard_ids),
        runtime=runtime,
    )
